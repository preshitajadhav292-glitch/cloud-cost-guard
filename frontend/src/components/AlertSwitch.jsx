import { useState } from 'react'
import { useOutletContext } from 'react-router'

import { saveSettings } from '../api/client.js'

export default function AlertSwitch() {
  const { user, setUser } = useOutletContext()
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')

  async function change(event) {
    const { checked } = event.target
    setSaving(true)
    setError('')
    try {
      setUser(await saveSettings({ alerts_enabled: checked }))
    } catch (failure) {
      setError(failure.message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <section className="note">
      <label className="switch">
        <input
          type="checkbox"
          checked={user.alerts_enabled}
          disabled={saving}
          onChange={change}
        />
        Email me when you find new waste
      </label>
      <p className="quiet">
        We scan every day at 2:00 am India time. You get at most one email a day, to {user.email},
        and none when there is nothing new.
      </p>
      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}
    </section>
  )
}
