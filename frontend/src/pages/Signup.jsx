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
        button="Send me a link"
        onSend={async ({ email }) => {
          await signup(email)
          setSentTo(email)
        }}
      >
        <Field
          label="Email"
          name="email"
          type="email"
          autoComplete="email"
          hint="We send you a link. You choose your password after opening it."
        />
      </Form>
      <p>
        Already have an account? <Link to="/login">Log in</Link>
      </p>
      <p>
        <Link to="/privacy">What we keep about you</Link>
      </p>
    </>
  )
}
