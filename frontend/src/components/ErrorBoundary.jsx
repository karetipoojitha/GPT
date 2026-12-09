import { Component } from 'react'

// If any component throws while rendering, React would normally unmount the whole
// app and leave a blank white page. An error boundary catches that and shows a
// way back instead. It must be a class component: React has no hook for this yet.
export default class ErrorBoundary extends Component {
  state = { error: null }

  static getDerivedStateFromError(error) {
    return { error }
  }

  componentDidCatch(error, info) {
    // Visible in the browser's developer console (F12) for debugging.
    console.error('MoodGPT crashed while rendering:', error, info.componentStack)
  }

  render() {
    if (!this.state.error) return this.props.children
    return (
      <div className="crash" role="alert">
        <h1>Something went wrong</h1>
        <p>MoodGPT hit an unexpected problem while showing this page. Your chats are saved.</p>
        <div className="crash-actions">
          <button className="primary" onClick={() => window.location.reload()}>Reload</button>
          <button className="toggle" onClick={() => { window.location.hash = ''; window.location.reload() }}>
            Start a new chat
          </button>
        </div>
      </div>
    )
  }
}
