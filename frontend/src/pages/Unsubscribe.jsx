import { useState } from 'react'
import { Link } from 'react-router'

import { unsubscribe } from '../api/client.js'
import token from '../api/linkToken.js'
import Form from '../components/Form.jsx'

export default function Unsubscribe({ onDone }) {
  const [done, setDone] = useState(false)

  if (done) {
    return (
      <>
        <h1>No more waste emails</h1>
        <p role="status">You can switch them on again from your dashboard.</p>
        <Link to="/dashboard">Go to my dashboard</Link>
      </>
    )
  }
  if (!token) {
    return (
      <>
        <h1>This link is not complete</h1>
        <p>Open the link in your email again, or change your emails from your dashboard.</p>
        <Link to="/dashboard">Go to my dashboard</Link>
      </>
    )
  }
  // A button, not automatic: some email apps open every link to scan it.
  return (
    <>
      <h1>Stop waste emails?</h1>
      <p>We will keep scanning, but not email you about what we find.</p>
      <Form
        button="Stop the emails"
        onSend={async () => {
          await unsubscribe(token)
          await onDone()
          setDone(true)
        }}
      />
    </>
  )
}
