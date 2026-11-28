import { useEffect, useRef, useState } from 'react'

export type ThemeChoice = 'light' | 'dark' | 'system'

const KEY = 'switchyard.theme'
const darkQuery = () => window.matchMedia?.('(prefers-color-scheme: dark)')

function load(): ThemeChoice {
  try {
    const v = localStorage.getItem(KEY)
    if (v === 'light' || v === 'dark') return v
  } catch {
    // storage blocked: follow the system
  }
  return 'system'
}

function save(choice: ThemeChoice) {
  try {
    if (choice === 'system') localStorage.removeItem(KEY)
    else localStorage.setItem(KEY, choice)
  } catch {
    // storage blocked: the choice lasts until the page reloads
  }
}

function apply(choice: ThemeChoice) {
  const root = document.documentElement
  if (choice === 'system') delete root.dataset.theme
  else root.dataset.theme = choice
}

const Sun = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <circle cx="12" cy="12" r="4.5" />
    <path d="M12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M4.9 4.9l1.8 1.8M17.3 17.3l1.8 1.8M4.9 19.1l1.8-1.8M17.3 6.7l1.8-1.8" />
  </svg>
)
const Moon = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <path d="M20.5 14.5A8.5 8.5 0 0 1 9.5 3.5a8.5 8.5 0 1 0 11 11z" />
  </svg>
)
const Monitor = () => (
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3" y="4" width="18" height="12.5" rx="2" />
    <path d="M8.5 20.5h7M12 16.5v4" />
  </svg>
)

const OPTIONS: { value: ThemeChoice; label: string; icon: () => React.JSX.Element }[] = [
  { value: 'light', label: 'Light', icon: Sun },
  { value: 'dark', label: 'Dark', icon: Moon },
  { value: 'system', label: 'Follow system', icon: Monitor },
]

/** Sun/moon button in the top bar. Hover (or click, or keyboard) shows the options. */
export function ThemeMenu() {
  const [choice, setChoice] = useState<ThemeChoice>(load)
  const [systemDark, setSystemDark] = useState(() => !!darkQuery()?.matches)
  const [open, setOpen] = useState(false)
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    const q = darkQuery()
    if (!q) return
    const onChange = (e: MediaQueryListEvent) => setSystemDark(e.matches)
    q.addEventListener('change', onChange)
    return () => q.removeEventListener('change', onChange)
  }, [])

  useEffect(() => {
    if (!open) return
    const onDown = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false)
    }
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && setOpen(false)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open])

  function pick(value: ThemeChoice) {
    setChoice(value)
    apply(value)
    save(value)
    setOpen(false)
  }

  const dark = choice === 'dark' || (choice === 'system' && systemDark)
  const current = OPTIONS.find((o) => o.value === choice)!
  return (
    <div
      ref={ref}
      className={`theme-menu ${open ? 'open' : ''}`}
      onMouseEnter={() => setOpen(true)}
      onMouseLeave={() => setOpen(false)}
    >
      <button
        className="icon-button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`Theme: ${current.label}`}
        title={`Theme: ${current.label}`}
        onClick={() => setOpen(!open)}
      >
        {dark ? <Moon /> : <Sun />}
      </button>
      {open && (
        <div className="theme-options" role="menu">
          {OPTIONS.map(({ value, label, icon: Icon }) => (
            <button
              key={value}
              role="menuitemradio"
              aria-checked={choice === value}
              className={choice === value ? 'selected' : ''}
              onClick={() => pick(value)}
            >
              <Icon />
              <span>{label}</span>
              {choice === value && <span className="check">✓</span>}
            </button>
          ))}
        </div>
      )}
    </div>
  )
}
