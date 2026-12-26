import { useState } from 'react'
import { Link, NavLink, Outlet } from 'react-router'

import { Api } from '../api/context.js'
import logo from '../assets/logo-line.png'
import pretendServer from '../demo/server.js'

/** The real pages, with a pretend server behind them. Works without a login or our server. */
export default function DemoLayout({ user }) {
  const [server] = useState(pretendServer)
  return (
    <Api value={server}>
      <p className="sample">
        <strong>Live demo with sample data.</strong> A pretend AWS account, so no waste or saving
        here is real.
      </p>
      <header className="member-bar">
        <Link to="/">
          <img src={logo} alt="Cloud Cost Guard, back to the home page" width="560" height="78" />
        </Link>
        <nav aria-label="Demo">
          <NavLink to="/demo" end>
            Waste
          </NavLink>
          <NavLink to="/demo/history">History</NavLink>
          <Link to={user ? '/dashboard' : '/signup'}>
            {user ? 'My dashboard' : 'Check my AWS account'}
          </Link>
        </nav>
      </header>
      <Outlet />
    </Api>
  )
}
