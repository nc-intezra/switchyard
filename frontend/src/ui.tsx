import type { ReactNode } from 'react'
import { PLATFORM_LABELS } from './api'
import type { Device, Role, User } from './api'

const RANK: Record<Role, number> = { viewer: 10, operator: 20, admin: 30 }

// eslint-disable-next-line react-refresh/only-export-components
export function hasRole(user: User | null, role: Role): boolean {
  return !!user && RANK[user.role] >= RANK[role]
}

// eslint-disable-next-line react-refresh/only-export-components
export function ago(iso: string | null): string {
  if (!iso) return 'never'
  // The API returns UTC; SQLite in development drops the zone.
  const t = new Date(/[zZ]|[+-]\d\d:\d\d$/.test(iso) ? iso : iso + 'Z').getTime()
  const s = Math.max(0, Math.round((Date.now() - t) / 1000))
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}

export function Chip({ children, tone }: { children: ReactNode; tone?: 'warn' | 'muted' }) {
  return <span className={`chip ${tone ?? ''}`}>{children}</span>
}

export function PlatformCell({ device }: { device: Device }) {
  if (device.platform) return <>{PLATFORM_LABELS[device.platform]}</>
  if (device.netbox_platform)
    return <Chip tone="warn">Unsupported: {device.netbox_platform}</Chip>
  return <Chip tone="warn">No platform</Chip>
}

export function RackCell({ device }: { device: Device }) {
  if (!device.rack) return <span className="muted">—</span>
  return (
    <>
      {device.rack.name}
      {device.rack.facility_id && <span className="muted"> · {device.rack.facility_id}</span>}
    </>
  )
}

export function ErrorText({ error }: { error: string | null }) {
  return error ? (
    <p className="error" role="alert">
      {error}
    </p>
  ) : null
}
