import { useCallback, useEffect, useState } from 'react'
import { Navigate, useOutletContext } from 'react-router'

import { getAdminTotals } from '../api/client.js'
import Problem from '../components/Problem.jsx'
import { price, rupees } from '../format.js'

export default function Admin() {
  const { user } = useOutletContext()
  const [totals, setTotals] = useState(null)
  const [error, setError] = useState('')
  const isAdmin = user.role === 'admin' // the server checks this again

  const load = useCallback(
    () =>
      getAdminTotals().then(
        (found) => {
          setTotals(found)
          setError('')
        },
        (failure) => setError(failure.message),
      ),
    [],
  )

  useEffect(() => {
    if (isAdmin) load()
  }, [isAdmin, load])

  if (!isAdmin) return <Navigate to="/dashboard" replace />

  return (
    <main className="content">
      <div>
        <h1>Platform totals</h1>
        <p className="quiet">
          Real users only. Your own admin account and the live demo are never counted.
        </p>
      </div>
      {error && <Problem message={error} onRetry={load} />}
      {!totals && !error && <p>Loading…</p>}
      {totals && <Totals totals={totals} />}
      <p className="note">
        Admins see totals only. No page shows an admin what is inside one person’s AWS account. When
        someone deletes their account, their numbers leave these totals.
      </p>
    </main>
  )
}

function Totals({ totals }) {
  const saving = price({
    rupees_per_month: totals.saving_rupees_per_month,
    is_upper_bound: totals.saving_is_upper_bound,
  })
  const cleanups = totals.cleanups === 1 ? '1 finished cleanup' : `${totals.cleanups} finished cleanups`
  return (
    <div className="figures">
      <section>
        <h2>Total users</h2>
        <p className="figure">{totals.users.toLocaleString('en-IN')}</p>
        <p className="quiet">People who confirmed their email.</p>
      </section>
      <section>
        <h2>Waste found</h2>
        <p className="figure">{rupees(totals.waste_rupees_per_month)}</p>
        <p className="quiet">
          {totals.waste_is_upper_bound ? 'At most this much a month' : 'A month'}, across every
          account we scanned. Items that people marked as needed are left out.
        </p>
      </section>
      <section>
        <h2>Saved so far</h2>
        <p className="figure">{rupees(totals.saved_rupees_so_far)}</p>
        <p className="quiet">
          At list price, from {cleanups}. Now saving {saving} a month.
        </p>
      </section>
    </div>
  )
}
