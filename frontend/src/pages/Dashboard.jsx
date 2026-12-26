import { useState } from 'react'
import { Link } from 'react-router'

import { useApi } from '../api/context.js'
import useLive from '../api/useLive.js'
import AlertSwitch from '../components/AlertSwitch.jsx'
import Finding, { isCleaning } from '../components/Finding.jsx'
import Problem from '../components/Problem.jsx'
import { price, rupees, when } from '../format.js'

// A failed daily scan is queued again for a later time. Until then, nothing is going on.
const isWaiting = (scan) => scan?.status === 'queued' && new Date(scan.queued_at) > new Date()
const isScanning = ({ last_scan: scan }) =>
  ['queued', 'running'].includes(scan?.status) && !isWaiting(scan)
const isBusy = ({ connections, open }) =>
  connections.some(isScanning) || open.some(isCleaning)

function scanNote({ status, last_error: error, last_scan: scan }) {
  if (scan && isScanning({ last_scan: scan })) return 'Scanning now…'
  if (status === 'failed') return error
  if (isWaiting(scan)) return `The last scan did not work. Next try ${when(scan.queued_at)}.`
  if (!scan) return 'Not connected yet'
  if (scan.status === 'failed') return 'The last scan did not work. Please try again.'
  if (scan.has_errors) return `Last scan ${when(scan.finished_at)}. Some parts could not be read.`
  return `Last scan ${when(scan.finished_at)}`
}

export default function Dashboard({ isDemo = false }) {
  const { disconnect, dismissFinding, getDashboard, reopenFinding, scanNow, switchCleanupOff } =
    useApi()
  const { data, error, setError, refresh, busy } = useLive(getDashboard, isBusy)
  const [sending, setSending] = useState(false)

  if (!data) {
    return (
      <main className="content">
        {error ? <Problem message={error} onRetry={refresh} /> : <p>Loading…</p>}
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
        <div>
          <h1>You are wasting up to</h1>
          <p aria-live="polite">
            <strong>{scanned || hasList ? rupees(data.rupees_per_month) : '…'}</strong> a month
          </p>
        </div>
        <Savings savings={data.savings} />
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
          {connection.cleanup_status === 'active' && !isDemo && (
            <button
              type="button"
              className="link"
              disabled={sending}
              onClick={() => run(() => switchCleanupOff(connection.id))}
            >
              Switch cleanup off
            </button>
          )}
          {!isDemo && (
            <button
              type="button"
              className="link"
              disabled={sending}
              onClick={() => askToDisconnect(connection)}
            >
              Disconnect
            </button>
          )}
        </section>
      ))}

      <div className="content">
        {error && <Problem message={error} onRetry={refresh} />}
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
            <Finding
              key={finding.id}
              finding={finding}
              connection={connections.find(({ id }) => id === finding.connection_id)}
              biggest={data.open[0].rupees_per_month}
              sending={sending}
              onKeep={() => run(() => dismissFinding(finding.id))}
              onChange={refresh}
            />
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

        {!isDemo && (
          <>
            <AlertSwitch />
            <p>
              <Link to="/connect">Connect another AWS account</Link>
            </p>
          </>
        )}
      </div>
    </main>
  )
}

function Savings({ savings }) {
  if (!savings) {
    return (
      <div className="savings">
        <p>Saving from cleanups</p>
        <p className="amount">₹0 a month</p>
        <p className="quiet">Starts when you approve a cleanup</p>
      </div>
    )
  }
  const { cleanups, rupees_so_far: soFar } = savings
  return (
    <div className="savings" aria-live="polite">
      <p>Saving from cleanups</p>
      <p className="amount">{price(savings)} a month</p>
      <p className="quiet">
        {cleanups === 1 ? '1 cleanup' : `${cleanups} cleanups`}, {rupees(soFar)} saved so far at list
        price
      </p>
    </div>
  )
}

function listTitle(count, scanned, busy) {
  if (count === 1) return '1 thing to look at'
  if (count > 1) return `${count} things to look at, biggest first`
  if (busy) return 'Looking through your account…'
  return scanned ? 'Nothing is being wasted' : 'No scan has finished yet'
}
