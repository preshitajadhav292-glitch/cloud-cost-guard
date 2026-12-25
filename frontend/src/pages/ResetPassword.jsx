import { useState } from 'react'
import { Link } from 'react-router'

import { resetPassword } from '../api/client.js'
import token from '../api/linkToken.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function ResetPassword({ onReset }) {
  const [done, setDone] = useState(false)

  if (done) {
    return (
      <>
        <h1>Your password is changed</h1>
        <p>You have been logged out on every device.</p>
        <Link className="button" to="/login">
          Log in
        </Link>
      </>
    )
  }
  if (!token) {
    return (
      <>
        <h1>This link is not complete</h1>
        <p>Open the link in your email again, or ask for a new one.</p>
        <Link to="/forgot-password">Get a new link</Link>
      </>
    )
  }
  return (
    <>
      <h1>Choose a new password</h1>
      <Form
        button="Save password"
        onSend={async ({ password }) => {
          await resetPassword(token, password)
          onReset()
          setDone(true)
        }}
      >
        <Field
          label="New password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={10}
          maxLength={128}
          hint="At least 10 characters."
        />
      </Form>
    </>
  )
}
