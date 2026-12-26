import { useLayoutEffect } from 'react'
import { NavigationType, useLocation, useNavigationType } from 'react-router'

const positions = new Map() // how far down each visited page was, until the site is closed
const TOUCHING = ['wheel', 'touchstart', 'pointerdown', 'keydown']

/** The browser does all this by itself when a website loads whole pages, but ours does not. */
export default function PageChange() {
  const { key, pathname, hash } = useLocation()
  // The browser moves to links like #how itself, and gives them all the same key.
  const place = key + pathname + hash
  const type = useNavigationType()

  useLayoutEffect(() => {
    const goBackTo = type === NavigationType.Pop ? positions.get(place) : 0
    let stop = () => {}
    if (goBackTo !== undefined && !hash) {
      // Tab and screen readers continue from the new page, not from the link that is gone.
      const page = document.querySelector('main')
      if (page) {
        page.tabIndex = -1 // lets our code move the focus here, but adds no extra Tab stop
        page.focus({ preventScroll: true })
      }
      stop = scrollWhenLongEnough(goBackTo)
    }
    const remember = () => positions.set(place, window.scrollY)
    window.addEventListener('scroll', remember)
    return () => {
      stop()
      window.removeEventListener('scroll', remember)
    }
  }, [place, hash, type])

  return null
}

/** The list on the page may still be loading, so try again each time the page grows. */
function scrollWhenLongEnough(top) {
  const page = new ResizeObserver(() => {
    window.scrollTo(0, top)
    if (window.scrollY >= top - 1) stop()
  })
  function stop() {
    page.disconnect()
    for (const name of TOUCHING) window.removeEventListener(name, stop)
  }
  for (const name of TOUCHING) window.addEventListener(name, stop) // never pull the page away
  page.observe(document.body)
  return stop
}
