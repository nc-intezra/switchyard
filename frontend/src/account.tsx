import { useEffect, useRef, useState } from 'react'
import { api } from './api'
import type { ApiTokenCreated, ApiTokenInfo, User } from './api'
import { ago, ErrorText } from './ui'

function scrapeConfig(host: string, scheme: string) {
  return `scrape_configs:
  - job_name: switchyard
    scheme: ${scheme}
    metrics_path: /metrics
    authorization:
      type: Bearer
      credentials_file: /etc/prometheus/switchyard.token
    static_configs:
      - targets: ['${host}']`
}

function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [copied, setCopied] = useState(false)
  async function copy() {
    try {
      await navigator.clipboard.writeText(text)
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    } catch {
      // clipboard blocked (plain HTTP or permissions): the text is selectable
    }
  }
  return (
    <button type="button" className="secondary" onClick={copy}>
      {copied ? 'Copied' : label}
    </button>
  )
}

/** The metrics API token section of the account panel. */
function ApiTokenSection() {
  const [info, setInfo] = useState<ApiTokenInfo | null | undefined>(undefined)
  const [created, setCreated] = useState<ApiTokenCreated | null>(null)
  const [confirm, setConfirm] = useState<'regenerate' | 'revoke' | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    api
      .apiToken()
      .then(setInfo)
      .catch((e: Error) => setError(e.message))
  }, [])

  async function generate() {
    setBusy(true)
    setError(null)
    try {
      const result = await api.createApiToken()
      setCreated(result)
      setInfo(result)
      setConfirm(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  async function revoke() {
    setBusy(true)
    setError(null)
    try {
      await api.revokeApiToken()
      setInfo(null)
      setCreated(null)
      setConfirm(null)
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  const { host, protocol } = window.location
  const scheme = protocol.replace(':', '')

  return (
    <section className="token-section">
      <h3>Metrics API token</h3>
      <p className="muted hint">
        Prometheus and other scrapers send this token to read <code>/metrics</code>. It works only
        for <code>/metrics</code>, not for the rest of Switchyard, and stops working if your account
        is disabled.
      </p>

      {info === undefined && !error && <p className="muted">Loading…</p>}

      {info === null && (
        <div className="actions">
          <span className="muted">You don't have a token yet.</span>
          <button onClick={generate} disabled={busy}>
            Generate token
          </button>
        </div>
      )}

      {info && (
        <dl className="facts">
          <dt>Token</dt>
          <dd className="mono">{info.prefix}…</dd>
          <dt>Created</dt>
          <dd title={new Date(info.created_at).toLocaleString()}>{ago(info.created_at)}</dd>
          <dt>Last used</dt>
          <dd>{info.last_used_at ? ago(info.last_used_at) : 'Never'}</dd>
        </dl>
      )}

      {created && (
        <div className="new-token" role="status">
          <strong>Copy your token now. It won't be shown again.</strong>
          <div className="token-row">
            <input
              className="mono"
              readOnly
              value={created.token}
              aria-label="New API token"
              onFocus={(e) => e.currentTarget.select()}
            />
            <CopyButton text={created.token} />
          </div>
        </div>
      )}

      {info && !confirm && (
        <div className="actions">
          <button className="secondary" onClick={() => setConfirm('regenerate')} disabled={busy}>
            Regenerate
          </button>
          <button className="secondary danger" onClick={() => setConfirm('revoke')} disabled={busy}>
            Revoke
          </button>
        </div>
      )}

      {confirm && (
        <div className="confirm-box warn">
          <span>
            {confirm === 'regenerate'
              ? 'The current token stops working right away. Regenerate?'
              : 'Scrapers using this token will get 401. Revoke?'}
          </span>
          <button
            className={confirm === 'revoke' ? 'danger' : ''}
            onClick={confirm === 'revoke' ? revoke : generate}
            disabled={busy}
          >
            {confirm === 'revoke' ? 'Revoke' : 'Regenerate'}
          </button>
          <button className="link" onClick={() => setConfirm(null)}>
            Cancel
          </button>
        </div>
      )}

      <ErrorText error={error} />

      <details className="scrape-help">
        <summary>Prometheus scrape config</summary>
        <p className="hint muted">
          Save the token to a file Prometheus can read, then add this job:
        </p>
        <pre className="mono">{scrapeConfig(host, scheme)}</pre>
        <CopyButton text={scrapeConfig(host, scheme)} label="Copy config" />
      </details>
    </section>
  )
}

/** The username in the top bar. Clicking it opens the account panel. */
export function AccountButton({ user }: { user: User }) {
  const ref = useRef<HTMLDialogElement>(null)
  const [open, setOpen] = useState(false)

  function show() {
    setOpen(true)
    ref.current?.showModal()
  }
  function close() {
    ref.current?.close()
  }

  return (
    <>
      <button className="link account-button" onClick={show} aria-haspopup="dialog">
        {user.display_name ?? user.username} · {user.role}
      </button>
      <dialog
        ref={ref}
        className="account-dialog"
        aria-labelledby="account-title"
        onClose={() => setOpen(false)}
        onClick={(e) => {
          // Close on a click on the backdrop, not on the dialog's own padding.
          if (e.target !== ref.current) return
          const r = ref.current.getBoundingClientRect()
          const inside =
            e.clientX >= r.left && e.clientX <= r.right && e.clientY >= r.top && e.clientY <= r.bottom
          if (!inside) close()
        }}
      >
        <div className="heading">
          <h2 id="account-title">Your account</h2>
          <button className="link" onClick={close} aria-label="Close">
            Close
          </button>
        </div>
        <dl className="facts">
          <dt>Username</dt>
          <dd>{user.username}</dd>
          {user.display_name && (
            <>
              <dt>Name</dt>
              <dd>{user.display_name}</dd>
            </>
          )}
          <dt>Role</dt>
          <dd>{user.role}</dd>
          <dt>Sign-in</dt>
          <dd>{user.source === 'ldap' ? 'Directory (LDAP)' : 'Local account'}</dd>
        </dl>
        {/* Mount on open so the token status is fresh each time. */}
        {open && <ApiTokenSection />}
      </dialog>
    </>
  )
}
