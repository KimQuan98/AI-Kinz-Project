// Manual saves ("checkpoints") in order (M6 S2 review). A manual save asked
// for while another save is running must not be dropped: an import's pinned
// "Captions imported from …" revision depends on it. Each request waits its
// turn and then saves the latest document as a manual revision with its own
// label. A failed attempt stays queued (it is retried as the same labelled
// manual save, never as an autosave); a conflict pauses the queue until the
// user resolves it.

/** What one save attempt did: saved, could not start because another save is running, or failed. */
export type SaveOutcome = 'ok' | 'busy' | 'failed'

interface Checkpoint { label?: string; done: (() => void)[] }

export class CheckpointQueue {
  private items: Checkpoint[] = []
  private draining = false
  private again = false
  private save: (label?: string) => Promise<SaveOutcome> = async () => 'busy'
  private blocked: () => boolean = () => true

  /**
   * @param save    one manual save of the latest document with this label
   * @param blocked true while nothing may be saved (no document, or a conflict is open)
   */
  constructor(save?: (label?: string) => Promise<SaveOutcome>, blocked?: () => boolean) {
    if (save && blocked) this.connect(save, blocked)
  }

  /** Set (or replace) the save function and the block test; then saves waiting are tried. */
  connect(save: (label?: string) => Promise<SaveOutcome>, blocked: () => boolean): void {
    this.save = save
    this.blocked = blocked
    void this.drain()
  }

  /** Requests waiting (the one being saved included). */
  get size(): number { return this.items.length }

  /** Labels waiting, oldest first (for tests and diagnostics). */
  get labels(): (string | undefined)[] { return this.items.map((c) => c.label) }

  /** Queue a manual save. Resolves when its first attempt has finished (saved or failed). */
  request(label?: string): Promise<void> {
    return new Promise<void>((resolve) => {
      this.items.push({ label, done: [resolve] })
      void this.drain()
    })
  }

  /** Save the waiting requests in order. Call again whenever a save has finished or a block has lifted. */
  async drain(): Promise<void> {
    if (this.draining) { this.again = true; return }
    this.draining = true
    try {
      do {
        this.again = false
        while (this.items.length && !this.blocked()) {
          const head = this.items[0]!
          const outcome = await this.save(head.label)
          if (outcome === 'busy') break                     // the running save calls drain() when it ends
          // clear() may have run while this save was awaited, and newer requests may
          // have been queued since: only ever remove this exact request, if still present.
          const at = this.items.indexOf(head)
          if (outcome === 'ok' && at >= 0) this.items.splice(at, 1)
          for (const f of head.done.splice(0)) f()
          if (outcome === 'failed' && at >= 0) return       // kept; retried after the retry delay, an edit, or the conflict choice
        }
      } while (this.again)
    } finally {
      this.draining = false
    }
  }

  /** Drop every request (another sequence was opened, or the user took the other copy). */
  clear(): void {
    const items = this.items
    this.items = []
    for (const c of items) for (const f of c.done.splice(0)) f()
  }
}
