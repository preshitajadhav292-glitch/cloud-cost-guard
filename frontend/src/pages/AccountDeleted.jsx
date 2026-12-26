import { useEffect } from 'react'
import { Link } from 'react-router'

export default function AccountDeleted({ onShow }) {
  // Only now, because forgetting the login any earlier would open the login page instead.
  useEffect(onShow, [])

  return (
    <>
      <h1>Your account is deleted</h1>
      <p role="status">Your data is gone, and we no longer look at your AWS account.</p>
      <p>
        One thing is left for you. In AWS, open <strong>CloudFormation</strong> and delete the
        stacks that you made for Cloud Cost Guard. That removes our roles from your account.
      </p>
      <Link to="/">Go to the home page</Link>
    </>
  )
}
