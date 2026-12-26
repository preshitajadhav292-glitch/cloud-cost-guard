import { useState } from 'react'
import { Link } from 'react-router'

import {
  disconnect,
  dismissFinding,
  getDashboard,
  reopenFinding,
  scanNow,
} from '../api/client.js'
import useLive from '../api/useLive.js'
import AlertSwitch from '../components/AlertSwitch.jsx'

const rupees = (amount) => `₹${amount.toLocaleString('en-IN')}`
const price = (finding) =>
  (finding.is_upper_bound ? 'up to ' : '') + rupees(finding.rupees_per_month)
const when = (time) =>
  new Date(time).toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' })

const isScanning = (connection) => ['queued', 'running'].includes(connection.last_scan?.status)
const anyScanning = (dashboard) => dashboard.connections.some(isScanning)

function scanNote({ status, last_error: error, last_scan: scan }) {
  if (scan && isScanning({ last_scan: scan })) return 'Scanning now…'
  if (status === 'failed') return error
  if (!scan) return 'Not connected yet'
  if (scan.status === 'failed') return 'The last scan did not work. Please try again.'
  if (scan.has_errors) return `Last scan ${when(scan.finished_at)}. Some parts could not be read.`
  return `Last scan ${when(scan.finished_at)}`
}

export default function Dashboard() {
  const { data, error, setError, refresh, busy } = useLive(getDashboard, anyScanning)
  const [sending, setSending] = useState(false)

  if (!data) {
    return (
      <main className="content">
        <p className={error ? 'error' : ''}>{error || 'Loading…'}</p>
      </main>
    )
  }

  // Do one thing on the server, then show how everything stands now.
  async function run(action) {
    setSending(true)
    try {
      await action()
      await refresh()
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSending(false)
    }
  }

  function askToDisconnect(connection) {
    const question = `Disconnect AWS account ${connection.aws_account_id}? Its list will disappear.`
    if (window.confirm(question)) run(() => disconnect(connection.id))
  }

  const connections = data.connections.filter((connection) => connection.aws_account_id)
  const scanned = connections.some(({ last_scan: scan }) =>
    ['succeeded', 'partial'].includes(scan?.status),
  )
  const hasList = data.open.length > 0 || data.dismissed.length > 0

  if (connections.length === 0) {
    return (
      <main className="content">
        <h1>Let’s find what you left switched on</h1>
        <p>Connect an AWS account with a read-only role. We can look, but never change anything.</p>
        <p>
          <Link to="/connect" className="button">
            Connect AWS account
          </Link>
        </p>
      </main>
    )
  }

  return (
    <main>
      <section className="totals">
        <h1>You are wasting up to</h1>
        <p>
          <strong>{scanned || hasList ? rupees(data.rupees_per_month) : '…'}</strong> a month
        </p>
      </section>

      {connections.map((connection) => (
        <section key={connection.id} className="strip" aria-label="AWS account">
          <p>
            <strong>AWS account {connection.aws_account_id}</strong>{' '}
            <span className="quiet" role="status">
              {scanNote(connection)}
            </span>
          </p>
          {connection.status === 'active' ? (
            <button
              type="button"
              className="link"
              disabled={sending || isScanning(connection)}
              onClick={() => run(() => scanNow(connection.id))}
            >
              Scan now
            </button>
          ) : (
            <Link to="/connect">Fix the connection</Link>
          )}
          <button
            type="button"
            className="link"
            disabled={sending}
            onClick={() => askToDisconnect(connection)}
          >
            Disconnect
          </button>
        </section>
      ))}

      <div className="content">
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <div>
          <h2>{listTitle(data.open.length, scanned, busy)}</h2>
          {data.open.length > 0 && (
            <p className="quiet">
              Monthly cost at AWS list price, with $1 at ₹{data.rupees_per_dollar.toFixed(2)}.
              Credits or a free plan can make your real bill lower.
            </p>
          )}
        </div>

        <ul className="findings">
          {data.open.map((finding) => (
            <li key={finding.id}>
              <div className="about">
                <h3>{finding.title}</h3>
                <p>{finding.why}</p>
                <p className="quiet">
                  {finding.resource_name && `${finding.resource_name} · `}
                  {finding.kind} · {finding.region} · {finding.resource_id}
                </p>
              </div>
              <div className="cost">
                {price(finding)}
                <div className="bar" aria-hidden="true">
                  <div
                    style={{
                      width: `${(finding.rupees_per_month / (data.open[0].rupees_per_month || 1)) * 100}%`,
                    }}
                  />
                </div>
              </div>
              <button
                type="button"
                className="button plain"
                disabled={sending}
                onClick={() => run(() => dismissFinding(finding.id))}
              >
                I need this
              </button>
            </li>
          ))}
        </ul>

        {data.dismissed.length > 0 && (
          <section>
            <h2>Marked as needed</h2>
            <ul className="findings">
              {data.dismissed.map((finding) => (
                <li key={finding.id}>
                  <p className="about">
                    {finding.title} ({finding.resource_name ?? finding.resource_id}),{' '}
                    {price(finding)} a month
                  </p>
                  <button
                    type="button"
                    className="link"
                    disabled={sending}
                    onClick={() => run(() => reopenFinding(finding.id))}
                  >
                    Put it back on the list
                  </button>
                </li>
              ))}
            </ul>
          </section>
        )}

        <AlertSwitch />

        <p>
          <Link to="/connect">Connect another AWS account</Link>
        </p>
      </div>
    </main>
  )
}

function listTitle(count, scanned, busy) {
  if (count === 1) return '1 thing to look at'
  if (count > 1) return `${count} things to look at, biggest first`
  if (busy) return 'Looking through your account…'
  return scanned ? 'Nothing is being wasted' : 'No scan has finished yet'
}
