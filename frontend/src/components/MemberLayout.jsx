import { Link, Navigate, NavLink, Outlet } from 'react-router'

import { logout } from '../api/client.js'
import logo from '../assets/logo-line.png'

/** The frame around every page that needs a login. */
export default function MemberLayout({ user, setUser }) {
  if (!user) return <Navigate to="/login" replace />

  async function leave() {
    await logout().catch(() => {}) // the next visit asks the server again
    setUser(null)
  }

  return (
    <>
      <header className="member-bar">
        <Link to="/dashboard">
          <img src={logo} alt="Cloud Cost Guard dashboard" width="560" height="78" />
        </Link>
        <nav>
          <NavLink to="/dashboard">Waste</NavLink>
          <NavLink to="/history">History</NavLink>
          <button type="button" className="link" onClick={leave}>
            Log out
          </button>
        </nav>
      </header>
      <Outlet context={{ user, setUser }} />
    </>
  )
}
