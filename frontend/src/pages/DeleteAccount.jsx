import { useNavigate, useOutletContext } from 'react-router'

import { deleteAccount } from '../api/client.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'

export default function DeleteAccount() {
  const { user } = useOutletContext()
  const navigate = useNavigate()

  return (
    <main className="content narrow">
      <h1>Delete my account</h1>
      <p>
        This deletes the account for <strong>{user.email}</strong> for good: your name, email,
        password, connected AWS accounts, waste list and savings. It cannot be undone.
      </p>
      <p>Nothing in your AWS account changes. We only stop looking at it.</p>
      <Form
        button="Delete my account for good"
        danger
        onSend={async (details) => {
          await deleteAccount(details)
          navigate('/account-deleted', { replace: true })
        }}
      >
        <Field
          label="Your Cloud Cost Guard password"
          name="password"
          type="password"
          autoComplete="current-password"
          maxLength={128}
          hint="Never type your AWS password here."
        />
      </Form>
    </main>
  )
}
