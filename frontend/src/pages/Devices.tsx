import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate } from 'react-router-dom'
import { api, ApiError, PLATFORM_LABELS } from '../api'
import type { Credential, Device } from '../api'
import { useAuth } from '../auth'
import { Chip, ErrorText, hasRole, PlatformCell, RackCell } from '../ui'

function message(err: unknown): string {
  return err instanceof ApiError ? err.message : 'Something went wrong'
}

function AddDevice({
  credentials,
  onAdded,
  onClose,
}: {
  credentials: Credential[]
  onAdded: () => void
  onClose: () => void
}) {
  const [form, setForm] = useState({
    name: '',
    host: '',
    port: '',
    platform: 'cisco_ios',
    credential_id: '',
  })
  const [error, setError] = useState<string | null>(null)

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.createDevice({
        name: form.name,
        host: form.host,
        platform: form.platform,
        port: form.port ? Number(form.port) : null,
        credential_id: form.credential_id ? Number(form.credential_id) : null,
      })
      setForm({ ...form, name: '', host: '', port: '' })
      onClose()
      onAdded()
    } catch (err) {
      setError(message(err))
    }
  }

  return (
    <form className="panel inline-form" onSubmit={submit}>
      <label>
        Name
        <input
          value={form.name}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
          required
        />
      </label>
      <label>
        Host or IP
        <input
          value={form.host}
          onChange={(e) => setForm({ ...form, host: e.target.value })}
          required
        />
      </label>
      <label>
        Port
        <input
          value={form.port}
          inputMode="numeric"
          placeholder="default"
          onChange={(e) => setForm({ ...form, port: e.target.value })}
        />
      </label>
      <label>
        Platform
        <select
          value={form.platform}
          onChange={(e) => setForm({ ...form, platform: e.target.value })}
        >
          {Object.entries(PLATFORM_LABELS).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </label>
      <label>
        Credential
        <select
          value={form.credential_id}
          onChange={(e) => setForm({ ...form, credential_id: e.target.value })}
        >
          <option value="">None</option>
          {credentials.map((c) => (
            <option key={c.id} value={c.id}>
              {c.name}
            </option>
          ))}
        </select>
      </label>
      <div className="actions">
        <button type="submit">Add device</button>
        <button type="button" className="link" onClick={onClose}>
          Cancel
        </button>
      </div>
      <ErrorText error={error} />
    </form>
  )
}

function CredentialSelect({
  device,
  credentials,
  onChanged,
}: {
  device: Device
  credentials: Credential[]
  onChanged: (d: Device) => void
}) {
  return (
    <select
      aria-label={`Credential for ${device.name}`}
      value={device.credential?.id ?? ''}
      onChange={async (e) => {
        const value = e.target.value ? Number(e.target.value) : null
        onChanged(await api.updateDevice(device.id, { credential_id: value }))
      }}
    >
      <option value="">None</option>
      {credentials.map((c) => (
        <option key={c.id} value={c.id}>
          {c.name}
        </option>
      ))}
    </select>
  )
}

export default function DevicesPage() {
  const { user } = useAuth()
  const isAdmin = hasRole(user, 'admin')
  const isOperator = hasRole(user, 'operator')
  const navigate = useNavigate()
  const [picked, setPicked] = useState<Set<number>>(new Set())
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [credentials, setCredentials] = useState<Credential[]>([])
  const [q, setQ] = useState('')
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api
      .devices(q)
      .then(setDevices)
      .catch((e) => setError(message(e)))
  }, [q])

  useEffect(load, [load])
  useEffect(() => {
    if (hasRole(user, 'operator'))
      api
        .credentials()
        .then(setCredentials)
        .catch(() => {})
  }, [user])

  const replace = (d: Device) =>
    setDevices((list) => list?.map((x) => (x.id === d.id ? d : x)) ?? null)

  return (
    <section>
      <div className="heading">
        <h2>Devices</h2>
        {isAdmin && !adding && (
          <button className="secondary" onClick={() => setAdding(true)}>
            Add local device
          </button>
        )}
      </div>
      {adding && (
        <AddDevice credentials={credentials} onAdded={load} onClose={() => setAdding(false)} />
      )}
      <input
        className="search"
        type="search"
        placeholder="Search name, IP, site, role or tag"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      {isOperator && picked.size > 0 && (
        <div className="bar">
          <span>
            {picked.size} device{picked.size === 1 ? '' : 's'} selected
          </span>
          <span className="actions">
            <button className="secondary" onClick={() => setPicked(new Set())}>
              Clear
            </button>
            <button onClick={() => navigate('/changes', { state: { deviceIds: [...picked] } })}>
              New change for {picked.size === 1 ? 'this device' : 'these devices'}
            </button>
          </span>
        </div>
      )}
      <ErrorText error={error} />
      {devices && (
        <table>
          <thead>
            <tr>
              {isOperator && <th aria-label="Select" />}
              <th>Name</th>
              <th>Host</th>
              <th>Platform</th>
              <th>Role</th>
              <th>Site</th>
              <th>Rack</th>
              <th>Tags</th>
              <th>Credential</th>
            </tr>
          </thead>
          <tbody>
            {devices.map((d) => (
              <tr key={d.id} className={picked.has(d.id) ? 'selected' : ''}>
                {isOperator && (
                  <td>
                    <input
                      type="checkbox"
                      aria-label={`Select ${d.name}`}
                      checked={picked.has(d.id)}
                      disabled={!d.platform}
                      onChange={() => {
                        const next = new Set(picked)
                        if (next.has(d.id)) next.delete(d.id)
                        else next.add(d.id)
                        setPicked(next)
                      }}
                    />
                  </td>
                )}
                <td>
                  <strong>{d.name}</strong>
                  {d.source === 'local' && (
                    <>
                      {' '}
                      <Chip tone="muted">local</Chip>
                    </>
                  )}
                </td>
                <td className="mono">
                  {d.host ?? <Chip tone="warn">No IP</Chip>}
                  {d.port && <span className="muted">:{d.port}</span>}
                </td>
                <td>
                  <PlatformCell device={d} />
                </td>
                <td>{d.role}</td>
                <td>{d.site?.name}</td>
                <td>
                  <RackCell device={d} />
                </td>
                <td>
                  {d.tags.map((t) => (
                    <Chip key={t}>{t}</Chip>
                  ))}
                </td>
                <td>
                  {isAdmin ? (
                    <CredentialSelect device={d} credentials={credentials} onChanged={replace} />
                  ) : (
                    (d.credential?.name ?? <span className="muted">—</span>)
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {devices?.length === 0 && <p className="muted">No devices match.</p>}
    </section>
  )
}
