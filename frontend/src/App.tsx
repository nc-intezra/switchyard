import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { BrowserRouter, Navigate, NavLink, Outlet, Route, Routes } from 'react-router-dom'
import { api, ApiError } from './api'
import type { AuditEvent } from './api'
import { AuthProvider, useAuth } from './auth'
import { ChangeDetailPage, ChangesPage } from './pages/Changes'
import CredentialsPage from './pages/Credentials'
import DevicesPage from './pages/Devices'
import ExternalServicesPage from './pages/ExternalServices'
import GroupsPage from './pages/Groups'
import { hasRole } from './ui'

function LoginPage() {
  const { user, login } = useAuth()
  const [username, setUsername] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/" replace />

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(username, password)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not reach Switchyard')
    } finally {
      setBusy(false)
    }
  }

  return (
    <main className="login">
      <form onSubmit={submit} className="card">
        <h1>Switchyard</h1>
        <p className="muted">Sign in with your local or directory account.</p>
        <label>
          Username
          <input
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoComplete="username"
            autoFocus
            required
          />
        </label>
        <label>
          Password
          <input
            type="password"
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password"
            required
          />
        </label>
        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}
        <button type="submit" disabled={busy}>
          {busy ? 'Signing in…' : 'Sign in'}
        </button>
      </form>
    </main>
  )
}

function Shell() {
  const { user, loading, logout } = useAuth()
  if (loading) return <p className="muted pad">Loading…</p>
  if (!user) return <Navigate to="/login" replace />
  return (
    <div className="shell">
      <header>
        <strong>Switchyard</strong>
        <nav>
          <NavLink to="/" end>
            Overview
          </NavLink>
          <NavLink to="/devices">Devices</NavLink>
          <NavLink to="/groups">Groups</NavLink>
          <NavLink to="/changes">Changes</NavLink>
          {hasRole(user, 'operator') && <NavLink to="/credentials">Credentials</NavLink>}
          <NavLink to="/external-services">External services</NavLink>
          <NavLink to="/audit">Audit log</NavLink>
        </nav>
        <span className="muted">
          {user.display_name ?? user.username} · {user.role}
        </span>
        <button className="link" onClick={logout}>
          Sign out
        </button>
      </header>
      <main className="pad">
        <Outlet />
      </main>
    </div>
  )
}

function Overview() {
  return (
    <section>
      <h2>Overview</h2>
      <p className="muted">
        Browse devices synced from NetBox, build device groups, manage device credentials, and
        push config changes with a dry-run first. The datacenter map arrives in the next step.
      </p>
    </section>
  )
}

function AuditPage() {
  const [events, setEvents] = useState<AuditEvent[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  useEffect(() => {
    api
      .audit()
      .then(setEvents)
      .catch((e: Error) => setError(e.message))
  }, [])
  if (error) return <p className="error">{error}</p>
  if (!events) return <p className="muted">Loading…</p>
  return (
    <section>
      <h2>Audit log</h2>
      <table>
        <thead>
          <tr>
            <th>Time</th>
            <th>Actor</th>
            <th>Action</th>
            <th>Target</th>
            <th>Outcome</th>
            <th>From</th>
          </tr>
        </thead>
        <tbody>
          {events.map((e) => (
            <tr key={e.id}>
              <td>{new Date(e.at).toLocaleString()}</td>
              <td>{e.actor}</td>
              <td>{e.action}</td>
              <td>{e.target ?? ''}</td>
              <td className={e.outcome === 'success' ? '' : 'error'}>{e.outcome}</td>
              <td>{e.client_addr ?? ''}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<LoginPage />} />
          <Route element={<Shell />}>
            <Route index element={<Overview />} />
            <Route path="/devices" element={<DevicesPage />} />
            <Route path="/groups" element={<GroupsPage />} />
            <Route path="/changes" element={<ChangesPage />} />
            <Route path="/changes/:id" element={<ChangeDetailPage />} />
            <Route path="/credentials" element={<CredentialsPage />} />
            <Route path="/external-services" element={<ExternalServicesPage />} />
            <Route path="/audit" element={<AuditPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
