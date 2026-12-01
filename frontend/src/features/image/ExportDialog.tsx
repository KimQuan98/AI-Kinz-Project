import { useState } from 'react'
import { FormDialog } from '../../components/Dialog'
import { api } from '../../services/api'
import type { ExportOptions, Job, Media } from '../../types/api'

const SIZES: [string, number | null][] = [
  ['Full size', null], ['4096 px', 4096], ['2048 px (web, large)', 2048], ['1080 px (social)', 1080], ['640 px (thumbnail)', 640],
]

export function ExportDialog({ media, name, onClose, onStarted }: {
  media: Media; name: string; onClose: () => void; onStarted: (job: Job) => void
}) {
  const [opts, setOpts] = useState<ExportOptions>({ format: 'jpg', quality: 92, max_long_side: null, strip_metadata: false })
  const lossy = opts.format === 'jpg' || opts.format === 'webp'
  const long = Math.max(media.width ?? 0, media.height ?? 0)

  return (
    <FormDialog title={`Export ${name}`} submitLabel="Export" onClose={onClose}
      onSubmit={async () => { const { job } = await api.exportImage(media.id, opts); onStarted(job) }}>
      <div className="field">
        <label htmlFor="ex-format">Format</label>
        <select id="ex-format" className="select" value={opts.format}
          onChange={(e) => setOpts({ ...opts, format: e.target.value as ExportOptions['format'] })}>
          <option value="jpg">JPEG — smallest, best for photos</option>
          <option value="png">PNG — lossless, keeps transparency</option>
          <option value="webp">WEBP — small, keeps transparency</option>
          <option value="tiff">TIFF — lossless, for print</option>
        </select>
      </div>
      {lossy && (
        <div className="field">
          <label htmlFor="ex-quality">Quality: {opts.quality}</label>
          <input id="ex-quality" type="range" min={60} max={100} value={opts.quality} style={{ accentColor: 'var(--primary)' }}
            onChange={(e) => setOpts({ ...opts, quality: Number(e.target.value) })} />
        </div>
      )}
      <div className="field">
        <label htmlFor="ex-size">Size</label>
        <select id="ex-size" className="select" value={String(opts.max_long_side ?? '')}
          onChange={(e) => setOpts({ ...opts, max_long_side: e.target.value ? Number(e.target.value) : null })}>
          {SIZES.filter(([, v]) => v === null || v < long).map(([label, v]) => (
            <option key={label} value={String(v ?? '')}>{label}{v === null && long ? ` (${media.width} × ${media.height})` : ''}</option>
          ))}
        </select>
      </div>
      <label className="check-row">
        <input type="checkbox" checked={opts.strip_metadata}
          onChange={(e) => setOpts({ ...opts, strip_metadata: e.target.checked })} />
        <span>Remove camera data and location (EXIF) and the colour profile</span>
      </label>
      {opts.format === 'jpg' && (
        <p className="small muted">JPEG has no transparency; transparent areas become white.</p>
      )}
      <p className="small muted">The export is saved in the project's exports folder. Nothing else changes.</p>
    </FormDialog>
  )
}
