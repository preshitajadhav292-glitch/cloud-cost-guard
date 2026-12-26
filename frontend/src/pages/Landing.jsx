import { Link } from 'react-router'

import logo from '../assets/logo-line.png'
import Switchboard from '../components/Switchboard.jsx'
import { RUPEES_PER_DOLLAR } from '../demo/sample.js'

// Set when the website is built. Until cleanup works on the live site, the page says so.
const HAS_CLEANUP = import.meta.env.VITE_CLEANUP === 'on'

const RULES = [
  {
    waste: 'Idle server',
    flagged: 'Ran for 7 days, and its CPU averaged under 5% every day',
    cleanup: 'Stops it, never deletes it',
    undo: 'Yes, start it again',
  },
  {
    waste: 'Unattached disk',
    flagged: 'No server is using it',
    cleanup: 'Deletes it',
    undo: 'No',
  },
  {
    waste: 'Unused IP address',
    flagged: 'Attached to nothing',
    cleanup: 'Releases it',
    undo: 'No',
  },
  {
    waste: 'Old snapshot',
    flagged: 'Older than 30 days',
    cleanup: 'Deletes it, unless a machine image needs it',
    undo: 'No',
  },
  {
    waste: 'Oversized server',
    flagged: 'In use, but its CPU never passed 40% in 14 days',
    cleanup: 'Advice only, you resize it yourself',
    undo: 'You stay in control',
  },
]

/** Asks the server for nothing, so it opens at once even when our free server is asleep. */
export default function Landing({ user }) {
  const start = user ? (
    <Link className="button" to="/dashboard">
      Open my dashboard
    </Link>
  ) : (
    <Link className="button" to="/signup">
      Check my AWS account
    </Link>
  )

  return (
    <div className="landing">
      <div className="hero">
        <header className="wide">
          <img src={logo} alt="Cloud Cost Guard" width="560" height="78" />
          <nav aria-label="Main">
            <a href="#how">How it works</a>
            <a href="#safety">Safety</a>
            <a href="#price">Pricing</a>
            {!user && <Link to="/login">Log in</Link>}
          </nav>
        </header>
        <div className="wide opening">
          <div>
            <h1>See what you left switched on in AWS</h1>
            <p>
              Cloud Cost Guard checks your AWS account every night, shows the waste in rupees, and
              emails you when something new appears. Nothing is cleaned up until you approve it.
            </p>
            <div className="actions">
              {start}
              <Link className="button plain" to="/demo">
                Open the live demo
              </Link>
            </div>
            <p className="quiet">Free for students and small startups.</p>
          </div>
          <div>
            <Switchboard />
            <p className="quiet">
              Try the switches. Priced at AWS Mumbai list prices, with $1 at ₹{RUPEES_PER_DOLLAR}.
            </p>
          </div>
        </div>
      </div>

      <main>
        <section id="how" className="wide">
          <h2>Set it up once, then it checks every night</h2>
          <ol className="stages">
            <li>
              <h3>Connect</h3>
              <p>
                Create a read-only role in your AWS account by following our guide. You never give
                us a password or a key.
              </p>
            </li>
            <li>
              <h3>We scan at 2:00 am</h3>
              <p>
                Every region that is switched on in your account is checked against five rules, and
                each problem is priced in rupees.
              </p>
            </li>
            <li>
              <h3>You get one email</h3>
              <p>Only when there is new waste, and never more than one a day.</p>
            </li>
            <li>
              <h3>You decide</h3>
              <p>
                Deal with it, or mark it as needed. Every cleanup that you approve goes into your
                history.
              </p>
            </li>
          </ol>
        </section>

        <div className="band">
          <section className="wide">
            <h2>Five kinds of waste it looks for</h2>
            <table className="rules">
              <thead>
                <tr>
                  <th scope="col">Waste</th>
                  <th scope="col">Flagged when</th>
                  <th scope="col">What cleanup does</th>
                  <th scope="col">Can you undo it?</th>
                </tr>
              </thead>
              <tbody>
                {RULES.map((rule) => (
                  <tr key={rule.waste}>
                    <th scope="row">{rule.waste}</th>
                    <td data-label="Flagged when:">{rule.flagged}</td>
                    <td data-label="Cleanup:">{rule.cleanup}</td>
                    <td data-label="Undo:">{rule.undo}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!HAS_CLEANUP && (
              <p>
                <strong>Cleanup is not switched on for real accounts yet.</strong> For now you
                clean up in the AWS console yourself. You can try approving a cleanup in the{' '}
                <Link to="/demo">live demo</Link>.
              </p>
            )}
          </section>
        </div>

        <section id="safety" className="wide safety">
          <h2>It can look, but it cannot touch</h2>
          <div>
            <h3>Scanning is read-only</h3>
            <p>
              The scan role can list your resources and read CPU numbers. It cannot open a disk,
              read your files or change anything. Delete the role and our access ends.
            </p>
          </div>
          <div>
            <h3>Cleanup is a separate choice</h3>
            <p>
              It needs a second role that you add only if you want it. Give anything the tag{' '}
              <strong>CostGuardProtect = true</strong>, and that role does not allow us to touch it.
            </p>
          </div>
        </section>

        <div className="price-band">
          <section id="price" className="wide">
            <p className="zero">₹0</p>
            <div>
              <h2>Free, with no card needed</h2>
              <p>Scans, rupee prices and email alerts are all included. There is no paid plan.</p>
            </div>
            {start}
          </section>
        </div>
      </main>

      <footer className="wide">
        <span>Built by Preshita Jadhav in Nashik.</span>
        <span>Not affiliated with Amazon Web Services.</span>
        <nav aria-label="More">
          <Link to="/demo">Live demo</Link>
          <Link to="/privacy">Privacy</Link>
          {!user && <Link to="/signup">Sign up</Link>}
        </nav>
      </footer>
    </div>
  )
}
