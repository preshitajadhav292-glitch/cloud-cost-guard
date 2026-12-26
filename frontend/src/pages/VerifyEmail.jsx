import { useState } from 'react'
import { Link } from 'react-router'

import { verifyEmail } from '../api/client.js'
import token from '../api/linkToken.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function VerifyEmail() {
  const [done, setDone] = useState(false)

  if (done) {
    return (
      <>
        <h1>Your account is ready</h1>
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
        <p>Open the link in your email again, or sign up again to get a new one.</p>
        <Link to="/signup">Sign up</Link>
      </>
    )
  }
  return (
    <>
      <h1>One last step</h1>
      <Form
        button="Create my account"
        onSend={async (details) => {
          await verifyEmail(token, details)
          setDone(true)
        }}
      >
        <Field label="Full name" name="full_name" autoComplete="name" maxLength={100} />
        <Field
          label="Password"
          name="password"
          type="password"
          autoComplete="new-password"
          minLength={10}
          maxLength={128}
          hint="At least 10 characters. Three random words work well."
        />
      </Form>
    </>
  )
}
