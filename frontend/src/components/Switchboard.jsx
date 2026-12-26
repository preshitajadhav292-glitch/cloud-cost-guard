import { useState } from 'react'

import { SAMPLE } from '../demo/sample.js'
import { price, rupees } from '../format.js'

/** The sample account as a board of switches. Switching one off takes it out of the total. */
export default function Switchboard() {
  const [off, setOff] = useState([])
  const isOn = ({ id }) => !off.includes(id)
  const flip = ({ id }) =>
    setOff(off.includes(id) ? off.filter((other) => other !== id) : [...off, id])
  const wasted = SAMPLE.filter(isOn).reduce((total, item) => total + item.rupees_per_month, 0)

  return (
    <section className="board" aria-label="Sample account">
      <p className="tag">Sample account, not real data</p>
      <p className="meter">
        <span>Wasted every month</span>
        <strong aria-live="polite">{rupees(wasted)}</strong>
      </p>
      <ul>
        {SAMPLE.map((item) => (
          <li key={item.id}>
            <button
              type="button"
              className={item.id === 'oversized' ? 'dial' : 'rocker'}
              aria-pressed={isOn(item)}
              aria-label={`${item.label}, ${price(item)} a month`}
              onClick={() => flip(item)}
            >
              <span />
            </button>
            <strong aria-hidden="true">{item.label}</strong>
            <span className="price" aria-hidden="true">
              {price(item)}
            </span>
          </li>
        ))}
      </ul>
    </section>
  )
}
