import { useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate, useParams } from 'react-router-dom'
import { api, ApiError, PLATFORM_LABELS } from '../api'
import type {
  Change,
  ChangeStatus,
  ChangeSummary,
  ChangeTarget,
  Device,
  Group,
  PlatformInfo,
  TargetStatus,
} from '../api'
import { useAuth } from '../auth'
import { ago, Chip, ErrorText, hasRole } from '../ui'

const BUSY: ChangeStatus[] = ['dry_running', 'applying', 'rolling_back']

const CHANGE_LABELS: Record<ChangeStatus, string> = {
  draft: 'Draft',
  dry_running: 'Dry-run running',
  ready: 'Dry-run done',
  applying: 'Applying',
  pending_confirm: 'Waiting for confirm',
  applied: 'Applied',
  partially_applied: 'Partly applied',
  failed: 'Failed',
  rolling_back: 'Rolling back',
  rolled_back: 'Rolled back',
}

const TARGET_LABELS: Record<TargetStatus, string> = {
  pending: 'Not run',
  diffing: 'Dry-run running',
  no_changes: 'No changes',
  changes: 'Will change',
  diff_failed: 'Dry-run failed',
  applying: 'Applying',
  applied: 'Applied',
  pending_confirm: 'Waiting for confirm',
  drifted: 'Changed since dry-run',
  apply_failed: 'Apply failed',
  skipped: 'Skipped',
  rolling_back: 'Rolling back',
  rolled_back: 'Rolled back',
  rollback_failed: 'Rollback failed',
}

const BAD = new Set<string>([
  'failed',
  'diff_failed',
  'apply_failed',
  'drifted',
  'rollback_failed',
  'partially_applied',
])
const GOOD = new Set<string>(['applied', 'no_changes'])

function StatusChip({ status, label }: { status: string; label: string }) {
  const tone = BAD.has(status)
    ? 'bad'
    : GOOD.has(status)
      ? 'good'
      : status === 'skipped'
        ? 'muted'
        : ''
  return <span className={`chip ${tone}`}>{label}</span>
}

export function Diff({ text }: { text: string | null }) {
  if (!text) return <p className="muted">No differences.</p>
  return (
    <pre className="diff">
      {text.split('\n').map((line, i) => {
        const cls =
          line.startsWith('+++') || line.startsWith('---')
            ? 'meta'
            : line.startsWith('+')
              ? 'add'
              : line.startsWith('-')
                ? 'del'
                : line.startsWith('@@')
                  ? 'meta'
                  : ''
        return (
          <span key={i} className={`line ${cls}`}>
            {line || ' '}
          </span>
        )
      })}
    </pre>
  )
}

// --- list ----------------------------------------------------------------------

export function ChangesPage() {
  const { user } = useAuth()
  const [changes, setChanges] = useState<ChangeSummary[] | null>(null)
  const [error, setError] = useState<string | null>(null)
  const preset = (useLocation().state ?? null) as Preset | null
  const [creating, setCreating] = useState(!!preset && hasRole(user, 'operator'))

  useEffect(() => {
    api
      .changes()
      .then(setChanges)
      .catch((e: Error) => setError(e.message))
  }, [])

  return (
    <section>
      <div className="heading">
        <h2>Changes</h2>
        {hasRole(user, 'operator') && !creating && (
          <button onClick={() => setCreating(true)}>New change</button>
        )}
      </div>
      {creating && <NewChange preset={preset} onCancel={() => setCreating(false)} />}
      <ErrorText error={error} />
      {changes && changes.length === 0 && !creating && (
        <p className="muted">
          No changes yet. A change holds a config snippet and the devices or group it goes to. Run a
          dry-run to see what each device would change, then apply it.
        </p>
      )}
      {changes && changes.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Title</th>
              <th>Status</th>
              <th>Targets</th>
              <th>Mode</th>
              <th>Created</th>
              <th>Applied</th>
            </tr>
          </thead>
          <tbody>
            {changes.map((c) => (
              <tr key={c.id}>
                <td className="muted">{c.id}</td>
                <td>
                  <Link to={`/changes/${c.id}`}>
                    <strong>{c.title}</strong>
                  </Link>
                </td>
                <td>
                  <StatusChip status={c.status} label={CHANGE_LABELS[c.status]} />
                </td>
                <td>
                  {c.group_name ? `Group ${c.group_name} · ` : ''}
                  {c.device_count} device{c.device_count === 1 ? '' : 's'}
                </td>
                <td>{c.mode}</td>
                <td>
                  {c.created_by} <span className="muted">· {ago(c.created_at)}</span>
                </td>
                <td>
                  {c.applied_by ? (
                    <>
                      {c.applied_by} <span className="muted">· {ago(c.applied_at)}</span>
                    </>
                  ) : (
                    <span className="muted">—</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  )
}

interface Preset {
  deviceIds?: number[]
  groupId?: number
  title?: string
}

function NewChange({ preset, onCancel }: { preset: Preset | null; onCancel: () => void }) {
  const navigate = useNavigate()
  const [devices, setDevices] = useState<Device[]>([])
  const [groups, setGroups] = useState<Group[]>([])
  const [platforms, setPlatforms] = useState<PlatformInfo[]>([])
  const [title, setTitle] = useState(preset?.title ?? '')
  const [description, setDescription] = useState('')
  const [targetKind, setTargetKind] = useState<'group' | 'devices'>(
    preset?.groupId ? 'group' : 'devices',
  )
  const [groupId, setGroupId] = useState<number | null>(preset?.groupId ?? null)
  const [picked, setPicked] = useState<Set<number>>(new Set(preset?.deviceIds ?? []))
  const [filter, setFilter] = useState('')
  const [mode, setMode] = useState<'merge' | 'replace'>('merge')
  const [candidate, setCandidate] = useState('')
  const [stopOnFailure, setStopOnFailure] = useState(true)
  const [confirmMinutes, setConfirmMinutes] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    Promise.all([api.devices(), api.groups(), api.platforms()])
      .then(([d, g, p]) => {
        setDevices(d)
        setGroups(g)
        setPlatforms(p)
        if (g.length) setGroupId((current) => current ?? g[0].id)
      })
      .catch((e: Error) => setError(e.message))
  }, [])

  const shown = useMemo(() => {
    const q = filter.toLowerCase()
    const first = new Set(preset?.deviceIds ?? [])
    // Devices passed in (from the map, a group or the device list) come first.
    const sorted = [...devices].sort((a, b) => Number(first.has(b.id)) - Number(first.has(a.id)))
    return sorted.filter(
      (d) =>
        !q ||
        d.name.toLowerCase().includes(q) ||
        (d.role ?? '').toLowerCase().includes(q) ||
        (d.site?.name ?? '').toLowerCase().includes(q),
    )
  }, [devices, filter, preset])

  const pickedPlatforms = new Set(
    devices.filter((d) => picked.has(d.id) && d.platform).map((d) => d.platform!),
  )
  const hints = platforms.filter((p) => pickedPlatforms.has(p.platform) && p.candidate_format)

  function toggle(id: number) {
    const next = new Set(picked)
    if (next.has(id)) next.delete(id)
    else next.add(id)
    setPicked(next)
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      const change = await api.createChange({
        title,
        description: description || undefined,
        mode,
        candidate,
        device_ids: targetKind === 'devices' ? [...picked] : [],
        group_id: targetKind === 'group' ? groupId : null,
        stop_on_failure: stopOnFailure,
        confirm_timeout: confirmMinutes ? Number(confirmMinutes) * 60 : null,
      })
      navigate(`/changes/${change.id}`)
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err))
      setBusy(false)
    }
  }

  return (
    <form className="panel" onSubmit={submit}>
      <h3>New change</h3>
      <div className="grid">
        <label>
          Title
          <input value={title} onChange={(e) => setTitle(e.target.value)} required />
        </label>
        <label>
          Description
          <input
            placeholder="Optional"
            value={description}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
      </div>
      <div className="actions">
        <strong>Send to</strong>
        <label className="radio">
          <input
            type="radio"
            checked={targetKind === 'devices'}
            onChange={() => setTargetKind('devices')}
          />
          Devices
        </label>
        <label className="radio">
          <input
            type="radio"
            checked={targetKind === 'group'}
            onChange={() => setTargetKind('group')}
            disabled={!groups.length}
          />
          A group
        </label>
        {targetKind === 'group' && (
          <select value={groupId ?? ''} onChange={(e) => setGroupId(Number(e.target.value))}>
            {groups.map((g) => (
              <option key={g.id} value={g.id}>
                {g.name}
              </option>
            ))}
          </select>
        )}
        {targetKind === 'devices' && <span className="muted">{picked.size} selected</span>}
      </div>
      {targetKind === 'devices' && (
        <div className="picker">
          <input
            placeholder="Filter by name, role or site"
            value={filter}
            onChange={(e) => setFilter(e.target.value)}
          />
          <div className="picker-list">
            {shown.map((d) => (
              <label key={d.id} className="radio">
                <input
                  type="checkbox"
                  checked={picked.has(d.id)}
                  onChange={() => toggle(d.id)}
                  disabled={!d.platform}
                />
                <strong>{d.name}</strong>
                <span className="muted">
                  {d.platform ? PLATFORM_LABELS[d.platform] : 'unsupported'}
                  {d.role ? ` · ${d.role}` : ''}
                  {d.site ? ` · ${d.site.name}` : ''}
                </span>
                {!d.credential && <Chip tone="warn">No credential</Chip>}
              </label>
            ))}
          </div>
        </div>
      )}
      <label>
        Candidate config
        <textarea
          className="mono"
          rows={8}
          value={candidate}
          onChange={(e) => setCandidate(e.target.value)}
          placeholder={'ntp server 10.0.0.1\nntp server 10.0.0.2'}
          required
        />
      </label>
      {hints.length > 0 && (
        <p className="muted hint">
          {hints.map((p) => `${PLATFORM_LABELS[p.platform]}: ${p.candidate_format}`).join(' · ')}
        </p>
      )}
      <div className="grid">
        <label>
          Mode
          <select value={mode} onChange={(e) => setMode(e.target.value as 'merge' | 'replace')}>
            <option value="merge">Merge into the running config</option>
            <option value="replace">Replace the whole config</option>
          </select>
        </label>
        <label>
          Commit-confirm minutes
          <input
            type="number"
            min={1}
            max={60}
            value={confirmMinutes}
            onChange={(e) => setConfirmMinutes(e.target.value)}
            placeholder="Off (IOS and Junos only)"
          />
        </label>
        <label className="radio check">
          <input
            type="checkbox"
            checked={stopOnFailure}
            onChange={(e) => setStopOnFailure(e.target.checked)}
          />
          Stop at the first device that fails
        </label>
      </div>
      <ErrorText error={error} />
      <div className="actions">
        <button type="submit" disabled={busy}>
          {busy ? 'Saving…' : 'Save change'}
        </button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
        <span className="muted">Saving changes nothing on the devices.</span>
      </div>
    </form>
  )
}

// --- detail --------------------------------------------------------------------

function useCountdown(deadline: string | null): string | null {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!deadline) return
    const t = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(t)
  }, [deadline])
  if (!deadline) return null
  const end = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(deadline) ? deadline : deadline + 'Z').getTime()
  const s = Math.max(0, Math.round((end - now) / 1000))
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`
}

export function ChangeDetailPage() {
  const { id } = useParams()
  const { user } = useAuth()
  const [change, setChange] = useState<Change | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [arming, setArming] = useState<'apply' | 'rollback' | null>(null)
  const [busy, setBusy] = useState(false)
  const [open, setOpen] = useState<Set<number>>(new Set())
  const [canRollBack, setCanRollBack] = useState<Set<string>>(new Set())
  useEffect(() => {
    api
      .platforms()
      .then((ps) => setCanRollBack(new Set(ps.filter((p) => p.rollback).map((p) => p.platform))))
      .catch(() => {})
  }, [])
  const countdown = useCountdown(
    change?.status === 'pending_confirm' ? change.confirm_deadline : null,
  )

  useEffect(() => {
    let stop = false
    let timer: ReturnType<typeof setTimeout>
    async function load() {
      try {
        const c = await api.change(Number(id))
        if (stop) return
        setChange(c)
        if (BUSY.includes(c.status) || c.status === 'pending_confirm')
          timer = setTimeout(load, BUSY.includes(c.status) ? 1500 : 5000)
      } catch (e) {
        if (!stop) setError((e as Error).message)
      }
    }
    load()
    return () => {
      stop = true
      clearTimeout(timer)
    }
  }, [id, busy])

  useEffect(() => {
    // Open every device with something to read after a dry-run.
    if (change && change.status === 'ready')
      setOpen(
        new Set(change.targets.filter((t) => t.status === 'changes' || t.error).map((t) => t.id)),
      )
  }, [change?.status, change?.dry_run_at]) // eslint-disable-line react-hooks/exhaustive-deps

  if (error && !change) return <ErrorText error={error} />
  if (!change) return <p className="muted">Loading…</p>

  const operator = hasRole(user, 'operator')
  const toApply = change.targets.filter((t) => t.status === 'changes').length
  const applied = change.targets.filter((t) => ['applied', 'pending_confirm'].includes(t.status))
  const rollbackable = applied.filter((t) => t.platform && canRollBack.has(t.platform)).length
  const manualOnly = applied.length - rollbackable

  async function run(action: 'dry-run' | 'apply' | 'confirm' | 'rollback') {
    setBusy(true)
    setError(null)
    setArming(null)
    try {
      setChange(await api.changeAction(change!.id, action))
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e))
    } finally {
      setBusy(false)
    }
  }

  function toggle(t: ChangeTarget) {
    const next = new Set(open)
    if (next.has(t.id)) next.delete(t.id)
    else next.add(t.id)
    setOpen(next)
  }

  return (
    <section>
      <p className="muted crumbs">
        <Link to="/changes">Changes</Link> / #{change.id}
      </p>
      <div className="heading">
        <h2>
          {change.title} <StatusChip status={change.status} label={CHANGE_LABELS[change.status]} />
        </h2>
      </div>
      {change.description && <p>{change.description}</p>}

      <div className="bar">
        <dl className="facts row">
          <dt>Targets</dt>
          <dd>
            {change.group_name ? `Group ${change.group_name}, ` : ''}
            {change.targets.length} device
            {change.targets.length === 1 ? '' : 's'}
          </dd>
          <dt>Mode</dt>
          <dd>{change.mode === 'merge' ? 'Merge' : 'Replace whole config'}</dd>
          <dt>Created</dt>
          <dd>
            {change.created_by}, {ago(change.created_at)}
          </dd>
          <dt>Dry-run</dt>
          <dd>{ago(change.dry_run_at)}</dd>
          {change.applied_by && (
            <>
              <dt>Applied</dt>
              <dd>
                {change.applied_by}, {ago(change.applied_at)}
              </dd>
            </>
          )}
          {change.rolled_back_by && (
            <>
              <dt>Rolled back</dt>
              <dd>
                {change.rolled_back_by}, {ago(change.rolled_back_at)}
              </dd>
            </>
          )}
          <dt>On failure</dt>
          <dd>{change.stop_on_failure ? 'Stop' : 'Carry on with the other devices'}</dd>
          {change.confirm_timeout && (
            <>
              <dt>Commit-confirm</dt>
              <dd>{change.confirm_timeout / 60} min</dd>
            </>
          )}
        </dl>
      </div>

      {operator && (
        <div className="actions action-bar">
          {['draft', 'ready'].includes(change.status) && (
            <button
              className={change.status === 'ready' ? 'secondary' : ''}
              disabled={busy}
              onClick={() => run('dry-run')}
            >
              {change.status === 'ready' ? 'Run the dry-run again' : 'Run dry-run'}
            </button>
          )}
          {change.status === 'ready' && toApply > 0 && arming !== 'apply' && (
            <button disabled={busy} onClick={() => setArming('apply')}>
              Apply to {toApply} device{toApply === 1 ? '' : 's'}
            </button>
          )}
          {arming === 'apply' && (
            <span className="confirm-box">
              Apply the diffs below to {toApply} device
              {toApply === 1 ? '' : 's'} now?
              <button disabled={busy} onClick={() => run('apply')}>
                Apply now
              </button>
              <button className="secondary" onClick={() => setArming(null)}>
                Cancel
              </button>
            </span>
          )}
          {change.status === 'pending_confirm' && (
            <span className="confirm-box warn">
              Devices revert in {countdown} unless you confirm.
              <button disabled={busy} onClick={() => run('confirm')}>
                Keep the change
              </button>
            </span>
          )}
          {rollbackable > 0 && !BUSY.includes(change.status) && arming !== 'rollback' && (
            <button
              className="secondary danger"
              disabled={busy}
              onClick={() => setArming('rollback')}
            >
              Roll back
            </button>
          )}
          {arming === 'rollback' && (
            <span className="confirm-box">
              Restore the pre-change config on {rollbackable} device
              {rollbackable === 1 ? '' : 's'}?
              <button className="danger" disabled={busy} onClick={() => run('rollback')}>
                Roll back now
              </button>
              <button className="secondary" onClick={() => setArming(null)}>
                Cancel
              </button>
            </span>
          )}
          {manualOnly > 0 && !BUSY.includes(change.status) && (
            <span className="muted">
              {manualOnly} device{manualOnly === 1 ? " can't" : "s can't"} roll back automatically
              (EXOS); undo with a new change.
            </span>
          )}
          {BUSY.includes(change.status) && (
            <span className="muted">{CHANGE_LABELS[change.status]}…</span>
          )}
          {change.status === 'ready' && toApply === 0 && (
            <span className="muted">Nothing to apply: no device would change.</span>
          )}
        </div>
      )}
      <ErrorText error={error} />

      <h3>Devices</h3>
      <table>
        <thead>
          <tr>
            <th></th>
            <th>Device</th>
            <th>Platform</th>
            <th>Status</th>
            <th>Diff from</th>
            <th>Detail</th>
          </tr>
        </thead>
        <tbody>
          {change.targets.map((t) => (
            <TargetRows key={t.id} t={t} open={open.has(t.id)} onToggle={() => toggle(t)} />
          ))}
        </tbody>
      </table>

      <h3>Candidate config</h3>
      <pre className="diff">{change.candidate}</pre>
    </section>
  )
}

function TargetRows({
  t,
  open,
  onToggle,
}: {
  t: ChangeTarget
  open: boolean
  onToggle: () => void
}) {
  const hasDetail = t.dry_run_diff || t.applied_diff || t.rollback_diff || t.error || t.output
  return (
    <>
      <tr>
        <td>
          {hasDetail && (
            <button className="link" onClick={onToggle} aria-label="Show detail">
              {open ? '▾' : '▸'}
            </button>
          )}
        </td>
        <td>
          <strong>{t.device_name}</strong> <span className="muted mono">{t.host}</span>
        </td>
        <td>{t.platform ? PLATFORM_LABELS[t.platform] : '—'}</td>
        <td>
          <StatusChip status={t.status} label={TARGET_LABELS[t.status]} />
        </td>
        <td>
          {t.diff_source === 'device' && <Chip>Device</Chip>}
          {t.diff_source === 'text' && <Chip tone="warn">Text comparison</Chip>}
        </td>
        <td className="error">{t.error}</td>
      </tr>
      {open && (
        <tr className="detail">
          <td></td>
          <td colSpan={5}>
            {t.warnings.map((w) => (
              <p key={w} className="hint warn-text">
                {w}
              </p>
            ))}
            {t.rollback_diff !== null && (
              <>
                <h4>Rolled back</h4>
                <Diff text={t.rollback_diff} />
              </>
            )}
            {t.applied_diff !== null ? (
              <>
                <h4>Applied</h4>
                <Diff text={t.applied_diff} />
              </>
            ) : (
              t.dry_run_diff !== null && (
                <>
                  <h4>Dry-run</h4>
                  <Diff text={t.dry_run_diff} />
                </>
              )
            )}
            {t.output && (
              <>
                <h4>Device output</h4>
                <pre className="diff">{t.output}</pre>
              </>
            )}
          </td>
        </tr>
      )}
    </>
  )
}
