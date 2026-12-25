import { Link, Navigate } from 'react-router'

import { login } from '../api/client.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function Login({ user, onLogin }) {
  if (user) return <Navigate to="/dashboard" replace />

  return (
    <>
      <h1>Welcome back</h1>
      <Form button="Log in" onSend={async (details) => onLogin(await login(details))}>
        <Field label="Email" name="email" type="email" autoComplete="email" />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
        />
      </Form>
      <p>
        <Link to="/forgot-password">I forgot my password</Link>
      </p>
      <p>
        New here? <Link to="/signup">Create a free account</Link>
      </p>
    </>
  )
}
