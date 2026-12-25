import { useCallback, useEffect, useState } from 'react'

const EVERY = 2000

/** Loads something, and keeps loading it again while `isBusy(data)` says work is going on. */
export default function useLive(load, isBusy) {
  const [data, setData] = useState(null)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    try {
      setData(await load())
      setError('')
    } catch (failure) {
      setError(failure.message)
    }
  }, [load])

  useEffect(() => {
    refresh()
  }, [refresh])

  const busy = Boolean(data && isBusy(data))
  useEffect(() => {
    if (!busy) return
    const timer = setInterval(refresh, EVERY)
    return () => clearInterval(timer)
  }, [busy, refresh])

  return { data, error, setData, setError, refresh, busy }
}
