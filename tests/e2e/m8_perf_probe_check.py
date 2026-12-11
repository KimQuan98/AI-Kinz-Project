"""
M8 S3: a check of the performance probe itself (tests/e2e/m8_perf_instrument.js). Not part of pytest
(it needs a browser, like the other e2e scripts). Exit code 0 when every check passes.

Why it exists: the first headed run measured "P2 wheel through tracks" at p95 ~490 ms. The
tracks there overflow by only a few pixels, so most wheels met the scroll limit and changed nothing.
The probe kept those wheels pending and charged them to the next change, which a later wheel
(scrolling back) made: latencies of 758, 726, 695 ... ms, one wheel interval apart. A wheel that
cannot move the scroller in its direction is not an input waiting for an answer: it must be counted
as at the limit, never charged to a later update.

The page here is a bare .tl-scroll element with a non-passive wheel listener, as the app's timeline
has, so only the probe is under test.
  A  15 px of vertical overflow; 20 wheels down then 20 up, 100 px, 16 ms apart (the harness's old
     pattern): no latency may exceed 100 ms, the wheels at the limit are counted (at_limit), and
     answered + at_limit + unanswered == inputs.
  B  300 px of overflow; 40 wheels alternating +100 / -100 (always in range): every wheel answered,
     none at the limit.
  C  horizontal: 15 px of overflow, horizontal wheels (deltaX) 20 right then 20 left, the same
     rules as A.

Usage: python tests/e2e/m8_perf_probe_check.py [--headed]
"""
import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

INSTRUMENT = Path(__file__).with_name("m8_perf_instrument.js")

PAGE = """<!doctype html><html><body style="margin:0">
<div class="tl-scroll" style="position:absolute;left:0;top:0;width:600px;height:300px;overflow:auto">
  <div id="inner" style="width:600px;height:300px"></div>
</div>
<script>
  // as in the app (TimelinePanel's onWheel, { passive: false }): a non-passive wheel listener on the
  // scroller, so the browser dispatches each wheel before it scrolls (not on the compositor first)
  document.querySelector('.tl-scroll').addEventListener('wheel', () => {}, { passive: false })
</script></body></html>"""


def case(page, label, sig, w, h, wheels):
    # from a clean reset (a headed window draws classic scrollbars, which take room): width first,
    # then height, so each overflow is measured against the box as it is
    overflow = page.evaluate("""([w, h]) => {
      const s = document.querySelector('.tl-scroll'), i = document.getElementById('inner')
      i.style.width = '0px'; i.style.height = '0px'; s.scrollTop = 0; s.scrollLeft = 0
      i.style.width = (s.clientWidth + w) + 'px'
      i.style.height = (s.clientHeight + h) + 'px'
      return [s.scrollWidth - s.clientWidth, s.scrollHeight - s.clientHeight] }""", [w, h])
    page.wait_for_timeout(200)
    page.mouse.move(300, 150)
    page.evaluate("([l, s]) => window.__m8.arm({label: l, sig: s, types: ['wheel']})", [label, sig])
    for d in wheels:
        page.mouse.wheel(d, 0) if sig == "scrollX" else page.mouse.wheel(0, d)
        page.wait_for_timeout(16)
    page.wait_for_timeout(300)
    rec = page.evaluate("() => window.__m8.disarm()")
    lat = [r["lat"] for r in rec["results"]]
    return {"label": label, "overflow_xy_px": overflow, "inputs": len(rec["inputs"]), "answered": len(lat), "unanswered": rec["unanswered"],
            "at_limit": rec.get("at_limit"), "max_ms": round(max(lat), 1) if lat else None,
            "raw_ms": [round(x, 1) for x in lat]}


def main():
    headed = "--headed" in sys.argv
    fails = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="msedge", headless=not headed)
        page = browser.new_page(viewport={"width": 800, "height": 400}, device_scale_factor=1)
        page.set_content(PAGE)
        page.add_script_tag(content=INSTRUMENT.read_text(encoding="utf-8"))
        out = []
        out.append(case(page, "A clamped vertical", "scrollY", 0, 15, [100] * 20 + [-100] * 20))
        out.append(case(page, "B in-range vertical", "scrollY", 0, 300, [100, -100] * 20))
        out.append(case(page, "C clamped horizontal", "scrollX", 15, 0, [100] * 20 + [-100] * 20))
        browser.close()
    for r in out:
        print(json.dumps(r))
        if r["at_limit"] is None:
            fails.append(f"{r['label']}: the probe does not count wheels at the scroll limit (no at_limit)")
            continue
        if r["answered"] + r["at_limit"] + r["unanswered"] != r["inputs"]:
            fails.append(f"{r['label']}: answered + at_limit + unanswered != inputs")
        if r["max_ms"] is None or r["max_ms"] > 100:
            fails.append(f"{r['label']}: max latency {r['max_ms']} ms (a wheel charged to a later change)")
    a, b, c = out
    if a["at_limit"] is not None and a["at_limit"] < 30:
        fails.append(f"A: only {a['at_limit']} of 40 wheels counted at the limit (expected >= 30)")
    if c["at_limit"] is not None and c["at_limit"] < 30:
        fails.append(f"C: only {c['at_limit']} of 40 wheels counted at the limit (expected >= 30)")
    if b["answered"] != b["inputs"] or b["at_limit"]:
        fails.append(f"B: {b['answered']} of {b['inputs']} answered, at_limit {b['at_limit']} (expected all, 0)")
    print("PASS" if not fails else "FAIL\n  " + "\n  ".join(fails))
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
