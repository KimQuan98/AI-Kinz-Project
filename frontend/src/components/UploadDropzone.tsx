import { UploadCloud } from 'lucide-react'
import { useRef, useState, type DragEvent } from 'react'

export function UploadDropzone({ accept, formats, onFiles, disabled, busyLabel }: {
  accept: string; formats: string; onFiles: (files: File[]) => void; disabled?: boolean; busyLabel?: string | null
}) {
  const input = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  function drop(e: DragEvent) {
    e.preventDefault(); setOver(false)
    if (!disabled && e.dataTransfer.files.length) onFiles(Array.from(e.dataTransfer.files))
  }
  return (
    <div
      className={`dropzone ${over ? 'over' : ''}`}
      role="button" tabIndex={0} aria-disabled={disabled}
      onClick={() => !disabled && input.current?.click()}
      onKeyDown={(e) => { if ((e.key === 'Enter' || e.key === ' ') && !disabled) { e.preventDefault(); input.current?.click() } }}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }}
      onDragLeave={() => setOver(false)}
      onDrop={drop}
    >
      <UploadCloud size={22} />
      <strong>{busyLabel ?? 'Drag & drop files here'}</strong>
      <span className="small">or click to browse</span>
      <span className="fmt">{formats}</span>
      <input ref={input} type="file" accept={accept} multiple hidden
        onChange={(e) => { if (e.target.files?.length) onFiles(Array.from(e.target.files)); e.target.value = '' }} />
    </div>
  )
}
