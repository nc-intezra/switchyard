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
    let message = resp.statusText
    try {
      const body = await resp.json()
      if (typeof body.detail === 'string') message = body.detail
    } catch {
      // not JSON
    }
    throw new ApiError(resp.status, message)
  }
  if (resp.status === 204) return undefined as T
  return resp.json() as Promise<T>
}

function json(method: string, body: unknown): RequestInit {
  return { method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }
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
}
