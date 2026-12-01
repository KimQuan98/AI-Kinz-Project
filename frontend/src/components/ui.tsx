import type { ButtonHTMLAttributes, ReactNode } from 'react'
import type { CapabilityStatus, JobStatus } from '../types/api'

type Variant = 'default' | 'primary' | 'danger' | 'ghost'

export function Button({ variant = 'default', size, icon, className = '', children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: Variant; size?: 'sm'; icon?: boolean }) {
  const cls = ['btn', variant !== 'default' && variant, size, icon && 'icon', className].filter(Boolean).join(' ')
  return <button type="button" className={cls} {...rest}>{children}</button>
}

export function Card({ title, action, children, className = '' }:
  { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string }) {
  return (
    <section className={`card ${className}`}>
      {(title || action) && (
        <div className="card-title">
          {title && <h3>{title}</h3>}
          {action}
        </div>
      )}
      {children}
    </section>
  )
}

export function PageHeading({ title, subtitle, actions }:
  { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <header className="page-heading">
      <div>
        <h1>{title}</h1>
        {subtitle && <p>{subtitle}</p>}
      </div>
      {actions && <div style={{ display: 'flex', gap: 10 }}>{actions}</div>}
    </header>
  )
}

const JOB_BADGE: Record<JobStatus, [string, string]> = {
  queued: ['Queued', ''],
  validating: ['Validating', 'info'],
  scheduled: ['Scheduled', 'info'],
  processing: ['Processing', 'violet'],
  completed: ['Completed', 'ok'],
  failed: ['Failed', 'err'],
  cancelled: ['Cancelled', ''],
  interrupted: ['Interrupted', 'warn'],
}

export function JobBadge({ status }: { status: JobStatus }) {
  const [label, cls] = JOB_BADGE[status]
  return <span className={`badge ${cls}`}>{label}</span>
}

const CAP_BADGE: Record<CapabilityStatus, [string, string]> = {
  available: ['Available', 'ok'],
  missing: ['Not installed', 'warn'],
  disabled: ['Disabled', ''],
  not_implemented: ['Not implemented', 'err'],
}

export function CapabilityBadge({ status, phase }: { status: CapabilityStatus; phase?: number | null }) {
  const [label, cls] = CAP_BADGE[status]
  return (
    <span className={`badge ${cls}`}>
      {label}{status !== 'available' && phase ? ` · Phase ${phase}` : ''}
    </span>
  )
}

export function ProgressBar({ value, tone }: { value: number; tone?: 'ok' | 'err' }) {
  const v = Math.max(0, Math.min(100, value))
  return (
    <div className={`progress ${tone ?? ''}`} role="progressbar" aria-valuenow={Math.round(v)}
      aria-valuemin={0} aria-valuemax={100}>
      <span style={{ width: `${v}%` }} />
    </div>
  )
}

export function Tabs<T extends string>({ tabs, value, onChange, label }:
  { tabs: { id: T; label: string; count?: number }[]; value: T; onChange: (v: T) => void; label: string }) {
  return (
    <div className="tabs" role="tablist" aria-label={label}>
      {tabs.map((t) => (
        <button key={t.id} type="button" role="tab" className="tab" aria-selected={t.id === value}
          onClick={() => onChange(t.id)}>
          {t.label}{t.count !== undefined && <span className="count">{t.count}</span>}
        </button>
      ))}
    </div>
  )
}

export function Switch({ checked, onChange, label }:
  { checked: boolean; onChange: (v: boolean) => void; label: string }) {
  return (
    <span className="switch">
      <input type="checkbox" role="switch" aria-label={label} checked={checked}
        onChange={(e) => onChange(e.target.checked)} />
      <span />
    </span>
  )
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`
  if (n < 1024 ** 2) return `${(n / 1024).toFixed(1)} KB`
  if (n < 1024 ** 3) return `${(n / 1024 ** 2).toFixed(1)} MB`
  return `${(n / 1024 ** 3).toFixed(2)} GB`
}

export function formatDuration(s: number | null): string {
  if (s == null) return '—'
  const m = Math.floor(s / 60)
  const sec = Math.round(s % 60)
  return `${m}:${String(sec).padStart(2, '0')}`
}

export function timeAgo(iso: string): string {
  const t = Date.parse(iso)
  if (Number.isNaN(t)) return ''
  const s = Math.max(0, (Date.now() - t) / 1000)
  if (s < 60) return 'just now'
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return `${Math.floor(s / 86400)} d ago`
}
