import { Link, Navigate, NavLink, Outlet } from 'react-router'

import { logout } from '../api/client.js'
import logo from '../assets/logo-line.png'
import Problem from './Problem.jsx'

/** The frame around every page that needs a login. */
export default function MemberLayout({ user, setUser, checking, problem, onRetry }) {
  if (checking) return <p className="loading">Loading…</p>
  if (!user && problem) {
    return (
      <main className="content">
        <Problem message={problem} onRetry={onRetry} />
      </main>
    )
  }
  if (!user) return <Navigate to="/login" replace />

  async function leave() {
    await logout().catch(() => {}) // the next visit asks the server again
    setUser(null)
  }

  return (
    <>
      {user.sample_data && (
        <p className="sample">
          <strong>Sample data.</strong> A pretend AWS account, so no waste or saving here is real.
        </p>
      )}
      <header className="member-bar">
        <Link to="/dashboard">
          <img src={logo} alt="Cloud Cost Guard dashboard" width="560" height="78" />
        </Link>
        <nav>
          <NavLink to="/dashboard">Waste</NavLink>
          <NavLink to="/history">History</NavLink>
          {user.role === 'admin' && <NavLink to="/admin">Admin</NavLink>}
          <button type="button" className="link" onClick={leave}>
            Log out
          </button>
        </nav>
      </header>
      <Outlet context={{ user, setUser }} />
      <footer className="foot">
        <Link to="/privacy">Privacy</Link>
        <Link to="/delete-account">Delete my account</Link>
      </footer>
    </>
  )
}
