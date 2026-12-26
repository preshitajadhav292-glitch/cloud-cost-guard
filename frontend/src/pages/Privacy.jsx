import { Link } from 'react-router'

import logo from '../assets/logo-line.png'

// Set when the website is built. Until there is an address, the page does not mention one.
const CONTACT = import.meta.env.VITE_CONTACT_EMAIL

export default function Privacy() {
  return (
    <>
      <header className="member-bar">
        <Link to="/">
          <img src={logo} alt="Cloud Cost Guard, back to the home page" width="560" height="78" />
        </Link>
      </header>
      <main className="content narrow privacy">
        <div>
          <h1>Privacy</h1>
          <p>What we read, what we keep, and how to remove it.</p>
        </div>

        <section>
          <h2>What we read in your AWS account</h2>
          <p>
            Lists of servers, disks, IP addresses, snapshots and machine images, and how busy each
            server’s processor was. We cannot open your disks or read your files.
          </p>
          <p>We never ask for your AWS password or access keys.</p>
        </section>

        <section>
          <h2>What we keep</h2>
          <ul>
            <li>Your name and email address.</li>
            <li>Your password, only in a scrambled form that we cannot turn back.</li>
            <li>
              Your AWS account number, and the names and secret codes of the roles you made for us.
            </li>
            <li>
              The waste we found: each item’s ID, name, region, type, size, cost and processor use,
              and the address itself for an unused IP address.
            </li>
            <li>When we scanned, which emails we sent, and what you asked us to clean up.</li>
          </ul>
        </section>

        <section>
          <h2>How long we keep it</h2>
          <ul>
            <li>Your account and its data: until you delete your account.</li>
            <li>A disconnected AWS account: hidden straight away, deleted with your account.</li>
            <li>A signup that was never finished: about 7 days.</li>
            <li>A login: 14 days, or until you log out.</li>
            <li>
              Your internet address, used to stop password guessing: up to about an hour and a
              quarter.
            </li>
          </ul>
        </section>

        <section>
          <h2>Who else sees it</h2>
          <p>
            We do not sell your data or show adverts. The companies that host this website and
            deliver its emails handle your data for us. A monitoring service keeps our technical log
            for about two weeks. We keep names and email addresses out of it. Nobody else gets anything.
          </p>
          <p>
            Our admin page shows only totals for everyone together: how many people signed up, how
            much waste was found and how much was saved.
          </p>
          <p>We use one cookie, to keep you logged in. There is no tracking.</p>
        </section>

        <section>
          <h2>Deleting your account</h2>
          <p>
            Log in and choose <Link to="/delete-account">Delete my account</Link>. Your data is
            deleted straight away.
          </p>
          <p>
            One thing stays: the history of what was connected and cleaned up. It holds AWS account
            numbers, and the name, ID, region and cost of items you asked us to clean up. It does
            not hold your name or email.
          </p>
        </section>

        {CONTACT && (
          <section>
            <h2>Questions</h2>
            <p>
              Write to <a href={`mailto:${CONTACT}`}>{CONTACT}</a>.
            </p>
          </section>
        )}
      </main>
    </>
  )
}
