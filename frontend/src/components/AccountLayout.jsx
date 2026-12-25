import { Link, Outlet } from 'react-router'

import logo from '../assets/logo-full.png'

export default function AccountLayout() {
  return (
    <div className="split">
      <aside className="promise">
        <Link to="/">
          <img src={logo} alt="Cloud Cost Guard, back to the home page" width="640" height="352" />
        </Link>
        <div>
          <h2>Three things we will never ask you for</h2>
          <ul>
            <li>Your AWS password</li>
            <li>An AWS access key or root key</li>
            <li>A credit or debit card</li>
          </ul>
        </div>
      </aside>
      <main className="panel">
        <Outlet />
      </main>
    </div>
  )
}
