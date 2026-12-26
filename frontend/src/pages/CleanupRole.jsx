import { useCallback } from 'react'
import { Link, useParams } from 'react-router'

import { cleanupFileUrl, getConnection, switchCleanupOn } from '../api/client.js'
import useLive from '../api/useLive.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'
import Problem from '../components/Problem.jsx'

const isChecking = (connection) => connection.cleanup_status === 'pending'

export default function CleanupRole() {
  const { id } = useParams()
  const load = useCallback(() => getConnection(id), [id])
  const { data: connection, error, setData, refresh, busy } = useLive(load, isChecking)

  if (!connection) {
    return (
      <main className="content">
        {error ? <Problem message={error} onRetry={refresh} /> : <p>Loading…</p>}
      </main>
    )
  }

  if (connection.cleanup_status === 'active') {
    return (
      <main className="content">
        <h1>Cleanup is on</h1>
        <p role="status">
          Nothing in AWS account {connection.aws_account_id} changes until you approve it, one thing
          at a time.
        </p>
        <p>
          <Link to="/dashboard" className="button">
            Go to my dashboard
          </Link>
        </p>
      </main>
    )
  }

  return (
    <main className="content">
      <h1>Switch cleanup on</h1>
      <p>
        This is a second role, separate from the read-only one. It is optional. You can switch it
        off again any time.
      </p>

      <ol className="steps">
        <li>
          <h2>Download your cleanup role file</h2>
          <p>It has its own code, different from the code for scanning.</p>
          <a href={cleanupFileUrl(connection.id)} className="button plain">
            Download cleanup-role.yaml
          </a>
        </li>
        <li>
          <h2>Create the role in AWS</h2>
          <ol>
            <li>
              In AWS account {connection.aws_account_id}, open <strong>CloudFormation</strong>.
            </li>
            <li>
              Choose <strong>Create stack</strong>, then <strong>Upload a template file</strong>, and
              pick the file you downloaded.
            </li>
            <li>
              Give the stack a new name. Check that <strong>ExternalId</strong> shows this code:{' '}
              <code>{connection.cleanup_external_id}</code>
            </li>
            <li>
              Tick the box that lets CloudFormation create IAM resources, then choose{' '}
              <strong>Submit</strong>.
            </li>
          </ol>
        </li>
        <li>
          <h2>Paste the role here</h2>
          <p>
            When the stack says CREATE_COMPLETE, open its <strong>Outputs</strong> tab and copy the
            value called RoleArn.
          </p>
          <Form
            button="Switch cleanup on"
            onSend={async (details) => setData(await switchCleanupOn(connection.id, details))}
          >
            <Field label="Role ARN" name="role_arn" autoComplete="off" spellCheck="false" />
          </Form>
          <div role="status">
            {busy && <p>Checking your role with AWS…</p>}
            {connection.cleanup_status === 'failed' && (
              <p className="error">{connection.cleanup_error}</p>
            )}
          </div>
        </li>
      </ol>

      <section className="note">
        <h2>What this role allows</h2>
        <ul>
          <li>It can stop a server, and delete a disk, an IP address or a snapshot.</li>
          <li>It cannot create anything, delete a server or open your files.</li>
          <li>
            Tag anything in AWS with <strong>CostGuardProtect</strong> set to{' '}
            <strong>true</strong>, and AWS itself refuses to let us touch it.
          </li>
        </ul>
      </section>
    </main>
  )
}
