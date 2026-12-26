import { Component } from 'react'

import Problem from './Problem.jsx'

/** Shown instead of an empty white page when our own code breaks. React needs a class for this. */
export default class ErrorPage extends Component {
  state = { broken: false }

  static getDerivedStateFromError() {
    return { broken: true }
  }

  render() {
    if (!this.state.broken) return this.props.children
    return (
      <main className="content">
        <h1>This page stopped working</h1>
        <p>The mistake is on our side. Nothing in your AWS account was changed by this error.</p>
        <Problem message="Loading the page again usually helps." onRetry={() => location.reload()} />
        <p>
          <a href="/">Go to the home page</a>
        </p>
      </main>
    )
  }
}
