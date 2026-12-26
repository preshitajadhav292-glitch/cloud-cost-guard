import { useCallback, useEffect, useState } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'

import { getMe } from './api/client.js'
import AccountLayout from './components/AccountLayout.jsx'
import DemoLayout from './components/DemoLayout.jsx'
import MemberLayout from './components/MemberLayout.jsx'
import PageChange from './components/PageChange.jsx'
import Waking from './components/Waking.jsx'
import AccountDeleted from './pages/AccountDeleted.jsx'
import Admin from './pages/Admin.jsx'
import CleanupRole from './pages/CleanupRole.jsx'
import Connect from './pages/Connect.jsx'
import Dashboard from './pages/Dashboard.jsx'
import DeleteAccount from './pages/DeleteAccount.jsx'
import ForgotPassword from './pages/ForgotPassword.jsx'
import History from './pages/History.jsx'
import Landing from './pages/Landing.jsx'
import Login from './pages/Login.jsx'
import Privacy from './pages/Privacy.jsx'
import ResetPassword from './pages/ResetPassword.jsx'
import Signup from './pages/Signup.jsx'
import Unsubscribe from './pages/Unsubscribe.jsx'
import VerifyEmail from './pages/VerifyEmail.jsx'

export default function App() {
  const [user, setUser] = useState(null)
  const [checking, setChecking] = useState(true)
  const [problem, setProblem] = useState('') // public pages still work when the server is down

  const checkLogin = useCallback(
    () =>
      getMe()
        .then((found) => {
          setUser(found)
          setProblem('')
        })
        .catch((failure) => setProblem(failure.message))
        .finally(() => setChecking(false)),
    [],
  )

  useEffect(() => {
    checkLogin()
    const loggedOut = () => setUser(null)
    window.addEventListener('logged-out', loggedOut)
    return () => window.removeEventListener('logged-out', loggedOut)
  }, [checkLogin])

  const forgetUser = () => setUser(null)
  const refreshUser = () => getMe().then(setUser, () => {})
  return (
    <BrowserRouter>
      <Waking />
      <Routes>
        <Route path="/" element={<Landing user={user} />} />
        <Route
          element={
            <MemberLayout
              user={user}
              setUser={setUser}
              checking={checking}
              problem={problem}
              onRetry={checkLogin}
            />
          }
        >
          <Route path="/dashboard" element={<Dashboard />} />
          <Route path="/connect" element={<Connect />} />
          <Route path="/cleanup-role/:id" element={<CleanupRole />} />
          <Route path="/history" element={<History />} />
          <Route path="/admin" element={<Admin />} />
          <Route path="/delete-account" element={<DeleteAccount />} />
        </Route>
        <Route element={<DemoLayout user={user} />}>
          <Route path="/demo" element={<Dashboard isDemo />} />
          <Route path="/demo/history" element={<History />} />
        </Route>
        <Route path="/privacy" element={<Privacy />} />
        <Route element={<AccountLayout />}>
          <Route path="/account-deleted" element={<AccountDeleted onShow={forgetUser} />} />
          <Route path="/signup" element={<Signup />} />
          <Route path="/login" element={<Login user={user} onLogin={setUser} />} />
          <Route path="/verify-email" element={<VerifyEmail />} />
          <Route path="/forgot-password" element={<ForgotPassword />} />
          <Route path="/unsubscribe" element={<Unsubscribe onDone={refreshUser} />} />
          <Route path="/reset-password" element={<ResetPassword onReset={forgetUser} />} />
        </Route>
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
      <PageChange />
    </BrowserRouter>
  )
}
