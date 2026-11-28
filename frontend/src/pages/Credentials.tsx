import { useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError } from '../api'
import type { Credential, InventoryStatus } from '../api'
import { useAuth } from '../auth'
import { ago, ErrorText, hasRole } from '../ui'

const EMPTY = { name: '', description: '', username: '', password: '', enable_secret: '' }

export default function CredentialsPage() {
  const { user } = useAuth()
  const isAdmin = hasRole(user, 'admin')
  const [creds, setCreds] = useState<Credential[] | null>(null)
  const [status, setStatus] = useState<InventoryStatus | null>(null)
  const [form, setForm] = useState(EMPTY)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    api.credentials().then(setCreds).catch((e) => setError(e.message))
  }
  useEffect(load, [])
  useEffect(() => {
    api.inventoryStatus().then(setStatus).catch(() => {})
  }, [])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.createCredential({
        ...form,
        description: form.description || null,
        enable_secret: form.enable_secret || null,
      })
      setForm(EMPTY)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the credential')
    }
  }

  async function remove(c: Credential) {
    setError(null)
    try {
      await api.deleteCredential(c.id)
      load()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not delete')
    }
  }

  return (
    <section>
      <h2>Device credentials</h2>
      <p className="muted">
        Passwords and enable secrets are encrypted in the database and can't be viewed again once
        saved. Assign a credential to devices on the Devices page.
      </p>
      {status && !status.credential_key_configured && (
        <p className="error">
          SWITCHYARD_CREDENTIAL_KEY is not set, so credentials can't be stored yet.
        </p>
      )}
      <ErrorText error={error} />
      {creds && (
        <table>
          <thead>
            <tr>
              <th>Name</th>
              <th>Username</th>
              <th>Password</th>
              <th>Enable secret</th>
              <th>Updated</th>
              {isAdmin && <th />}
            </tr>
          </thead>
          <tbody>
            {creds.map((c) => (
              <tr key={c.id}>
                <td>
                  <strong>{c.name}</strong>
                  {c.description && <div className="muted">{c.description}</div>}
                </td>
                <td className="mono">{c.username}</td>
                <td className="muted">•••••••• encrypted</td>
                <td className="muted">{c.has_enable_secret ? '•••••••• encrypted' : '—'}</td>
                <td>{ago(c.updated_at)}</td>
                {isAdmin && (
                  <td>
                    <button className="link danger" onClick={() => remove(c)}>
                      Delete
                    </button>
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {isAdmin && (
        <form className="panel" onSubmit={submit}>
          <h3>New credential</h3>
          <div className="grid">
            <label>
              Name
              <input
                value={form.name}
                placeholder="netops-ssh"
                onChange={(e) => setForm({ ...form, name: e.target.value })}
                required
              />
            </label>
            <label>
              Description
              <input
                value={form.description}
                onChange={(e) => setForm({ ...form, description: e.target.value })}
              />
            </label>
            <label>
              Username
              <input
                value={form.username}
                autoComplete="off"
                onChange={(e) => setForm({ ...form, username: e.target.value })}
                required
              />
            </label>
            <label>
              Password
              <input
                type="password"
                autoComplete="new-password"
                value={form.password}
                onChange={(e) => setForm({ ...form, password: e.target.value })}
                required
              />
            </label>
            <label>
              Enable secret (optional)
              <input
                type="password"
                autoComplete="new-password"
                value={form.enable_secret}
                onChange={(e) => setForm({ ...form, enable_secret: e.target.value })}
              />
            </label>
          </div>
          <div className="actions">
            <button type="submit">Save credential</button>
          </div>
        </form>
      )}
    </section>
  )
}
