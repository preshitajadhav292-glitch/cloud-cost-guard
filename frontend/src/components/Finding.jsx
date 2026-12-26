import { useState } from 'react'

import { price } from '../format.js'
import CleanupPanel from './CleanupPanel.jsx'

export const isCleaning = (finding) => ['approved', 'running'].includes(finding.cleanup?.status)

/** One line of the list. `connection` is its AWS account, `run` does something and refreshes. */
export default function Finding({ finding, connection, biggest, sending, onKeep, onChange }) {
  const [open, setOpen] = useState(false)
  const cleaning = isCleaning(finding)

  async function approved() {
    await onChange()
    setOpen(false)
  }

  return (
    <li>
      <div className="about">
        <h3>{finding.title}</h3>
        <p>{finding.why}</p>
        <p className="quiet">
          {finding.resource_name && `${finding.resource_name} · `}
          {finding.kind} · {finding.region} · {finding.resource_id}
        </p>
        <div role="status">
          {cleaning && <p>Checking that it is still unused, then cleaning up…</p>}
          {finding.cleanup?.status === 'failed' && (
            <p className="error">The cleanup did not happen. {finding.cleanup.error}</p>
          )}
        </div>
      </div>
      <div className="cost">
        {price(finding)}
        <div className="bar" aria-hidden="true">
          <div style={{ width: `${(finding.rupees_per_month / (biggest || 1)) * 100}%` }} />
        </div>
      </div>
      {!cleaning && (
        <div className="choices">
          <button
            type="button"
            className="button"
            aria-expanded={open}
            onClick={() => setOpen(!open)}
          >
            {finding.button ?? 'See how'}
          </button>
          <button type="button" className="button plain" disabled={sending} onClick={onKeep}>
            I need this
          </button>
        </div>
      )}
      {open && !cleaning && (
        <CleanupPanel
          finding={finding}
          connection={connection}
          onApproved={approved}
          onClose={() => setOpen(false)}
        />
      )}
    </li>
  )
}
