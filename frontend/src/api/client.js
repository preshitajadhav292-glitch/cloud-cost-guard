const API_URL = '/api/v1'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

const UNREACHABLE = 'We cannot reach the server. Please try again in a minute.'

function send(method, path, body) {
  return fetch(API_URL + path, {
    method,
    credentials: 'include', // send the login cookie
    headers: body ? { 'Content-Type': 'application/json' } : {},
    body: body ? JSON.stringify(body) : undefined,
  }).catch(() => {
    throw new ApiError(UNREACHABLE, 0)
  })
}

// Our free server falls asleep after 15 quiet minutes, and needs about a minute to wake up.
const STAYS_AWAKE = 10 * 60 * 1000
const GIVE_UP_AFTER = 2 * 60 * 1000
const ASLEEP = [502, 503, 504] // what the website answers while the server is still starting
let lastAnswer = -Infinity
let waking = null

async function wakeUp() {
  const start = performance.now()
  const slow = setTimeout(() => window.dispatchEvent(new Event('server-waking')), 3000)
  try {
    while (ASLEEP.includes((await send('GET', '/me')).status)) {
      if (performance.now() - start > GIVE_UP_AFTER) throw new ApiError(UNREACHABLE, 0)
      await new Promise((resolve) => setTimeout(resolve, 3000))
    }
    lastAnswer = performance.now()
  } finally {
    clearTimeout(slow)
    waking = null
    window.dispatchEvent(new Event('server-awake'))
  }
}

async function request(method, path, body) {
  // Wake the server with a harmless question first. If we sent a form to a sleeping server, we
  // could not know whether it arrived, and sending it twice could do something twice.
  if (performance.now() - lastAnswer > STAYS_AWAKE) await (waking ??= wakeUp())

  const response = await send(method, path, body)
  if (ASLEEP.includes(response.status)) {
    lastAnswer = -Infinity
    throw new ApiError(UNREACHABLE, response.status)
  }
  lastAnswer = performance.now()
  if (response.status === 204) return null

  // Without a server behind it, the website answers every address with a page instead of data.
  const isData = response.headers.get('content-type')?.includes('json')
  if (response.ok && !isData) throw new ApiError(UNREACHABLE, 0)
  const data = await response.json().catch(() => ({}))
  if (response.ok) return data
  // The login ended while the page was open. App.jsx listens for this and shows the login page.
  if (response.status === 401 && path !== '/auth/login') window.dispatchEvent(new Event('logged-out'))
  if (typeof data.detail === 'string') throw new ApiError(data.detail, response.status)
  if (response.status === 422) throw new ApiError('Please check the details and try again.', 422)
  throw new ApiError('Something went wrong on our side. Please try again.', response.status)
}

export const signup = (email) => request('POST', '/auth/signup', { email })
export const verifyEmail = (token, details) =>
  request('POST', '/auth/verify-email', { token, ...details })
export const login = (details) => request('POST', '/auth/login', details)
export const logout = () => request('POST', '/auth/logout')
export const forgotPassword = (email) => request('POST', '/auth/forgot-password', { email })
export const resetPassword = (token, password) =>
  request('POST', '/auth/reset-password', { token, password })

export const unsubscribe = (token) => request('POST', '/alerts/unsubscribe', { token })
export const saveSettings = (settings) => request('PATCH', '/me', settings)

export const deleteAccount = (details) => request('POST', '/me/delete', details)

export const getDashboard = () => request('GET', '/dashboard')
export const startConnection = () => request('POST', '/connections')
export const getConnection = (id) => request('GET', `/connections/${id}`)
export const verifyConnection = (id, details) =>
  request('POST', `/connections/${id}/verify`, details)
export const scanNow = (id) => request('POST', `/connections/${id}/scans`)
export const disconnect = (id) => request('DELETE', `/connections/${id}`)
export const roleFileUrl = (id) => `${API_URL}/connections/${id}/template`

export const cleanupFileUrl = (id) => `${API_URL}/connections/${id}/cleanup-template`
export const switchCleanupOn = (id, details) =>
  request('PUT', `/connections/${id}/cleanup-role`, details)
export const switchCleanupOff = (id) => request('DELETE', `/connections/${id}/cleanup-role`)

export const prepareCleanup = (findingId) => request('POST', `/findings/${findingId}/cleanup`)
export const approveCleanup = (id, details) =>
  request('POST', `/cleanups/${id}/approve`, details)
export const cancelCleanup = (id) => request('POST', `/cleanups/${id}/cancel`)
export const getHistory = (before) =>
  request('GET', before ? `/audit-log?before=${before}` : '/audit-log')

export const getAdminTotals = () => request('GET', '/admin/totals')

export const dismissFinding = (id) => request('POST', `/findings/${id}/dismiss`)
export const reopenFinding = (id) => request('POST', `/findings/${id}/reopen`)

export async function getMe() {
  try {
    return await request('GET', '/me')
  } catch (error) {
    if (error.status === 401) return null // not logged in
    throw error
  }
}
