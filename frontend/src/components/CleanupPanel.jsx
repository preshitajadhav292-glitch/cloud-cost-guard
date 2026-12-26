import { useEffect, useState } from 'react'
import { Link } from 'react-router'

import { useApi } from '../api/context.js'
import { price } from '../format.js'
import Field from './Field.jsx'

/** What opens under a finding: advice, a way to switch cleanup on, or the approval. */
export default function CleanupPanel({ finding, connection, onApproved, onClose }) {
  if (!finding.button) return <Advice finding={finding} />
  if (connection.cleanup_status !== 'active') return <CleanupIsOff connection={connection} />
  return <Approval finding={finding} onApproved={onApproved} onClose={onClose} />
}

function Advice({ finding }) {
  return (
    <section className="ask">
      <h4>How to make it smaller yourself</h4>
      <ol>
        <li>
          Check its memory use first. AWS does not report memory by default, so we cannot see it.
        </li>
        <li>Pick a quiet time and stop the server.</li>
        <li>
          Choose <strong>Actions</strong>, <strong>Instance settings</strong>,{' '}
          <strong>Change instance type</strong>, then {finding.smaller_type}.
        </li>
        <li>Start it again and test your app.</li>
      </ol>
    </section>
  )
}

function CleanupIsOff({ connection }) {
  return (
    <section className="ask">
      <h4>Cleanup is switched off</h4>
      {connection.cleanup_available ? (
        <>
          <p>
            Your scan role is read-only, so we cannot clean this up. Add the separate cleanup role,
            or do it yourself in the AWS console.
          </p>
          <p>
            <Link to={`/cleanup-role/${connection.id}`} className="button">
              Switch cleanup on
            </Link>
          </p>
        </>
      ) : (
        <p>Cleanup is not available here yet. You can do it yourself in the AWS console.</p>
      )}
    </section>
  )
}

function Approval({ finding, onApproved, onClose }) {
  const { approveCleanup, cancelCleanup, prepareCleanup } = useApi()
  const [request, setRequest] = useState(null)
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let closed = false
    prepareCleanup(finding.id).then(
      (prepared) => !closed && setRequest(prepared),
      (failure) => !closed && setError(failure.message),
    )
    return () => {
      closed = true
    }
  }, [finding.id, prepareCleanup])

  async function approve(event) {
    event.preventDefault()
    const details = Object.fromEntries(new FormData(event.currentTarget))
    setSending(true)
    setError('')
    try {
      await approveCleanup(request.id, details)
      await onApproved()
    } catch (failure) {
      setError(failure.message)
      setSending(false)
    }
  }

  function cancel() {
    cancelCleanup(request.id).catch(() => {}) // it expires by itself anyway
    onClose()
  }

  return (
    <section className="ask" aria-live="polite">
      {error && <p className="error">{error}</p>}
      {!request && !error && <p>Loading…</p>}
      {request && (
        <>
          <h4>{request.ask}?</h4>
          <dl>
            <div>
              <dt>Exactly this</dt>
              <dd>
                {request.resource_name && `${request.resource_name}, `}
                {request.resource_id} in {request.region}, AWS account {request.aws_account_id}
              </dd>
            </div>
            <div>
              <dt>You stop paying</dt>
              <dd>{price(request)} a month at list price</dd>
            </div>
            <div>
              <dt>Can it be undone?</dt>
              <dd className={request.can_undo ? '' : 'error'}>{request.undo}</dd>
            </div>
          </dl>
          <form onSubmit={approve}>
            {!request.can_undo && !request.is_pretend && (
              <Field
                label="Your Cloud Cost Guard password"
                name="password"
                type="password"
                autoComplete="current-password"
                maxLength={128}
                hint="We ask because this cannot be undone. Never type your AWS password here."
              />
            )}
            <div className="actions">
              <button
                type="submit"
                className={request.can_undo ? 'button safe' : 'button danger'}
                disabled={sending}
              >
                {sending ? 'Please wait…' : request.approve}
              </button>
              <button type="button" className="button plain" disabled={sending} onClick={cancel}>
                Cancel
              </button>
            </div>
          </form>
          <p className="quiet">
            We check that it is still unused just before acting, and stop if it is not. This request
            expires in 15 minutes.
          </p>
        </>
      )}
    </section>
  )
}
