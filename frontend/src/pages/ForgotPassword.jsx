import { useState } from 'react'
import { Link } from 'react-router'

import { forgotPassword } from '../api/client.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function ForgotPassword() {
  const [message, setMessage] = useState('')

  return (
    <>
      <h1>Reset your password</h1>
      {message ? (
        <p role="status">{message} It works for 30 minutes.</p>
      ) : (
        <Form
          button="Email me a link"
          onSend={async ({ email }) => setMessage((await forgotPassword(email)).message)}
        >
          <Field label="Email" name="email" type="email" autoComplete="email" />
        </Form>
      )}
      <p>
        <Link to="/login">Back to log in</Link>
      </p>
    </>
  )
}
