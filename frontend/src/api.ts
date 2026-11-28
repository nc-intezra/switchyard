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
  return resp.json() as Promise<T>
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
}
