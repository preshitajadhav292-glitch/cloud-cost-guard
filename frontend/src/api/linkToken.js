// Email links look like /reset-password#token=abc. Read the token once, when the site opens,
// then take it out of the address bar so it is not left in the browser history.
const token = new URLSearchParams(window.location.hash.slice(1)).get('token')
if (token) window.history.replaceState(null, '', window.location.pathname)

export default token
