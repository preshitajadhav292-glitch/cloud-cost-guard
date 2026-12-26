import { useEffect, useState } from 'react'
import { useLocation } from 'react-router'

// These pages need nothing from the server, so nobody there is waiting for it.
const WORKS_WITHOUT = ['/', '/demo', '/demo/history', '/privacy']

/** Explains the wait when nobody used the site for a while and the free server fell asleep. */
export default function Waking() {
  const [waking, setWaking] = useState(false)
  const { pathname } = useLocation()

  useEffect(() => {
    const show = () => setWaking(true)
    const hide = () => setWaking(false)
    window.addEventListener('server-waking', show)
    window.addEventListener('server-awake', hide)
    return () => {
      window.removeEventListener('server-waking', show)
      window.removeEventListener('server-awake', hide)
    }
  }, [])

  return (
    <div role="status">
      {waking && !WORKS_WITHOUT.includes(pathname) && (
        <p className="waking">
          Our free server was asleep and is waking up. This can take a minute, so please keep this
          page open.
        </p>
      )}
    </div>
  )
}
