import { useCallback, useEffect, useMemo, useState } from 'react'
import type { FormEvent } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api, ApiError, PLATFORM_LABELS } from '../api'
import type { FeatureKind, FloorPlan, FloorPlanMap, MapRack, Site } from '../api'
import { useAuth } from '../auth'
import { Chip, ErrorText, hasRole } from '../ui'

const FEATURES: { kind: FeatureKind; label: string; short: string }[] = [
  { kind: 'cold_aisle', label: 'Cold aisle', short: 'CA' },
  { kind: 'hot_aisle', label: 'Hot aisle', short: 'HA' },
  { kind: 'cooling', label: 'Cooling unit', short: 'AC' },
  { kind: 'power', label: 'Power', short: 'PDU' },
  { kind: 'structure', label: 'Wall or column', short: '' },
  { kind: 'door', label: 'Door', short: 'Door' },
  { kind: 'reserved', label: 'Reserved', short: 'Res' },
]
const FEATURE = Object.fromEntries(FEATURES.map((f) => [f.kind, f])) as Record<
  FeatureKind,
  (typeof FEATURES)[number]
>

function message(err: unknown): string {
  return err instanceof ApiError ? err.message : String(err)
}

function planLabel(p: FloorPlan) {
  return `${p.site_name} · ${p.name} (${p.floor_space})`
}

export default function MapPage() {
  const { user } = useAuth()
  const isAdmin = hasRole(user, 'admin')
  const [params, setParams] = useSearchParams()
  const [plans, setPlans] = useState<FloorPlan[] | null>(null)
  const [map, setMap] = useState<FloorPlanMap | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [editing, setEditing] = useState<'new' | 'edit' | null>(null)

  const planId = Number(params.get('plan')) || null
  const rackId = Number(params.get('rack')) || null

  const loadPlans = useCallback(() => {
    api
      .floorPlans()
      .then(setPlans)
      .catch((e) => setError(message(e)))
  }, [])
  useEffect(loadPlans, [loadPlans])

  // A link to a rack (?rack=ID) opens the plan it's on.
  useEffect(() => {
    if (!rackId || planId) return
    api
      .rackPlacement(rackId)
      .then((r) => {
        if (r.floor_plan_id) setParams({ plan: String(r.floor_plan_id), rack: String(rackId) })
        else setError(`Rack ${r.name} isn't on a floor plan: ${r.problem}`)
      })
      .catch((e) => setError(message(e)))
  }, [rackId, planId, setParams])

  // Default to the first plan.
  useEffect(() => {
    if (!planId && !rackId && plans && plans.length)
      setParams({ plan: String(plans[0].id) }, { replace: true })
  }, [plans, planId, rackId, setParams])

  const loadMap = useCallback(() => {
    if (!planId) return setMap(null)
    api
      .floorPlanMap(planId)
      .then(setMap)
      .catch((e) => setError(message(e)))
  }, [planId])
  useEffect(loadMap, [loadMap])

  function select(rack: MapRack | null) {
    const next: Record<string, string> = {}
    if (planId) next.plan = String(planId)
    if (rack) next.rack = String(rack.id)
    setParams(next, { replace: true })
  }

  const selected =
    map?.racks.find((r) => r.id === rackId) ?? map?.unplaced.find((r) => r.id === rackId) ?? null

  return (
    <section>
      <div className="heading">
        <h2>Datacenter map</h2>
        <div className="actions">
          {plans && plans.length > 0 && (
            <select
              aria-label="Floor plan"
              value={planId ?? ''}
              onChange={(e) => {
                setEditing(null)
                setParams({ plan: e.target.value })
              }}
            >
              {plans.map((p) => (
                <option key={p.id} value={p.id}>
                  {planLabel(p)}
                </option>
              ))}
            </select>
          )}
          {isAdmin && map && editing === null && (
            <button className="secondary" onClick={() => setEditing('edit')}>
              Edit plan
            </button>
          )}
          {isAdmin && editing === null && (
            <button onClick={() => setEditing('new')}>New floor plan</button>
          )}
        </div>
      </div>
      <ErrorText error={error} />

      {editing === 'new' && (
        <PlanForm
          onCancel={() => setEditing(null)}
          onSaved={(p) => {
            setEditing(null)
            loadPlans()
            setParams({ plan: String(p.id) })
          }}
        />
      )}

      {plans && plans.length === 0 && editing !== 'new' && (
        <p className="muted">
          No floor plans yet. A floor plan is one room laid out as a TIA-606-C grid. Racks whose
          NetBox facility ID is a grid position such as <code>1A.AJ05</code> appear on it.
          {isAdmin ? ' Add one with New floor plan.' : ' An admin can add one.'}
        </p>
      )}

      {map && editing === 'edit' && (
        <PlanForm
          plan={map.plan}
          onCancel={() => setEditing(null)}
          onDeleted={() => {
            setEditing(null)
            setParams({})
            loadPlans()
          }}
          onSaved={() => {
            setEditing(null)
            loadPlans()
            loadMap()
          }}
        />
      )}

      {map && editing !== 'edit' && (
        <div className="map-layout">
          <div>
            <Grid map={map} selectedId={rackId} onSelect={select} features={map.plan.features} />
            <Legend />
          </div>
          <RackPanel
            rack={selected}
            floorSpace={map.plan.floor_space}
            isAdmin={isAdmin}
            onMoved={() => {
              loadMap()
              loadPlans()
            }}
          />
        </div>
      )}

      {map && map.unplaced.length > 0 && editing !== 'edit' && (
        <>
          <h3>Racks at {map.plan.site_name} not on a map</h3>
          <table>
            <thead>
              <tr>
                <th>Rack</th>
                <th>Location</th>
                <th>Facility ID</th>
                <th>Devices</th>
                <th>Why</th>
              </tr>
            </thead>
            <tbody>
              {map.unplaced.map((r) => (
                <tr key={r.id} className={r.id === rackId ? 'selected' : ''}>
                  <td>
                    <button className="link" onClick={() => select(r)}>
                      <strong>{r.name}</strong>
                    </button>
                  </td>
                  <td>{r.location ?? <span className="muted">—</span>}</td>
                  <td className="mono">
                    {r.grid_position ?? r.facility_id ?? <span className="muted">—</span>}
                  </td>
                  <td>{r.devices.length}</td>
                  <td className="warn-text">{r.problem}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  )
}

function Grid({
  map,
  selectedId,
  onSelect,
  paint,
  features,
}: {
  map: FloorPlanMap | { columns: string[]; rows: string[]; racks: MapRack[] }
  selectedId?: number | null
  onSelect?: (rack: MapRack | null) => void
  paint?: (cell: string) => void
  features: Record<string, FeatureKind>
}) {
  const byCell = useMemo(() => {
    const out: Record<string, MapRack> = {}
    for (const r of map.racks) if (r.cell) out[r.cell] = r
    return out
  }, [map.racks])

  return (
    <div className="grid-scroll">
      <table className="floor" style={{ ['--cols' as string]: map.columns.length }}>
        <thead>
          <tr>
            <th />
            {map.columns.map((c) => (
              <th key={c} scope="col">
                {c}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {map.rows.map((row) => (
            <tr key={row}>
              <th scope="row">{row}</th>
              {map.columns.map((col) => {
                const cell = `${col}${row}`
                const rack = byCell[cell]
                const feature = features[cell]
                if (rack && !paint)
                  return (
                    <td key={cell}>
                      <button
                        className={`rack ${rack.id === selectedId ? 'selected' : ''}`}
                        title={`${rack.name} · ${rack.label} · ${rack.devices.length} devices`}
                        onClick={() => onSelect?.(rack.id === selectedId ? null : rack)}
                      >
                        <span className="rack-name">{rack.name}</span>
                        <span className="rack-count">{rack.devices.length}</span>
                      </button>
                    </td>
                  )
                return (
                  <td
                    key={cell}
                    className={feature ? `feature ${feature}` : rack ? 'has-rack' : ''}
                    title={feature ? `${cell} · ${FEATURE[feature].label}` : cell}
                    onClick={paint ? () => paint(cell) : undefined}
                  >
                    {feature ? FEATURE[feature].short : rack ? rack.name : ''}
                  </td>
                )
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function Legend() {
  return (
    <div className="legend">
      <span>
        <i className="swatch rack-swatch" /> Rack (devices)
      </span>
      {FEATURES.map((f) => (
        <span key={f.kind}>
          <i className={`swatch feature ${f.kind}`} /> {f.label}
        </span>
      ))}
    </div>
  )
}

function RackPanel({
  rack,
  floorSpace,
  isAdmin,
  onMoved,
}: {
  rack: MapRack | null
  floorSpace: string
  isAdmin: boolean
  onMoved: () => void
}) {
  const { user } = useAuth()
  const navigate = useNavigate()
  const [position, setPosition] = useState('')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setPosition(rack?.grid_position ?? '')
    setError(null)
  }, [rack])

  if (!rack)
    return (
      <aside className="panel rack-panel">
        <p className="muted">Pick a rack to see its devices.</p>
      </aside>
    )

  const usable = rack.devices.filter((d) => d.platform)

  async function move(e: FormEvent) {
    e.preventDefault()
    setError(null)
    try {
      await api.setRackPosition(rack!.id, position.trim() || null)
      onMoved()
    } catch (err) {
      setError(message(err))
    }
  }

  return (
    <aside className="panel rack-panel">
      <div>
        <h3>{rack.name}</h3>
        <p className="muted">
          {rack.label ?? 'Not on the map'}
          {rack.location ? ` · ${rack.location}` : ''}
          {rack.u_height ? ` · ${rack.u_height}U` : ''}
        </p>
        {rack.source && (
          <Chip tone="muted">
            Position from {rack.source === 'netbox' ? 'NetBox facility ID' : 'Switchyard'}
          </Chip>
        )}
      </div>
      {rack.devices.length === 0 ? (
        <p className="muted">No devices in this rack.</p>
      ) : (
        <table className="compact">
          <thead>
            <tr>
              <th>U</th>
              <th>Device</th>
              <th>Platform</th>
            </tr>
          </thead>
          <tbody>
            {rack.devices.map((d) => (
              <tr key={d.id}>
                <td className="muted">{d.rack_position ?? '—'}</td>
                <td>
                  <strong>{d.name}</strong>
                  {d.role && <div className="muted">{d.role}</div>}
                </td>
                <td>
                  {d.platform ? PLATFORM_LABELS[d.platform] : <Chip tone="warn">Unsupported</Chip>}
                  {d.platform && !d.has_credential && <Chip tone="warn">No credential</Chip>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {hasRole(user, 'operator') && usable.length > 0 && (
        <button
          onClick={() =>
            navigate('/changes', {
              state: { deviceIds: usable.map((d) => d.id), title: `Rack ${rack.name}: ` },
            })
          }
        >
          New change for this rack ({usable.length})
        </button>
      )}
      {isAdmin && (
        <form className="move" onSubmit={move}>
          <label>
            Position in Switchyard
            <input
              className="mono"
              value={position}
              onChange={(e) => setPosition(e.target.value)}
              placeholder={rack.facility_id ?? `${floorSpace}.AJ05`}
            />
          </label>
          {position.trim() !== (rack.grid_position ?? '') && (
            <button type="submit" className="secondary">
              {position.trim() ? 'Move rack' : 'Use NetBox facility ID'}
            </button>
          )}
          <p className="muted hint">
            Overrides the NetBox facility ID. Leave empty to use NetBox again.
          </p>
          <ErrorText error={error} />
        </form>
      )}
    </aside>
  )
}

// --- create / edit -----------------------------------------------------------------

function columnLabels(first: string, count: number): string[] {
  let n = 0
  for (const ch of first.toUpperCase()) n = n * 26 + (ch.charCodeAt(0) - 64)
  const out: string[] = []
  for (let i = 0; i < count; i++) {
    let x = n + i
    let label = ''
    while (x > 0) {
      const rem = (x - 1) % 26
      label = String.fromCharCode(65 + rem) + label
      x = Math.floor((x - 1) / 26)
    }
    out.push(label)
  }
  return out
}

function PlanForm({
  plan,
  onSaved,
  onCancel,
  onDeleted,
}: {
  plan?: FloorPlan
  onSaved: (p: FloorPlan) => void
  onCancel: () => void
  onDeleted?: () => void
}) {
  const [sites, setSites] = useState<Site[]>([])
  const [form, setForm] = useState({
    site_id: plan?.site_id ?? 0,
    name: plan?.name ?? '',
    floor_space: plan?.floor_space ?? '',
    location: plan?.location ?? '',
    first_column: plan?.first_column ?? 'A',
    column_count: plan?.column_count ?? 12,
    first_row: plan?.first_row ?? 1,
    row_count: plan?.row_count ?? 10,
  })
  const [features, setFeatures] = useState<Record<string, FeatureKind>>(plan?.features ?? {})
  const [brush, setBrush] = useState<FeatureKind | 'clear'>('cold_aisle')
  const [error, setError] = useState<string | null>(null)
  const [confirmDelete, setConfirmDelete] = useState(false)

  useEffect(() => {
    api
      .sites()
      .then((s) => {
        setSites(s)
        if (!plan && s.length) setForm((f) => ({ ...f, site_id: f.site_id || s[0].id }))
      })
      .catch((e) => setError(message(e)))
  }, [plan])

  const validFirst = /^[A-Za-z]{1,2}$/.test(form.first_column)
  const cols = validFirst ? columnLabels(form.first_column, Math.min(form.column_count, 100)) : []
  const rows = Array.from({ length: Math.min(form.row_count, 99) }, (_, i) =>
    String(form.first_row + i).padStart(2, '0'),
  )

  function paint(cell: string) {
    setFeatures((f) => {
      const next = { ...f }
      if (brush === 'clear' || next[cell] === brush) delete next[cell]
      else next[cell] = brush
      return next
    })
  }

  async function submit(e: FormEvent) {
    e.preventDefault()
    setError(null)
    // Drop painted cells that fell outside a smaller grid.
    const inGrid = new Set(cols.flatMap((c) => rows.map((r) => `${c}${r}`)))
    const kept = Object.fromEntries(Object.entries(features).filter(([c]) => inGrid.has(c)))
    const body = { ...form, location: form.location || null, features: kept }
    try {
      const saved = plan
        ? await api.updateFloorPlan(plan.id, {
            name: body.name,
            location: body.location,
            first_column: body.first_column,
            column_count: body.column_count,
            first_row: body.first_row,
            row_count: body.row_count,
            features: kept,
          })
        : await api.createFloorPlan(body)
      onSaved(saved)
    } catch (err) {
      setError(message(err))
    }
  }

  async function remove() {
    try {
      await api.deleteFloorPlan(plan!.id)
      onDeleted?.()
    } catch (err) {
      setError(message(err))
    }
  }

  const num = (v: string) => (v === '' ? 0 : Number(v))

  return (
    <form className="panel" onSubmit={submit}>
      <h3>{plan ? `Edit ${plan.name}` : 'New floor plan'}</h3>
      <div className="grid">
        <label>
          Site
          <select
            value={form.site_id}
            disabled={!!plan}
            onChange={(e) => setForm({ ...form, site_id: Number(e.target.value) })}
          >
            {sites.map((s) => (
              <option key={s.id} value={s.id}>
                {s.name}
              </option>
            ))}
          </select>
        </label>
        <label>
          Room name
          <input
            value={form.name}
            onChange={(e) => setForm({ ...form, name: e.target.value })}
            placeholder="Hall A"
            required
          />
        </label>
        <label>
          Floor space (TIA-606-C)
          <input
            className="mono"
            value={form.floor_space}
            disabled={!!plan}
            onChange={(e) => setForm({ ...form, floor_space: e.target.value })}
            placeholder="1A"
            required
          />
        </label>
        <label>
          NetBox location
          <input
            value={form.location}
            onChange={(e) => setForm({ ...form, location: e.target.value })}
            placeholder="Optional, e.g. Hall A"
          />
        </label>
        <label>
          First column
          <input
            className="mono"
            value={form.first_column}
            onChange={(e) => setForm({ ...form, first_column: e.target.value.toUpperCase() })}
          />
        </label>
        <label>
          Columns
          <input
            type="number"
            min={1}
            max={100}
            value={form.column_count}
            onChange={(e) => setForm({ ...form, column_count: num(e.target.value) })}
          />
        </label>
        <label>
          First row
          <input
            type="number"
            min={0}
            max={98}
            value={form.first_row}
            onChange={(e) => setForm({ ...form, first_row: num(e.target.value) })}
          />
        </label>
        <label>
          Rows
          <input
            type="number"
            min={1}
            max={99}
            value={form.row_count}
            onChange={(e) => setForm({ ...form, row_count: num(e.target.value) })}
          />
        </label>
      </div>
      <p className="muted hint">
        Racks are placed by their TIA-606-C ID, floor space then grid cell: rack{' '}
        <code>
          {form.floor_space || '1A'}.{cols[2] ?? 'AJ'}
          {rows[4] ?? '05'}
        </code>{' '}
        sits at column {cols[2] ?? 'AJ'}, row {rows[4] ?? '05'}. IDs without a floor space use the
        NetBox location.
      </p>
      <div className="actions brushes">
        <strong>Mark cells</strong>
        {FEATURES.map((f) => (
          <label key={f.kind} className="radio">
            <input type="radio" checked={brush === f.kind} onChange={() => setBrush(f.kind)} />
            <i className={`swatch feature ${f.kind}`} /> {f.label}
          </label>
        ))}
        <label className="radio">
          <input type="radio" checked={brush === 'clear'} onChange={() => setBrush('clear')} />
          Clear
        </label>
      </div>
      {cols.length > 0 && (
        <Grid map={{ columns: cols, rows, racks: [] }} paint={paint} features={features} />
      )}
      <ErrorText error={error} />
      <div className="actions">
        <button type="submit">{plan ? 'Save plan' : 'Create plan'}</button>
        <button type="button" className="secondary" onClick={onCancel}>
          Cancel
        </button>
        {plan && !confirmDelete && (
          <button type="button" className="link danger" onClick={() => setConfirmDelete(true)}>
            Delete plan
          </button>
        )}
        {plan && confirmDelete && (
          <span className="confirm-box">
            Delete this plan? Racks and devices stay.
            <button type="button" className="danger" onClick={remove}>
              Delete
            </button>
            <button type="button" className="secondary" onClick={() => setConfirmDelete(false)}>
              Keep
            </button>
          </span>
        )}
      </div>
    </form>
  )
}
