import { useState } from 'react'

/** Collects the fields, blocks double clicks, and shows the error if sending fails. */
export default function Form({ button, danger, onSend, children }) {
  const [sending, setSending] = useState(false)
  const [error, setError] = useState('')

  async function submit(event) {
    event.preventDefault()
    const values = Object.fromEntries(new FormData(event.currentTarget))
    setSending(true)
    setError('')
    try {
      await onSend(values)
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSending(false)
    }
  }

  return (
    <form onSubmit={submit}>
      {children}
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
      <button type="submit" className={danger ? 'button danger' : 'button'} disabled={sending}>
        {sending ? 'Please wait…' : button}
      </button>
    </form>
  )
}
