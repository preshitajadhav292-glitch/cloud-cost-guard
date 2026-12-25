import { useState } from 'react'
import { Link } from 'react-router'

import { signup } from '../api/client.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function Signup() {
  const [sentTo, setSentTo] = useState('')

  if (sentTo) {
    return (
      <>
        <h1>Check your email</h1>
        <p role="status">
          We sent a link to <strong>{sentTo}</strong>. Open it to finish signing up. It works for 24
          hours.
        </p>
        <p className="quiet">Nothing there? Look in spam, or go back and sign up again.</p>
      </>
    )
  }

  return (
    <>
      <h1>Create your free account</h1>
      <Form
        button="Create account"
        onSend={async (details) => {
          await signup(details)
          setSentTo(details.email)
        }}
      >
        <Field label="Full name" name="full_name" autoComplete="name" maxLength={100} />
        <Field label="Email" name="email" type="email" autoComplete="email" />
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
      <p>
        Already have an account? <Link to="/login">Log in</Link>
      </p>
    </>
  )
}
