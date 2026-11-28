import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import type { FormEvent } from 'react'
import { api, ApiError } from '../api'
import type { Device, FilterField, Filters, Group } from '../api'
import { useAuth } from '../auth'
import { Chip, ErrorText, hasRole, PlatformCell, RackCell } from '../ui'

const FIELDS: { key: FilterField; label: string; hint: string }[] = [
  { key: 'site', label: 'Site', hint: 'den-dc1' },
  { key: 'location', label: 'Location', hint: 'Hall A' },
  { key: 'role', label: 'Role', hint: 'core-switch' },
  { key: 'tag', label: 'Tag', hint: 'enclave-red' },
  { key: 'tenant', label: 'Tenant', hint: 'ops' },
  { key: 'platform', label: 'Platform', hint: 'cisco_nxos' },
]

function parse(text: Record<string, string>): Filters {
  const out: Filters = {}
  for (const [k, v] of Object.entries(text)) {
    const values = v
      .split(',')
      .map((x) => x.trim())
      .filter(Boolean)
    if (values.length) out[k as FilterField] = values
  }
  return out
}

function FilterChips({ filters }: { filters: Filters }) {
  const entries = Object.entries(filters).filter(([, v]) => v && v.length)
  if (!entries.length) return <span className="muted">Hand-picked devices only</span>
  return (
    <>
      {entries.map(([k, v]) => (
        <Chip key={k}>
          {k}: {v!.join(' or ')}
        </Chip>
      ))}
    </>
  )
}

function DeviceTable({ devices }: { devices: Device[] }) {
  return (
    <table>
      <thead>
        <tr>
          <th>Name</th>
          <th>Host</th>
          <th>Platform</th>
          <th>Role</th>
          <th>Site</th>
          <th>Rack</th>
        </tr>
      </thead>
      <tbody>
        {devices.map((d) => (
          <tr key={d.id}>
            <td>
              <strong>{d.name}</strong>
            </td>
            <td className="mono">{d.host}</td>
            <td>
              <PlatformCell device={d} />
            </td>
            <td>{d.role}</td>
            <td>{d.site?.name}</td>
            <td>
              <RackCell device={d} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  )
}

function NewGroup({ onCreated }: { onCreated: () => void }) {
  const [name, setName] = useState('')
  const [description, setDescription] = useState('')
  const [text, setText] = useState<Record<string, string>>({})
  const [preview, setPreview] = useState<Device[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const filters = parse(text)
  const key = JSON.stringify(filters)

  useEffect(() => {
    const handle = setTimeout(() => {
      api
        .previewGroup(JSON.parse(key))
        .then(setPreview)
        .catch(() => setPreview(null))
    }, 250)
    return () => clearTimeout(handle)
  }, [key])

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.createGroup({ name, description: description || undefined, filters })
      setName('')
      setDescription('')
      setText({})
      onCreated()
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Could not save the group')
    }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h3>New group</h3>
      <p className="muted">
        Groups are saved filters over NetBox data, so they update on every sync. A device must match
        every field you fill in. Separate several values with commas.
      </p>
      <div className="grid">
        <label>
          Name
          <input value={name} onChange={(e) => setName(e.target.value)} required />
        </label>
        <label>
          Description
          <input value={description} onChange={(e) => setDescription(e.target.value)} />
        </label>
        {FIELDS.map((f) => (
          <label key={f.key}>
            {f.label}
            <input
              placeholder={f.hint}
              value={text[f.key] ?? ''}
              onChange={(e) => setText({ ...text, [f.key]: e.target.value })}
            />
          </label>
        ))}
      </div>
      <div className="actions">
        <button type="submit">Save group</button>
        {preview && (
          <span className="muted">
            Matches <strong>{preview.length}</strong> device{preview.length === 1 ? '' : 's'}
          </span>
        )}
      </div>
      <ErrorText error={error} />
      {preview && preview.length > 0 && <DeviceTable devices={preview} />}
    </form>
  )
}

export default function GroupsPage() {
  const { user } = useAuth()
  const [groups, setGroups] = useState<Group[] | null>(null)
  const [open, setOpen] = useState<number | null>(null)
  const [members, setMembers] = useState<Device[] | null>(null)

  const load = () => {
    api.groups().then(setGroups)
  }
  useEffect(load, [])
  useEffect(() => {
    setMembers(null)
    if (open !== null) api.groupDevices(open).then(setMembers)
  }, [open])

  return (
    <section>
      <h2>Groups</h2>
      {groups && groups.length === 0 && <p className="muted">No groups yet.</p>}
      {groups && groups.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>Group</th>
              <th>Matches</th>
              <th>Devices</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {groups.map((g) => (
              <tr key={g.id} className={open === g.id ? 'selected' : ''}>
                <td>
                  <strong>{g.name}</strong>
                  {g.description && <div className="muted">{g.description}</div>}
                </td>
                <td>
                  <FilterChips filters={g.filters} />
                </td>
                <td>{g.device_count}</td>
                <td>
                  <span className="actions">
                    <button className="link" onClick={() => setOpen(open === g.id ? null : g.id)}>
                      {open === g.id ? 'Hide' : 'Show devices'}
                    </button>
                    {hasRole(user, 'operator') && g.device_count > 0 && (
                      <Link to="/changes" state={{ groupId: g.id }}>
                        New change
                      </Link>
                    )}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {members && (
        <div className="panel">
          <h3>{groups?.find((g) => g.id === open)?.name}</h3>
          <DeviceTable devices={members} />
        </div>
      )}
      {hasRole(user, 'operator') && <NewGroup onCreated={load} />}
    </section>
  )
}
