import { useCallback, useEffect, useState } from 'react'
import { api, ApiError } from '../api'
import type { InventoryStatus, SyncRun } from '../api'
import { useAuth } from '../auth'
import { ago, Chip, ErrorText, hasRole } from '../ui'

function duration(run: SyncRun): string {
  if (!run.finished_at) return '—'
  const ms = new Date(run.finished_at + (run.finished_at.endsWith('Z') ? '' : 'Z')).getTime() -
    new Date(run.started_at + (run.started_at.endsWith('Z') ? '' : 'Z')).getTime()
  return ms < 1000 ? `${Math.max(ms, 0)} ms` : `${(ms / 1000).toFixed(1)} s`
}

function summary(run: SyncRun): string {
  if (run.error) return run.error
  const c = run.counts ?? {}
  const n = (k: string) => (typeof c[k] === 'number' ? (c[k] as number) : 0)
  const parts = [
    `${n('sites')} sites`,
    `${n('racks')} racks`,
    `${n('devices_added') + n('devices_updated')} devices`,
  ]
  if (n('devices_added')) parts.push(`${n('devices_added')} new`)
  if (n('devices_removed')) parts.push(`${n('devices_removed')} removed`)
  if (n('devices_skipped_unnamed')) parts.push(`${n('devices_skipped_unnamed')} unnamed skipped`)
  return parts.join(' · ')
}

function NetBoxCard() {
  const { user } = useAuth()
  const [status, setStatus] = useState<InventoryStatus | null>(null)
  const [runs, setRuns] = useState<SyncRun[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const load = useCallback(() => {
    api.inventoryStatus().then(setStatus).catch((e) => setError(e.message))
    api.syncs(10).then(setRuns).catch(() => {})
  }, [])
  useEffect(load, [load])

  async function syncNow() {
    setBusy(true)
    setError(null)
    try {
      const run = await api.sync()
      if (run.outcome !== 'success') setError(run.error ?? 'Sync failed')
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Sync failed')
    } finally {
      setBusy(false)
      load()
    }
  }

  if (!status) return <ErrorText error={error} />
  const last = status.last_sync
  const unmapped = (last?.counts?.unmapped_platforms as string[] | undefined) ?? []

  return (
    <div className="panel service">
      <div className="heading">
        <div>
          <h3>
            NetBox{' '}
            {status.netbox_configured ? (
              <Chip tone={last && last.outcome !== 'success' ? 'warn' : undefined}>
                {last ? (last.outcome === 'success' ? 'connected' : 'last sync failed') : 'not synced yet'}
              </Chip>
            ) : (
              <Chip tone="muted">not configured</Chip>
            )}
          </h3>
          <p className="muted">
            Source of truth for sites, racks and devices. Device groups update on every sync.
          </p>
        </div>
        {status.netbox_configured && hasRole(user, 'operator') && (
          <button onClick={syncNow} disabled={busy}>
            {busy ? 'Syncing…' : 'Sync now'}
          </button>
        )}
      </div>

      {status.netbox_configured ? (
        <dl className="facts">
          <dt>URL</dt>
          <dd className="mono">{status.netbox_url}</dd>
          <dt>Schedule</dt>
          <dd>
            {status.sync_interval_minutes > 0
              ? `On start and every ${status.sync_interval_minutes} minutes`
              : 'Manual only'}
          </dd>
          <dt>Last sync</dt>
          <dd>
            {last ? (
              <>
                {ago(last.finished_at ?? last.started_at)} · {summary(last)}
              </>
            ) : (
              'Never'
            )}
          </dd>
          {unmapped.length > 0 && (
            <>
              <dt>Unsupported platforms</dt>
              <dd>
                {unmapped.map((p) => (
                  <Chip key={p} tone="warn">
                    {p}
                  </Chip>
                ))}
                <span className="muted">
                  {' '}
                  Map them with SWITCHYARD_NETBOX_PLATFORM_MAP if they're one of the supported
                  platforms.
                </span>
              </dd>
            </>
          )}
        </dl>
      ) : (
        <p>
          Set <code>SWITCHYARD_NETBOX_URL</code> and <code>SWITCHYARD_NETBOX_TOKEN</code> to sync
          inventory from NetBox. Until then, only local devices are available.
        </p>
      )}
      <ErrorText error={error} />

      {runs.length > 0 && (
        <>
          <h4>Recent syncs</h4>
          <table>
            <thead>
              <tr>
                <th>When</th>
                <th>Started by</th>
                <th>Outcome</th>
                <th>Took</th>
                <th>Result</th>
              </tr>
            </thead>
            <tbody>
              {runs.map((r) => (
                <tr key={r.id}>
                  <td>{ago(r.started_at)}</td>
                  <td>{r.trigger === 'schedule' ? 'Schedule' : r.actor}</td>
                  <td className={r.outcome === 'failure' ? 'error' : ''}>{r.outcome}</td>
                  <td>{duration(r)}</td>
                  <td className={r.error ? 'error' : ''}>{summary(r)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </div>
  )
}

export default function ExternalServicesPage() {
  return (
    <section>
      <h2>External services</h2>
      <p className="muted">Systems Switchyard reads from or reports to.</p>
      <NetBoxCard />
    </section>
  )
}
