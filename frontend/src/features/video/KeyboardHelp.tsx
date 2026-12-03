import { X } from 'lucide-react'
import { ModalDialog } from '../../components/Dialog'
import { Button } from '../../components/ui'
import { KEY_CONDITIONS, KEY_NOTES, helpRows } from './keymap'

/**
 * The keyboard shortcut guide, opened by the "Keyboard shortcuts (?)" button
 * or the ? key. Every row comes from keymap.ts, the same table the key handler
 * uses, so the guide cannot list a key that does not work.
 */
export function KeyboardHelp({ onClose }: { onClose: () => void }) {
  return (
    <ModalDialog label="Keyboard shortcuts" onEscape={onClose} className="kbd-help">
      <div className="ae-plan-head">
        <h2>Keyboard shortcuts</h2>
        <Button size="sm" icon aria-label="Close" onClick={onClose}><X size={14} /></Button>
      </div>
      <h3 className="kbd-help-sub">When shortcuts work</h3>
      <ul className="kbd-help-list small muted" data-testid="kbd-conditions">
        {KEY_CONDITIONS.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <h3 className="kbd-help-sub">Similar shortcuts</h3>
      <ul className="kbd-help-list small" data-testid="kbd-notes">
        {KEY_NOTES.map((c) => <li key={c}>{c}</li>)}
      </ul>
      <table data-testid="kbd-table">
        <caption className="sr-only">Keys and mouse gestures of the Video Studio, by purpose</caption>
        {helpRows().map(({ group, rows }) => (
          <tbody key={group} data-group={group}>
            <tr><th colSpan={2} scope="colgroup">{group}</th></tr>
            {rows.map((r) => (
              <tr key={r.keys.join('|')} data-mouse={r.mouse ? 'true' : undefined}>
                <td className="kbd-keys">
                  {r.keys.map((k, i) => (
                    <span key={k}>{i > 0 && <span className="muted"> or </span>}<kbd>{k}</kbd></span>
                  ))}
                </td>
                <td>{r.help}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
      <div className="dialog-actions">
        <Button onClick={onClose}>Close</Button>
      </div>
    </ModalDialog>
  )
}
