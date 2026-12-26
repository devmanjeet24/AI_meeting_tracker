import { Component } from "react"

export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    console.error("UI error:", error, info?.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div role="alert" className="flex min-h-screen flex-col items-center justify-center gap-4 p-6 text-center">
        <h1 className="text-xl font-semibold">Something went wrong</h1>
        <p className="max-w-md text-sm opacity-70">This page hit an unexpected error. Your data is safe. Try again, or go back to the dashboard.</p>
        <div className="flex gap-3">
          <button type="button" className="rounded-lg border px-4 py-2 text-sm" onClick={() => this.setState({ error: null })}>Try again</button>
          <a className="rounded-lg border px-4 py-2 text-sm" href="/dashboard">Dashboard</a>
        </div>
      </div>
    )
  }
}
