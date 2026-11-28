export type Role = 'viewer' | 'operator' | 'admin'

export interface User {
  id: number
  username: string
  display_name: string | null
  email: string | null
  source: 'local' | 'ldap'
  role: Role
  is_active: boolean
  created_at: string
  last_login_at: string | null
}

export interface ApiTokenInfo {
  prefix: string
  created_at: string
  last_used_at: string | null
}

export interface ApiTokenCreated extends ApiTokenInfo {
  /** Shown only once, when the token is generated. */
  token: string
}

export interface AuditEvent {
  id: number
  at: string
  actor: string
  action: string
  target: string | null
  outcome: string
  client_addr: string | null
  detail: Record<string, unknown> | null
  message: string | null
}

export type Platform =
  | 'cisco_ios'
  | 'cisco_nxos'
  | 'juniper_junos'
  | 'extreme_exos'
  | 'netgate_tnsr'
  | 'unifi_os'

export const PLATFORM_LABELS: Record<Platform, string> = {
  cisco_ios: 'Cisco IOS',
  cisco_nxos: 'Cisco NX-OS',
  juniper_junos: 'Juniper Junos',
  extreme_exos: 'Extreme EXOS',
  netgate_tnsr: 'Netgate TNSR',
  unifi_os: 'UniFi OS',
}

export interface Site {
  id: number
  name: string
  slug: string
  region: string | null
}

export interface Rack {
  id: number
  name: string
  site_id: number
  location: string | null
  facility_id: string | null
  grid_position: string | null
}

export interface Device {
  id: number
  source: 'netbox' | 'local'
  netbox_id: number | null
  name: string
  host: string | null
  port: number | null
  platform: Platform | null
  netbox_platform: string | null
  role: string | null
  status: string | null
  tenant: string | null
  tags: string[]
  site: Site | null
  rack: Rack | null
  rack_position: number | null
  credential: { id: number; name: string } | null
  removed_from_source_at: string | null
  synced_at: string | null
}

export interface Credential {
  id: number
  name: string
  description: string | null
  username: string
  has_enable_secret: boolean
  updated_at: string
}

export type FilterField =
  | 'site'
  | 'location'
  | 'rack'
  | 'role'
  | 'tag'
  | 'tenant'
  | 'platform'
  | 'status'
  | 'source'

export type Filters = Partial<Record<FilterField, string[]>>

export interface Group {
  id: number
  name: string
  description: string | null
  filters: Filters
  device_ids: number[]
  device_count: number
}

export interface SyncRun {
  id: number
  started_at: string
  finished_at: string | null
  trigger: string
  actor: string
  outcome: string
  counts: Record<string, number | string[]> | null
  error: string | null
}

export interface InventoryStatus {
  netbox_configured: boolean
  netbox_url: string | null
  sync_interval_minutes: number
  credential_key_configured: boolean
  last_sync: SyncRun | null
}

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

export const API_DOWN =
  "The Switchyard API isn't running or can't be reached. An administrator can find " +
  'out why with "sudo switchyard check" on the server, or from the API container ' +
  'logs on a Docker install.'

const TOKEN_KEY = 'switchyard.token'

// sessionStorage: the token is gone when the tab closes, and expires server-side.
export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  const resp = await fetch(path, { ...init, headers })
  if (!resp.ok) {
    let message = ''
    try {
      const body = await resp.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // not JSON
    }
    // A 502-504 with no API error body comes from the web proxy: the API behind it
    // is down. HTTP/2 responses have no status text, so always say something.
    if (!message && resp.status >= 502 && resp.status <= 504) message = API_DOWN
    if (!message) message = `${resp.statusText || 'Request failed'} (HTTP ${resp.status})`
    throw new ApiError(resp.status, message)
  }
  if (resp.status === 204) return undefined as T
  return resp.json() as Promise<T>
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
}

export type ChangeStatus =
  | 'draft'
  | 'dry_running'
  | 'ready'
  | 'applying'
  | 'pending_confirm'
  | 'applied'
  | 'partially_applied'
  | 'failed'
  | 'rolling_back'
  | 'rolled_back'

export type TargetStatus =
  | 'pending'
  | 'diffing'
  | 'no_changes'
  | 'changes'
  | 'diff_failed'
  | 'applying'
  | 'applied'
  | 'pending_confirm'
  | 'drifted'
  | 'apply_failed'
  | 'skipped'
  | 'rolling_back'
  | 'rolled_back'
  | 'rollback_failed'

export interface PlatformInfo {
  platform: Platform
  supported: boolean
  device_side_diff: boolean
  commit_confirm: boolean
  rollback: boolean
  replace: boolean
  candidate_format: string
}

export interface ChangeTarget {
  id: number
  device_id: number | null
  device_name: string
  host: string | null
  platform: Platform | null
  status: TargetStatus
  dry_run_diff: string | null
  diff_source: 'device' | 'text' | null
  warnings: string[]
  applied_diff: string | null
  rollback_diff: string | null
  output: string | null
  error: string | null
  applied_at: string | null
  has_previous_config: boolean
}

export interface ChangeSummary {
  id: number
  title: string
  created_by: string
  created_at: string
  group_name: string | null
  mode: 'merge' | 'replace'
  status: ChangeStatus
  applied_by: string | null
  applied_at: string | null
  device_count: number
}

export interface Change extends ChangeSummary {
  description: string | null
  group_id: number | null
  candidate: string
  stop_on_failure: boolean
  confirm_timeout: number | null
  confirm_deadline: string | null
  dry_run_at: string | null
  rolled_back_by: string | null
  rolled_back_at: string | null
  targets: ChangeTarget[]
}

export interface ChangeCreate {
  title: string
  description?: string
  mode: 'merge' | 'replace'
  candidate: string
  device_ids: number[]
  group_id: number | null
  stop_on_failure: boolean
  confirm_timeout: number | null
}

export type FeatureKind =
  | 'cold_aisle'
  | 'hot_aisle'
  | 'cooling'
  | 'power'
  | 'structure'
  | 'door'
  | 'reserved'

export interface FloorPlan {
  id: number
  site_id: number
  site_name: string
  name: string
  floor_space: string
  location: string | null
  first_column: string
  column_count: number
  first_row: number
  row_count: number
  features: Record<string, FeatureKind>
  rack_count: number
}

export interface MapDevice {
  id: number
  name: string
  platform: Platform | null
  role: string | null
  rack_position: number | null
  has_credential: boolean
}

export interface MapRack {
  id: number
  name: string
  location: string | null
  facility_id: string | null
  grid_position: string | null
  u_height: number | null
  cell: string | null
  label: string | null
  source: 'netbox' | 'switchyard' | null
  problem: string | null
  floor_plan_id: number | null
  devices: MapDevice[]
}

export interface FloorPlanMap {
  plan: FloorPlan
  columns: string[]
  rows: string[]
  racks: MapRack[]
  unplaced: MapRack[]
}

export const api = {
  async login(username: string, password: string): Promise<void> {
    const body = new URLSearchParams({ username, password })
    const result = await request<{ access_token: string }>('/api/auth/login', {
      method: 'POST',
      body,
    })
    tokenStore.set(result.access_token)
  },
  me: () => request<User>('/api/auth/me'),
  apiToken: () => request<ApiTokenInfo | null>('/api/auth/me/api-token'),
  createApiToken: () => request<ApiTokenCreated>('/api/auth/me/api-token', { method: 'POST' }),
  revokeApiToken: () => request<void>('/api/auth/me/api-token', { method: 'DELETE' }),
  audit: (limit = 100) => request<AuditEvent[]>(`/api/audit?limit=${limit}`),

  inventoryStatus: () => request<InventoryStatus>('/api/inventory/status'),
  sync: () => request<SyncRun>('/api/inventory/sync', { method: 'POST' }),
  syncs: (limit = 20) => request<SyncRun[]>(`/api/inventory/syncs?limit=${limit}`),
  sites: () => request<Site[]>('/api/sites'),
  devices: (q = '') => request<Device[]>(`/api/devices?q=${encodeURIComponent(q)}`),
  createDevice: (body: Record<string, unknown>) =>
    request<Device>('/api/devices', json('POST', body)),
  updateDevice: (id: number, body: Record<string, unknown>) =>
    request<Device>(`/api/devices/${id}`, json('PATCH', body)),
  deleteDevice: (id: number) => request<void>(`/api/devices/${id}`, { method: 'DELETE' }),

  credentials: () => request<Credential[]>('/api/credentials'),
  createCredential: (body: Record<string, unknown>) =>
    request<Credential>('/api/credentials', json('POST', body)),
  deleteCredential: (id: number) => request<void>(`/api/credentials/${id}`, { method: 'DELETE' }),

  groups: () => request<Group[]>('/api/groups'),
  groupDevices: (id: number) => request<Device[]>(`/api/groups/${id}/devices`),
  previewGroup: (filters: Filters) => request<Device[]>('/api/groups/preview', json('POST', { filters })),
  createGroup: (body: { name: string; description?: string; filters: Filters }) =>
    request<Group>('/api/groups', json('POST', body)),
  deleteGroup: (id: number) => request<void>(`/api/groups/${id}`, { method: 'DELETE' }),

  floorPlans: () => request<FloorPlan[]>('/api/floor-plans'),
  floorPlanMap: (id: number) => request<FloorPlanMap>(`/api/floor-plans/${id}/map`),
  createFloorPlan: (body: Record<string, unknown>) =>
    request<FloorPlan>('/api/floor-plans', json('POST', body)),
  updateFloorPlan: (id: number, body: Record<string, unknown>) =>
    request<FloorPlan>(`/api/floor-plans/${id}`, json('PATCH', body)),
  deleteFloorPlan: (id: number) => request<void>(`/api/floor-plans/${id}`, { method: 'DELETE' }),
  rackPlacement: (id: number) => request<MapRack>(`/api/racks/${id}/placement`),
  setRackPosition: (id: number, grid_position: string | null) =>
    request<MapRack>(`/api/racks/${id}/position`, json('PUT', { grid_position })),

  platforms: () => request<PlatformInfo[]>('/api/platforms'),
  changes: () => request<ChangeSummary[]>('/api/changes'),
  change: (id: number) => request<Change>(`/api/changes/${id}`),
  createChange: (body: ChangeCreate) => request<Change>('/api/changes', json('POST', body)),
  changeAction: (id: number, action: 'dry-run' | 'apply' | 'confirm' | 'rollback') =>
    request<Change>(`/api/changes/${id}/${action}`, { method: 'POST' }),
}
