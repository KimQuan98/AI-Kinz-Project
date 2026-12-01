import { AlertTriangle, Construction, Info, RefreshCw } from 'lucide-react'
import type { ReactNode } from 'react'
import { Button } from './ui'

export function EmptyState({ icon, title, children, action }:
  { icon: ReactNode; title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="state">
      <div className="state-icon">{icon}</div>
      <h3>{title}</h3>
      {children && <p>{children}</p>}
      {action}
    </div>
  )
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="state error" role="alert">
      <div className="state-icon"><AlertTriangle size={22} /></div>
      <h3>Something went wrong</h3>
      <p>{message}</p>
      {onRetry && <Button size="sm" onClick={onRetry}><RefreshCw size={14} /> Try again</Button>}
    </div>
  )
}

export function LoadingRows({ rows = 3, height = 44 }: { rows?: number; height?: number }) {
  return (
    <div style={{ display: 'grid', gap: 10 }} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => <div key={i} className="skeleton" style={{ height }} />)}
    </div>
  )
}

export function LoadingGrid({ count = 4 }: { count?: number }) {
  return (
    <div className="grid-cards" aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }, (_, i) => <div key={i} className="skeleton" style={{ height: 190 }} />)}
    </div>
  )
}

/** Clearly marks a feature that is not connected yet (no fake success). */
export function UnavailableNotice({ title, children, tone = 'warn' }:
  { title: string; children: ReactNode; tone?: 'warn' | 'info' }) {
  return (
    <div className={`notice ${tone === 'info' ? 'info' : ''}`} role="note">
      {tone === 'info' ? <Info size={18} /> : <Construction size={18} />}
      <div><strong>{title}</strong>{children}</div>
    </div>
  )
}
