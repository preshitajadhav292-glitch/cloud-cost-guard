import { useState } from 'react'
import { Link } from 'react-router'

import { verifyEmail } from '../api/client.js'
import token from '../api/linkToken.js'
import Form from '../components/Form.jsx'

export default function VerifyEmail() {
  const [done, setDone] = useState(false)

  if (done) {
    return (
      <>
        <h1>Your email is confirmed</h1>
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
  // A button, not automatic: some email apps open every link to scan it, which would use it up.
  return (
    <>
      <h1>One last step</h1>
      <Form
        button="Confirm my email"
        onSend={async () => {
          await verifyEmail(token)
          setDone(true)
        }}
      />
    </>
  )
}
