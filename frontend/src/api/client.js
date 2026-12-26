const API_URL = '/api/v1'

export class ApiError extends Error {
  constructor(message, status) {
    super(message)
    this.status = status
  }
}

async function request(method, path, body) {
  let response
  try {
    response = await fetch(API_URL + path, {
      method,
      credentials: 'include', // send the login cookie
      headers: body ? { 'Content-Type': 'application/json' } : {},
      body: body ? JSON.stringify(body) : undefined,
    })
  } catch {
    throw new ApiError('We cannot reach the server. Please try again in a minute.', 0)
  }
  if (response.status === 204) return null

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
