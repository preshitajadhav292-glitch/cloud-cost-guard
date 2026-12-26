import { useCallback, useRef } from 'react'
import { Link, useOutletContext } from 'react-router'

import { getConnection, roleFileUrl, startConnection, verifyConnection } from '../api/client.js'
import useLive from '../api/useLive.js'
import Command from '../components/Command.jsx'
import Field from '../components/Field.jsx'
import Form from '../components/Form.jsx'
import Problem from '../components/Problem.jsx'

const CLOUDSHELL = 'https://ap-south-1.console.aws.amazon.com/cloudshell/home?region=ap-south-1'

const isChecking = ({ status, last_scan: scan }) =>
  status === 'pending' && ['queued', 'running'].includes(scan?.status)

export default function Connect() {
  const { user } = useOutletContext()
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
      <p>
        One command creates a read-only role in your own account. Then you type your account number
        here.
      </p>
      {user.sample_data && (
        <p className="note">
          You are using the pretend AWS, so skip step 1 and type <strong>123456789012</strong> in
          step 2.
        </p>
      )}

      <ol className="steps">
        <li>
          <h2>Run one command in AWS</h2>
          <p>
            Copy the command, then open{' '}
            <a href={CLOUDSHELL} target="_blank" rel="noreferrer">
              AWS CloudShell
            </a>
            . It is a free command window inside AWS, so there is nothing to install. Sign in if AWS
            asks.
          </p>
          <p>
            Paste it there, choose <strong>Paste</strong> if AWS asks, and press Enter. It takes
            about a minute, and ends by showing your account number.
          </p>
          <Command text={connection.setup_command} label="The command to paste" />
          <p className="quiet">
            It holds a code that is unique to you, so nobody else can use your role through us.
          </p>
          <details>
            <summary>CloudShell does not open? Use a file instead</summary>
            <p>AWS can keep CloudShell closed on a new account while it checks your details.</p>
            <ol>
              <li>
                <a href={roleFileUrl(connection.id)}>Download scan-role.yaml</a>.
              </li>
              <li>
                In the AWS console, open <strong>CloudFormation</strong>. Choose{' '}
                <strong>Create stack</strong>, then <strong>Upload a template file</strong>, and pick
                the file.
              </li>
              <li>
                Name the stack <strong>cloud-cost-guard</strong> and leave{' '}
                <strong>ExternalId</strong> as it is.
              </li>
              <li>
                Tick the box that lets CloudFormation create IAM resources, then choose{' '}
                <strong>Submit</strong>.
              </li>
              <li>
                When it says CREATE_COMPLETE, your account number is in the <strong>Outputs</strong>{' '}
                tab.
              </li>
            </ol>
          </details>
        </li>
        <li>
          <h2>Type your account number</h2>
          <Form
            button="Check connection"
            onSend={async (details) => setData(await verifyConnection(connection.id, details))}
          >
            <Field
              label="AWS account number"
              name="account_number"
              hint="12 digits. It is also in the top right corner of the AWS console."
              inputMode="numeric"
              autoComplete="off"
            />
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
          <li>It can read the public AWS price list.</li>
          <li>It cannot stop, delete, change or create anything.</li>
          <li>It cannot open a disk or read your files.</li>
        </ul>
      </section>
    </main>
  )
}
