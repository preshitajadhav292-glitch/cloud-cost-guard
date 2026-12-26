import { useEffect, useState } from 'react'

import { useApi } from '../api/context.js'
import Problem from '../components/Problem.jsx'
import { rupees, when } from '../format.js'

const PAGE = 50
const WHO = { user: 'You', system: 'System', admin: 'Admin' }

export default function History() {
  const { getHistory } = useApi()
  const [entries, setEntries] = useState(null)
  const [hasMore, setHasMore] = useState(false)
  const [error, setError] = useState('')

  async function load(before) {
    try {
      const page = await getHistory(before)
      setEntries((shown) => (before ? [...shown, ...page] : page))
      setHasMore(page.length === PAGE)
      setError('')
    } catch (failure) {
      setError(failure.message)
    }
  }

  useEffect(() => {
    load()
  }, [])

  return (
    <main className="content">
      <div>
        <h1>History</h1>
        <p className="quiet">
          Entries are added automatically. Nobody can edit or delete them here, including us.
        </p>
      </div>
      {error && <Problem message={error} onRetry={() => load(entries?.at(-1)?.id)} />}
      {entries?.length === 0 && <p>Nothing has happened yet.</p>}
      <ul className="history">
        {entries?.map((entry) => (
          <li key={entry.id}>
            <span className="quiet">{when(entry.at)}</span>
            <strong>{WHO[entry.actor]}</strong>
            <span>{entry.what}</span>
            <strong>
              {entry.rupees_per_month !== null && `Saves ${rupees(entry.rupees_per_month)} a month`}
            </strong>
          </li>
        ))}
      </ul>
      {hasMore && (
        <button type="button" className="link" onClick={() => load(entries.at(-1).id)}>
          Show older
        </button>
      )}
    </main>
  )
}
