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
  untested: ['Untested combination', 'warn'],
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

/** A progress bar. `label` is its accessible name (required: an unnamed progress bar is an axe serious finding). */
export function ProgressBar({ value, tone, label }: { value: number; tone?: 'ok' | 'err'; label: string }) {
  const v = Math.max(0, Math.min(100, value))
  return (
    <div className={`progress ${tone ?? ''}`} role="progressbar" aria-label={label} aria-valuenow={Math.round(v)}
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
