// M8 S3 performance instrumentation (PHASE3_M8_PLAN.md §9.3), injected by tests/e2e/m8_perf.py
// with add_init_script. It only observes: it never calls the app, changes the DOM or cancels an event.
// The harness records this file's SHA-256 in every results JSON.
//
// Continuous inputs (wheel, pointermove) use input-to-visual-update latency:
//   t_in   = the input event's event.timeStamp (capture-phase listener on window);
//   commit = the moment the watched DOM value changes (MutationObserver on the timeline and the
//            inspector, a scroll listener, and a requestAnimationFrame check as a fallback);
//   t_vis  = the first requestAnimationFrame callback after that commit + one frame (the display's
//            measured idle frame interval, set by the harness; 16.7 ms until then);
//   latency = t_vis − t_in. Inputs that coalesce are each charged to the first update after them.
// Discrete inputs (click, keydown, pointerup) use the same method for input-to-final-state (the last
// change of the watched value inside the harness's window), plus Event Timing (input to next paint).
(() => {
  if (window.__m8) return
  const P = (window.__m8 = {
    FRAME: 1000 / 60, events: [], longtasks: [], loafs: [], marks: [], resources: [], unsupported: [],
    clicks: [], visibility: [], frames: null,
  })
  const po = (type, fn, extra) => {
    try {
      new PerformanceObserver((list) => list.getEntries().forEach(fn)).observe({ type, buffered: true, ...(extra || {}) })
    } catch (e) { P.unsupported.push(type) }
  }
  po('event', (e) => P.events.push({ name: e.name, start: e.startTime, ps: e.processingStart, pe: e.processingEnd,
    dur: e.duration, id: e.interactionId || 0 }), { durationThreshold: 16 })
  po('longtask', (e) => P.longtasks.push({ start: e.startTime, dur: e.duration }))
  po('long-animation-frame', (e) => P.loafs.push({ start: e.startTime, dur: e.duration, blocking: e.blockingDuration,
    scripts: (e.scripts || []).slice(0, 4).map((s) => ({ invoker: s.invoker, src: (s.sourceURL || '').split('/').pop(),
      fn: s.sourceFunctionName, dur: Math.round(s.duration) })) }))
  po('mark', (e) => P.marks.push({ name: e.name, t: e.startTime, detail: e.detail || null }))
  po('resource', (e) => {
    if (/\/api\/v2\/sequences\/[^/]+\/timeline$/.test(e.name)) {
      P.resources.push({ start: e.startTime, dur: e.duration, end: e.responseEnd, type: e.initiatorType })
    }
  })
  // media seeks: seeking/seeked do not bubble, but a capture listener on the document sees them. They are
  // always counted; they are stored only between seekArm() and seekStop() (at most `cap`), because Quick
  // preview can seek continuously while paused (S3 finding) and storing every event would grow this
  // script's own memory.
  P.seekCount = { seeking: 0, seeked: 0 }
  let seekLog = null, seekCap = 0
  for (const type of ['seeking', 'seeked']) {
    document.addEventListener(type, (e) => {
      const v = e.target
      if (!(v instanceof HTMLMediaElement)) return
      P.seekCount[type] += 1
      if (seekLog && seekLog.length < seekCap) {
        seekLog.push({ type, t: performance.now(), ct: v.currentTime, src: (v.currentSrc || '').split('?')[0].split('/').slice(-3).join('/') })
      }
    }, true)
  }
  P.seekArm = (cap) => { seekLog = []; seekCap = cap || 5000 }
  P.seekStop = () => { const s = seekLog || []; seekLog = null; return s }
  document.addEventListener('visibilitychange', () => P.visibility.push({ t: performance.now(), state: document.visibilityState }))
  window.addEventListener('click', (e) => {
    const el = e.target instanceof Element ? e.target.closest('.seq-item') : null
    if (el) P.clicks.push({ t: e.timeStamp, text: el.textContent })
  }, true)

  // ── watched values ──
  const q = (s) => document.querySelector(s)
  const clip = (id) => q(`[data-clip="${id}"]`)
  const SIGS = {
    scrollX: () => { const el = q('.tl-scroll'); return el ? el.scrollLeft : null },
    scrollY: () => { const el = q('.tl-scroll'); return el ? el.scrollTop : null },
    // the zoom: the grid's width, plus how many clips are drawn (the redraw after a zoom can be a later render)
    zoom: () => { const el = q('.tl-grid'); return el ? `${el.style.width}|${el.querySelectorAll('.tl-clip').length}` : null },
    playhead: () => { const el = q('.tl-playhead'); return el ? el.style.left : null },
    clip: (id) => { const el = clip(id); return el ? `${el.style.left}|${el.style.width}` : null },
    // the drop of a drag: the clip's place, plus the save state that the commit turns to "Unsaved"
    drop: (id) => { const el = clip(id), s = q('.save-state'); return `${el ? el.style.left : ''}|${s ? s.textContent : ''}` },
    // a selection: which clips are selected, plus what the inspector shows
    selection: () => {
      const ids = [...document.querySelectorAll('.tl-clip.selected')].map((e) => e.dataset.clip).join(',')
      const title = q('.meta-title'), f = q('.ci-field input')
      return `${ids}|${title ? title.textContent : ''}|${f ? f.value : ''}`
    },
  }

  let probe = null
  const read = () => { try { return String(SIGS[probe.sig](probe.arg)) } catch (e) { return 'error' } }
  const check = (src) => {
    if (!probe) return
    const v = read()
    if (v === probe.last) return
    probe.last = v
    const tc = performance.now()
    const upd = { tc, tv: null, v: v.slice(0, 120), src }
    probe.updates.push(upd)
    const charged = probe.pending.splice(0)
    requestAnimationFrame((t) => {
      upd.tv = Math.max(t, tc) + P.FRAME
      for (const inp of charged) probe.results.push({ type: inp.type, tin: inp.t, tc, tv: upd.tv, lat: upd.tv - inp.t })
    })
  }
  // A wheel that cannot move the watched scroller in its own direction (it is already at the limit)
  // changes nothing, so it is not waiting for an answer: it is counted in at_limit and never charged
  // to a later change (which a later wheel makes). The direction is read as the app reads it:
  // Shift+wheel scrolls along time by deltaY || deltaX (TimelinePanel's onWheel).
  const atLimit = (e) => {
    if (e.type !== 'wheel' || (probe.sig !== 'scrollX' && probe.sig !== 'scrollY')) return false
    const el = probe.scroller
    if (!el) return false
    const d = probe.sig === 'scrollX' ? (e.shiftKey ? (e.deltaY || e.deltaX) : e.deltaX) : (e.shiftKey ? 0 : e.deltaY)
    if (!d) return false
    const pos = probe.sig === 'scrollX' ? el.scrollLeft : el.scrollTop
    const max = probe.sig === 'scrollX' ? el.scrollWidth - el.clientWidth : el.scrollHeight - el.clientHeight
    return d > 0 ? pos >= max - 1 : pos <= 0
  }
  const onInput = (e) => {
    if (!probe || !probe.types.includes(e.type)) return
    if (probe.key && e.type === 'keydown' && e.key.toLowerCase() !== probe.key.toLowerCase()) return
    const inp = { type: e.type, t: e.timeStamp }
    probe.inputs.push(inp)
    if (atLimit(e)) { inp.atLimit = true; probe.atLimit += 1; return }
    probe.pending.push(inp)
  }
  for (const type of ['wheel', 'pointermove', 'pointerdown', 'pointerup', 'keydown', 'click']) {
    window.addEventListener(type, onInput, { capture: true, passive: true })
  }
  const mo = new MutationObserver((records) => {
    if (!probe) return
    if (records.some((r) => r.type === 'childList')) probe.childTimes.push(performance.now())
    check('mutation')
  })
  const onScroll = () => check('scroll')
  const loop = () => { if (!probe) return; check('raf'); requestAnimationFrame(loop) }

  /** Start watching one value. spec: {label, sig, arg?, types: [event types], key?} */
  P.arm = (spec) => {
    if (probe) P.disarm()
    probe = { ...spec, last: null, inputs: [], pending: [], results: [], updates: [], childTimes: [], atLimit: 0, t0: performance.now() }
    probe.last = read()
    const opts = { subtree: true, childList: true, attributes: true, attributeFilter: ['style', 'class'] }
    for (const sel of ['.tl-scroll', '.meta-title', '.ci-times', '.save-state']) {
      const el = q(sel)
      if (el) mo.observe(sel === '.meta-title' ? el.parentElement : el, opts)
    }
    const sc = q('.tl-scroll')
    if (sc) sc.addEventListener('scroll', onScroll, { passive: true })
    probe.scroller = sc
    requestAnimationFrame(loop)
    return probe.last
  }
  /** Stop watching; return what was recorded. Inputs never followed by a change are `unanswered`;
   *  wheels that met the scroll limit are `at_limit` (neither answered nor unanswered). */
  P.disarm = () => {
    const p = probe
    probe = null
    mo.disconnect()
    if (p && p.scroller) p.scroller.removeEventListener('scroll', onScroll)
    if (!p) return null
    return { label: p.label, sig: p.sig, t0: p.t0, t1: performance.now(), inputs: p.inputs, results: p.results,
      updates: p.updates, unanswered: p.pending.length, at_limit: p.atLimit, childTimes: p.childTimes, last: p.last }
  }

  // ── frame pacing (requestAnimationFrame intervals), as in m5_timeline_perf.py ──
  let frameStop = true
  P.framesStart = () => {
    P.frames = []
    frameStop = false
    let last = null
    const f = (t) => { if (last !== null) P.frames.push(t - last); last = t; if (!frameStop) requestAnimationFrame(f) }
    requestAnimationFrame(f)
  }
  P.framesStop = () => { frameStop = true; return P.frames }

  // frame start times while a sequence opens (P1: the first frame after tl:clips-drawn)
  let ringOn = false
  P.ring = []
  P.ringStart = () => {
    P.ring = []
    ringOn = true
    const f = (t) => { P.ring.push(t); if (ringOn) requestAnimationFrame(f) }
    requestAnimationFrame(f)
  }
  P.ringStop = () => { ringOn = false }
  P.firstFrameAfter = (t) => { const x = P.ring.find((v) => v >= t); return x === undefined ? null : x }

  /** Entries recorded since time t (performance.now()), and clears nothing. */
  P.since = (t) => ({
    events: P.events.filter((e) => e.start >= t), longtasks: P.longtasks.filter((e) => e.start + e.dur >= t),
    loafs: P.loafs.filter((e) => e.start + e.dur >= t), marks: P.marks.filter((e) => e.t >= t),
    resources: P.resources.filter((e) => e.end >= t), clicks: P.clicks.filter((e) => e.t >= t),
    visibility: P.visibility.filter((e) => e.t >= t),
  })
})()
