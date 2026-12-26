import { useCallback, useRef } from 'react'
import { Link } from 'react-router'

import { getConnection, roleFileUrl, startConnection, verifyConnection } from '../api/client.js'
import useLive from '../api/useLive.js'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'
import Problem from '../components/Problem.jsx'

const isChecking = ({ status, last_scan: scan }) =>
  status === 'pending' && ['queued', 'running'].includes(scan?.status)

export default function Connect() {
  const id = useRef(null)
  const load = useCallback(async () => {
    const connection = await (id.current ? getConnection(id.current) : startConnection())
    id.current = connection.id
    return connection
  }, [])
  const { data: connection, error, setData, refresh, busy } = useLive(load, isChecking)

  if (!connection) {
    return (
      <main className="content">
        {error ? <Problem message={error} onRetry={refresh} /> : <p>Loading…</p>}
      </main>
    )
  }

  if (connection.status === 'active') {
    return (
      <main className="content">
        <h1>Connected</h1>
        <p role="status">
          We can read AWS account {connection.aws_account_id}, and nothing more. Your first scan has
          started.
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
      <h1>Connect your AWS account</h1>
      <p>You create a read-only role in your own account, then paste its name here.</p>

      <ol className="steps">
        <li>
          <h2>Download your role file</h2>
          <p>It contains a code that is unique to you, so nobody else can use your role through us.</p>
          <a href={roleFileUrl(connection.id)} className="button plain">
            Download scan-role.yaml
          </a>
        </li>
        <li>
          <h2>Create the role in AWS</h2>
          <ol>
            <li>
              Sign in to the AWS console and open <strong>CloudFormation</strong>.
            </li>
            <li>
              Choose <strong>Create stack</strong>, then <strong>Upload a template file</strong>, and
              pick the file you downloaded.
            </li>
            <li>
              Give the stack any name. Check that <strong>ExternalId</strong> shows your code, and
              leave it as it is: <code>{connection.external_id}</code>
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
            button="Check connection"
            onSend={async (details) => setData(await verifyConnection(connection.id, details))}
          >
            <Field label="Role ARN" name="role_arn" autoComplete="off" spellCheck="false" />
          </Form>
          <div role="status">
            {busy && <p>Checking your role with AWS…</p>}
            {connection.status === 'failed' && <p className="error">{connection.last_error}</p>}
          </div>
        </li>
      </ol>

      <section className="note">
        <h2>What this role allows</h2>
        <ul>
          <li>It can list servers, disks, IP addresses and snapshots, and read CPU use.</li>
          <li>It cannot stop, delete, change or create anything.</li>
          <li>It cannot open a disk or read your files.</li>
        </ul>
      </section>
    </main>
  )
}
