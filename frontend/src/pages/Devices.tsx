import { useCallback, useEffect, useState } from 'react'
import type { FormEvent } from 'react'
import { api, ApiError, PLATFORM_LABELS } from '../api'
import type { Credential, Device, InventoryStatus } from '../api'
import { useAuth } from '../auth'
import { ago, Chip, ErrorText, hasRole, PlatformCell, RackCell } from '../ui'

function message(err: unknown): string {
  return err instanceof ApiError ? err.message : 'Something went wrong'
}

function SyncBar({ status, onSynced }: { status: InventoryStatus | null; onSynced: () => void }) {
  const { user } = useAuth()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)
  if (!status) return null
  const last = status.last_sync

  async function syncNow() {
    setBusy(true)
    setError(null)
    try {
      const run = await api.sync()
      if (run.outcome !== 'success') setError(run.error ?? 'Sync failed')
      onSynced()
    } catch (err) {
      setError(message(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="bar">
      {status.netbox_configured ? (
        <span>
          NetBox <span className="muted">{status.netbox_url}</span> · last sync{' '}
          <strong>{ago(last?.finished_at ?? last?.started_at ?? null)}</strong>
          {last && (
            <>
              {' '}
              <Chip tone={last.outcome === 'success' ? undefined : 'warn'}>{last.outcome}</Chip>
            </>
          )}
          {status.sync_interval_minutes > 0 && (
            <span className="muted"> · every {status.sync_interval_minutes} min</span>
          )}
        </span>
      ) : (
        <span className="muted">NetBox is not configured. Only local devices are shown.</span>
      )}
      {status.netbox_configured && hasRole(user, 'operator') && (
        <button onClick={syncNow} disabled={busy}>
          {busy ? 'Syncing…' : 'Sync now'}
        </button>
      )}
      <ErrorText error={error} />
    </div>
  )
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
  const [form, setForm] = useState({ name: '', host: '', port: '', platform: 'cisco_ios', credential_id: '' })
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
        <input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
      </label>
      <label>
        Host or IP
        <input value={form.host} onChange={(e) => setForm({ ...form, host: e.target.value })} required />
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
        <select value={form.platform} onChange={(e) => setForm({ ...form, platform: e.target.value })}>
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
  const [devices, setDevices] = useState<Device[] | null>(null)
  const [status, setStatus] = useState<InventoryStatus | null>(null)
  const [credentials, setCredentials] = useState<Credential[]>([])
  const [q, setQ] = useState('')
  const [adding, setAdding] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.devices(q).then(setDevices).catch((e) => setError(message(e)))
    api.inventoryStatus().then(setStatus).catch(() => {})
  }, [q])

  useEffect(load, [load])
  useEffect(() => {
    if (hasRole(user, 'operator')) api.credentials().then(setCredentials).catch(() => {})
  }, [user])

  const replace = (d: Device) => setDevices((list) => list?.map((x) => (x.id === d.id ? d : x)) ?? null)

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
      <SyncBar status={status} onSynced={load} />
      <input
        className="search"
        type="search"
        placeholder="Search name, IP, site, role or tag"
        value={q}
        onChange={(e) => setQ(e.target.value)}
      />
      <ErrorText error={error} />
      {devices && (
        <table>
          <thead>
            <tr>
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
              <tr key={d.id}>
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

