import { useState } from 'react'

/** A command to paste somewhere else, with a button that copies it. */
export default function Command({ text, label }) {
  const [message, setMessage] = useState('')

  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setMessage('Copied.')
    } catch {
      setMessage('Your browser blocked copying. Select the text below and copy it yourself.')
    }
  }

  return (
    <>
      <div className="copy">
        <button type="button" className="button" onClick={copy}>
          Copy the command
        </button>
        <span role="status">{message}</span>
      </div>
      <pre className="command" tabIndex="0" role="region" aria-label={label}>
        {text}
      </pre>
    </>
  )
}
