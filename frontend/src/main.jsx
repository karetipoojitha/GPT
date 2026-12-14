import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles/index.css'
import App from './App.jsx'
import AuthGate from './components/AuthGate'
import ErrorBoundary from './components/ErrorBoundary'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <ErrorBoundary>
      <AuthGate>{({ user, logout }) => <App user={user} onLogout={logout} />}</AuthGate>
    </ErrorBoundary>
  </StrictMode>,
)
