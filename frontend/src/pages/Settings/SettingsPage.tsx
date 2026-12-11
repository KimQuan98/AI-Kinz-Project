import { CheckCircle2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { useApp } from '../../app/appContext'
import { ErrorState, LoadingRows, UnavailableNotice } from '../../components/states'
import { Card, PageHeading, Switch } from '../../components/ui'
import { useAsync } from '../../hooks/useAsync'
import { api, signOut } from '../../services/api'
import type { Settings } from '../../types/api'

export default function SettingsPage() {
  const { me } = useApp()
  const s = useAsync(() => api.settings(), [])
  const [saved, setSaved] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const settings = s.data?.settings

  useEffect(() => {
    document.documentElement.classList.toggle('reduce-motion', !!settings?.reduce_motion)
  }, [settings?.reduce_motion])

  async function save(patch: Partial<Settings>) {
    setError(null)
    try {
      const r = await api.saveSettings(patch)
      s.setData(() => r)
      setSaved(true)
      setTimeout(() => setSaved(false), 1800)
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
  }

  return (
    <div className="page">
      <PageHeading title="Settings" subtitle="Preferences for your account on this computer." />
      <div className="settings-layout">
        <nav className="settings-nav" aria-label="Settings sections">
          <a href="#general">General</a><a href="#storage">Storage</a><a href="#providers">AI providers</a>
          <a href="#privacy">Privacy &amp; security</a><a href="#account">Account</a>
        </nav>
        <div style={{ display: 'grid', gap: 16 }}>
          <Card title="General">
            <span id="general" />
            {s.loading ? <LoadingRows rows={4} height={30} />
              : s.error || !settings ? <ErrorState message={s.error ?? 'No settings'} onRetry={s.reload} />
              : (
                <>
                  <div className="set-row">
                    <div><strong>Language</strong><p>Saved for later. The Studio is English-only for now; translations are not built yet.</p></div>
                    <select className="select" style={{ width: 160 }} aria-label="Language" value={settings.language}
                      onChange={(e) => save({ language: e.target.value as Settings['language'] })}>
                      <option value="en">English</option><option value="zh">中文</option>
                      <option value="es">Español</option><option value="ms">Bahasa Melayu</option>
                    </select>
                  </div>
                  <div className="set-row">
                    <div><strong>Default project type</strong><p>Pre-selected when you create a project.</p></div>
                    <select className="select" style={{ width: 160 }} aria-label="Default project type" value={settings.default_project_kind}
                      onChange={(e) => save({ default_project_kind: e.target.value as Settings['default_project_kind'] })}>
                      <option value="image">Image</option><option value="video">Video</option>
                      <option value="generation">AI generation</option><option value="mixed">Mixed</option>
                    </select>
                  </div>
                  <div className="set-row">
                    <div><strong>Reduce motion</strong><p>Turn off animations and transitions.</p></div>
                    <Switch label="Reduce motion" checked={settings.reduce_motion} onChange={(v) => save({ reduce_motion: v })} />
                  </div>
                  <div className="set-row">
                    <div><strong>Theme</strong><p>The Studio uses the dark theme. A light theme is not available yet.</p></div>
                    <span className="badge">Dark</span>
                  </div>
                  {error && <p className="form-error" role="alert">{error}</p>}
                </>
              )}
          </Card>

          <Card title="Storage">
            <span id="storage" />
            <div className="set-row" style={{ display: 'grid' }}>
              <div><strong>Studio data folder</strong><p>Projects, originals, versions, exports and the Studio database.</p></div>
              <div className="path-box">{me?.data_dir ?? '…'}</div>
            </div>
            <p className="small muted">Change it by setting <code>AIKINZ_DATA_DIR</code> before starting the server.
              Choosing the folder from this screen is not available yet.</p>
          </Card>

          <Card title="AI providers">
            <span id="providers" />
            <UnavailableNotice title="API key storage arrives in Phase 4">
              Cloud providers (DALL·E 3, Kling) need API keys. They will be stored in Windows Credential Manager,
              never in the browser or in project files. Until then the Studio does not accept keys.
            </UnavailableNotice>
          </Card>

          <Card title="Privacy & security">
            <span id="privacy" />
            <ul className="small" style={{ margin: 0, paddingLeft: 18, color: 'var(--ink-2)', display: 'grid', gap: 6 }}>
              <li>The server only listens on this computer (127.0.0.1).</li>
              <li>Your projects and files are visible only to your account.</li>
              <li>Original files are never overwritten; edits are saved as new versions.</li>
            </ul>
          </Card>

          <Card title="Account">
            <span id="account" />
            <div className="set-row">
              <div><strong>{me?.username}</strong><p>Signed in on this computer.</p></div>
              <button type="button" className="btn" onClick={() => void signOut()}>Sign out</button>
            </div>
          </Card>
        </div>
      </div>
      {saved && <div className="toast" role="status"><CheckCircle2 size={16} color="var(--success)" /> Saved</div>}
    </div>
  )
}
