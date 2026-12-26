/** Says what went wrong, and lets the person try again. */
export default function Problem({ message, onRetry }) {
  return (
    <div className="problem" role="alert">
      <p className="error">{message}</p>
      <button type="button" className="button plain" onClick={onRetry}>
        Try again
      </button>
    </div>
  )
}
