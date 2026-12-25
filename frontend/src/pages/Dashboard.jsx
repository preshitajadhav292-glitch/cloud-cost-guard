import { Navigate } from 'react-router'

import { logout } from '../api/client.js'
import logo from '../assets/logo-line.png'
import Form from '../components/Form.jsx'

export default function Dashboard({ user, onLogout }) {
  if (!user) return <Navigate to="/login" replace />

  return (
    <div className="page">
      <header>
        <img src={logo} alt="Cloud Cost Guard" width="560" height="78" />
        <Form
          button="Log out"
          onSend={async () => {
            await logout()
            onLogout()
          }}
        />
      </header>
      <main>
        <h1>Hello, {user.full_name}</h1>
        <p>You are logged in as {user.email}.</p>
        <p className="quiet">Your AWS waste will appear here once you can connect an account.</p>
      </main>
    </div>
  )
}
