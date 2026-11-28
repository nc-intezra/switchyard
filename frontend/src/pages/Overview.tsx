import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '../api'
import type { ChangeSummary, Device, FloorPlan, Group, InventoryStatus } from '../api'
import { ago, Chip, ErrorText } from '../ui'

interface Data {
  devices: Device[]
  groups: Group[]
  changes: ChangeSummary[]
  plans: FloorPlan[]
  status: InventoryStatus
}

export default function OverviewPage() {
  const [data, setData] = useState<Data | null>(null)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    Promise.all([
      api.devices(),
      api.groups(),
      api.changes(),
      api.floorPlans(),
      api.inventoryStatus(),
    ])
      .then(([devices, groups, changes, plans, status]) =>
        setData({ devices, groups, changes, plans, status }),
      )
      .catch((e: Error) => setError(e.message))
  }, [])

  if (error) return <ErrorText error={error} />
  if (!data) return <p className="muted">Loading…</p>

  const { devices, groups, changes, plans, status } = data
  const supported = devices.filter((d) => d.platform)
  const noCredential = supported.filter((d) => !d.credential).length
  const unsupported = devices.length - supported.length
  const waiting = changes.filter((c) => c.status === 'pending_confirm')
  const failed = changes.filter((c) => ['failed', 'partially_applied'].includes(c.status)).length
  const lastSync = status.last_sync

  return (
    <section>
      <h2>Overview</h2>
      {waiting.length > 0 && (
        <div className="bar warn-bar">
          <span>
            {waiting.length} change{waiting.length === 1 ? ' is' : 's are'} waiting for confirmation
            and will revert unless confirmed:{' '}
            {waiting.map((c, i) => (
              <span key={c.id}>
                {i > 0 && ', '}
                <Link to={`/changes/${c.id}`}>{c.title}</Link>
              </span>
            ))}
          </span>
        </div>
      )}
      <div className="stats">
        <Link to="/devices" className="stat">
          <span className="label">Devices</span>
          <span className="value">{devices.length}</span>
          <span className="sub">
            {noCredential > 0 ? (
              <Chip tone="warn">{noCredential} without a credential</Chip>
            ) : (
              <span className="muted">All have credentials</span>
            )}
            {unsupported > 0 && <Chip tone="warn">{unsupported} unsupported</Chip>}
          </span>
        </Link>
        <Link to="/groups" className="stat">
          <span className="label">Groups</span>
          <span className="value">{groups.length}</span>
          <span className="sub muted">Saved device filters</span>
        </Link>
        <Link to="/changes" className="stat">
          <span className="label">Changes</span>
          <span className="value">{changes.length}</span>
          <span className="sub">
            {failed > 0 ? (
              <Chip tone="warn">{failed} failed or partly applied</Chip>
            ) : (
              <span className="muted">None failed</span>
            )}
          </span>
        </Link>
        <Link to="/map" className="stat">
          <span className="label">Floor plans</span>
          <span className="value">{plans.length}</span>
          <span className="sub muted">
            {plans.reduce((n, p) => n + p.rack_count, 0)} racks on the map
          </span>
        </Link>
        <Link to="/external-services" className="stat">
          <span className="label">NetBox</span>
          <span className="value small">
            {!status.netbox_configured
              ? 'Not set up'
              : lastSync?.outcome === 'success'
                ? 'In sync'
                : lastSync
                  ? 'Last sync failed'
                  : 'Not synced yet'}
          </span>
          <span className="sub muted">
            {lastSync ? `Last sync ${ago(lastSync.finished_at ?? lastSync.started_at)}` : ''}
          </span>
        </Link>
      </div>

      <h3>Recent changes</h3>
      {changes.length === 0 ? (
        <p className="muted">
          No changes yet. <Link to="/changes">Make one</Link> from the Changes tab, or pick devices,
          a group or a rack on the map.
        </p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Change</th>
              <th>Status</th>
              <th>Targets</th>
              <th>Last activity</th>
            </tr>
          </thead>
          <tbody>
            {changes.slice(0, 6).map((c) => (
              <tr key={c.id}>
                <td>
                  <Link to={`/changes/${c.id}`}>
                    <strong>{c.title}</strong>
                  </Link>
                </td>
                <td>{c.status.replace(/_/g, ' ')}</td>
                <td>
                  {c.group_name ? `${c.group_name} · ` : ''}
                  {c.device_count} device{c.device_count === 1 ? '' : 's'}
                </td>
                <td className="muted">
                  {c.applied_by
                    ? `applied by ${c.applied_by} ${ago(c.applied_at)}`
                    : `created by ${c.created_by} ${ago(c.created_at)}`}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}
