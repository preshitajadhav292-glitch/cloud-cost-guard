import { useEffect, useState } from 'react'

import { getReadiness } from './api/client.js'

const MESSAGES = {
  checking: 'Checking the server…',
  ready: 'The API and database are running.',
  down: 'The API or database is not answering.',
}

export default function App() {
  const [status, setStatus] = useState('checking')

  useEffect(() => {
    getReadiness()
      .then(() => setStatus('ready'))
      .catch(() => setStatus('down'))
  }, [])

  return (
    <main>
      <h1>Cloud Cost Guard</h1>
      <p>Finds AWS resources you are paying for but not using, and shows the waste in rupees.</p>
      <p className={`status ${status}`} role="status">
        {MESSAGES[status]}
      </p>
    </main>
  )
}
