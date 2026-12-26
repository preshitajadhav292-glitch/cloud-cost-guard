import { Link } from 'react-router'

import logo from '../assets/logo-line.png'

export default function Landing({ user }) {
  return (
    <div className="hero">
      <header>
        <img src={logo} alt="Cloud Cost Guard" width="560" height="78" />
      </header>
      <main>
        <h1>See what you left switched on in AWS</h1>
        <p>
          Cloud Cost Guard finds AWS resources you are paying for but not using, and shows the waste
          in rupees. Free for students and small startups.
        </p>
        <nav className="actions" aria-label="Get started">
          {user ? (
            <Link className="button" to="/dashboard">
              Open my dashboard
            </Link>
          ) : (
            <>
              <Link className="button" to="/signup">
                Create a free account
              </Link>
              <Link className="button plain" to="/login">
                Log in
              </Link>
            </>
          )}
        </nav>
        <p className="quiet">
          <Link to="/privacy">Privacy</Link>
        </p>
      </main>
    </div>
  )
}
