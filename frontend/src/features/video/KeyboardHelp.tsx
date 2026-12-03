import { X } from 'lucide-react'
import { ModalDialog } from '../../components/Dialog'
import { Button } from '../../components/ui'
import { KEYMAP, type KeyBinding } from './keymap'

const GROUPS: KeyBinding['group'][] = ['Playback', 'Playhead', 'Editing', 'Selection and focus', 'View', 'General']

/** The ? dialog: every key of the Video Studio, from the same table the key handler uses. */
export function KeyboardHelp({ onClose }: { onClose: () => void }) {
  return (
    <ModalDialog label="Keyboard shortcuts" onEscape={onClose} className="kbd-help">
      <div className="ae-plan-head">
        <h2>Keyboard shortcuts</h2>
        <Button size="sm" icon aria-label="Close" onClick={onClose}><X size={14} /></Button>
      </div>
      <p className="small muted">
        Keys act on the timeline while you are not typing in a field. Tab moves between areas; on the timeline each track
        has one stop, and Ctrl+arrow keys move between clips. Shift+drag on an empty part of a track selects clips in a box.
      </p>
      <table>
        {GROUPS.map((g) => (
          <tbody key={g}>
            <tr><th colSpan={2} scope="colgroup">{g}</th></tr>
            {KEYMAP.filter((b) => b.group === g).map((b) => (
              <tr key={`${b.action}-${b.label}`}>
                <td><kbd>{b.label}</kbd></td>
                <td>{b.help}</td>
              </tr>
            ))}
          </tbody>
        ))}
      </table>
    </ModalDialog>
  )
}
