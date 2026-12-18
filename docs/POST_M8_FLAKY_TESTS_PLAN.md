# Post-M8 plan E: the flaky tests and the model-folder leak (plan only)

Status: PLAN ONLY. Branch `post-m8/plans`, made from `1b09627`. Nothing here is implemented.
No test, assertion, threshold, skip count or app code is changed by this document.
Implementation waits for the owner's separate approval, and merging waits until M8 is formally accepted.

Owner's rules for this item: diagnose first; fix test isolation only; no weakened assertions,
no retries until pass, no new skips, no deleted tests.

The three problems:

| ID | Test | Symptom | Cause |
|----|------|---------|-------|
| E1 | `test_image_edit.py::test_edit_job_creates_version_and_keeps_original` | Fails only after `test_render_retry.py` in the same pytest run | Proven: a queued job leaks between test files |
| E2 | `phase3_m6_flow.py` check `box_selects_3_clips_on_2_tracks` | Failed twice in recorded runs (S5, S8), both on a first run; reruns pass | Not proven; most likely a fixed 500 ms wait racing a 300 ms debounce |
| E3 | `test_asr_multilingual.py` (and every test after it) | With `AIKINZ_TEST_ASR` set, later tests use the real `~/.aikinz/models`; the full run deleted the owner's YuNet model | Proven: a module fixture changes `models.models_dir` and never puts it back |

## E1. Order-dependent `test_render_retry` then `test_image_edit`

### Diagnosis (done, read-only, at `1b09627`)

- `test_render_retry.py::test_older_attempt_chains_show_as_one_entry` (lines 230-241) imitates an
  old retry by calling `repo.create_job(..., retry_of=jid, attempt=2)`. That job stays `queued`:
  the test only reads the history, and nothing runs or cancels it.
- The `worker` fixture in `tests/test_render_jobs.py` (lines 54-58) only closes its connection at
  teardown. It does not clean up jobs.
- The test database is shared by the whole pytest session, so the queued `video.render` job is still
  there when `test_image_edit.py` runs.
- `test_image_edit.py`'s `drain(w)` (lines 245-252) claims every queued job, whatever its type, so
  `test_edit_job_creates_version_and_keeps_original` sees 2 job ids instead of 1 and fails.
- Reproduced: running `tests/test_render_retry.py tests/test_image_edit.py` together gives
  1 failed, 35 passed. A probe plugin printing the queued jobs after each test showed
  `('video.render', 'queued', attempt 2, 1 row)` from that test onward.
- Each file passes on its own, and in the normal full run the order happens to hide it most of the time.

### Proposed fix (test-only)

1. In `test_older_attempt_chains_show_as_one_entry`: after its last assertion, cancel the job it
   created (`old`) through the same cancel API it already uses for `jid`. The test's own checks do
   not change; it just stops leaving work behind.
2. In `test_image_edit.py`'s `drain(w)`: claim only image-edit jobs (the job type the file creates),
   using the existing `repo.claim_next(conn, include_types=...)` parameter, so another file's
   leftover job can't be counted. This is a narrower selection, not a weaker
   assertion: the test still requires exactly one job and one new version.

Either change alone fixes the reproduction. Doing both fixes the cause and makes `test_image_edit`
robust against any other file. Owner decision E-1 below.

### Tests for the fix

- Run `tests/test_render_retry.py tests/test_image_edit.py` in that order: must be 0 failed.
- Run each file on its own, and the reverse order: unchanged pass counts.
- Revert each change in turn: the pair must fail again with only that change missing
  (proves each change is what fixes it, or confirms one is enough).
- Full pytest run (three parts, as in the M8 checklist): same pass and skip counts as before, plus 0 new failures.

## E2. Intermittent `box_selects_3_clips_on_2_tracks`

### What is recorded

- It failed twice: the first run after the S5 correction, and the first run in S8 (PHASE3_REPORT.md,
  lines 7191-7212 and 7504-7514). Each time, three more runs of the unmodified suite passed 53/53.
- The check needs four things: the drag rectangle `.tl-box` seen during the drag, the selection
  `c_t, c_v1, c_v2`, the timecode unchanged, and "3 clips selected" in the polite announcer's log.
- Both times the recorded selection was correct, so one of the other three parts failed. The suite
  doesn't record which.

### Diagnosis (done, read-only, 2026-12-18)

A copy of the suite in the scratchpad recorded the time of mouse down, mouse up, the read, and every
announcement. It ran 16 times on an idle PC against the main checkout's build. Nothing was written
into the repository; the checkout stayed clean.

- All 16 passed, every part true. The failure did not reproduce on an idle PC.
- "3 clips selected" was announced 212-218 ms after mouse up in every run.
- The check reads the log 505-515 ms after mouse up (a fixed `wait_for_timeout(500)`).
  So the margin is about 290 ms.
- The selection announcement is debounced by 300 ms in `useAnnouncer` (VideoStudioPage.tsx).
  It fires 300 ms after the selection last changed, and the selection changes during the drag, so
  it lands about 215 ms after mouse up.
- "Playhead 0:00:00:00" was announced in 15 of 16 runs: 11 times around 190 ms before mouse up, 4
  times 232-242 ms after it (only 15-25 ms after the selection announcement). In every run the log
  held both messages separately. No case of React merging the two updates into one was seen.

What this supports:

- H1, the timing race, is the most likely cause. A first run of the suite is the slowest (cold
  browser, cold OS cache, other work on the PC). If rendering is held up by more than about 290 ms
  after mouse up, the log is read before the announcement arrives, and the check fails even though
  the app announces correctly a moment later. Both recorded failures were first runs.
- H2 (the two announcements merging, which would be a real accessibility bug) was not seen in 16
  runs, but it can't be ruled out under load, because the two can arrive within 15 ms.
- H3 (the rectangle sampled only once at the end of the drag) and H4 (the timecode) are not
  excluded either: the one-time sample of `.tl-box` is also timing-sensitive.

So the cause is narrowed but not proven. The plan therefore records first and fixes second.

### Proposed fix, in two steps

Step 1 (diagnostic only, no change to what passes): make the check record each of its four parts
separately in the suite's results (`notes.box.parts`: rect, sel, tc_same, announced, plus the
announcement log with times). The pass condition stays exactly the same expression. The next time
it fails, the results file says which part, and whether the announcement arrived later.

Step 2 (only for the part step 1 proves, each needing the owner's approval):

- If the announcement was late (H1): replace the fixed 500 ms sleep with a bounded wait for the
  announcement, up to 3 s, then the same assertion. This is not a retry: the drag is done once,
  and the check still requires the same exact text in the log. It only stops treating "late" as
  "missing". Owner decision E-2: whether announcement latency should instead become its own
  explicit limit (for example, announced within 1 s of mouse up), so slowness is still caught.
- If the two announcements merged (H2): that is a real app bug, not a test problem. It would be
  reported as such, and any app change would be a separate decision, outside this test-only plan.
- If the rectangle was missed (H3): record whether `.tl-box` ever appeared during the drag (a
  MutationObserver flag set while dragging), instead of one sample at the end. The requirement
  (the rectangle is shown during the drag) is unchanged.
- If the timecode changed (H4): that is a real behaviour bug (a box drag must not move the
  playhead) and is reported as such.

### Tests for the fix

- Step 1: the suite passes 53/53 with the extra notes, and the notes show all four parts true.
  A scratch copy that forces each part false must show that part false in the notes and fail the check.
- Step 2 (H1): a scratch copy that delays the announcement by 800 ms must still pass with the
  bounded wait, and one that never announces must still fail.
- Run the suite under load (for example, during a full pytest run) 10 times, and on an idle PC 5 times.

## E3. Model-folder leak in `test_asr_multilingual.py`

### Diagnosis (done, read-only)

- The module fixture `real` (lines 99-107) calls `ev.use_real_models()`, which sets
  `models.models_dir` to the real `~/.aikinz/models` for the rest of the process
  (`tests/asr_eval.py`, lines 71-72).
- `ev.transcribe()` (asr_eval.py line 260) calls it again, and this file calls `ev.transcribe`
  at lines 196, 197, 242, 259 and 291.
- Nothing puts the old value back, so every test file that runs after it in the same pytest process
  sees the real model folder. In the full run on 2026-12-17 this caused 22 failures and 1 error,
  and a YuNet copy step deleted the owner's real YuNet model (restored later from a hash-checked copy).
- The stand-alone scripts that also call it (`calibrate_video_analysis`, `perf_transcribe`,
  `perf_video_analysis`, `asr_eval` main) run in their own process, so they don't leak.
- The M8 closeout already avoids this by running the speech files in their own pytest processes
  (checklist commit `5620880`). This plan removes the leak itself.

### Proposed fix (test-only)

Add one autouse, module-scoped fixture to `test_asr_multilingual.py` that saves
`models.models_dir` before the module's first test and restores it after its last one, using
`pytest.MonkeyPatch.context()`. Because it is module-scoped and autouse, it also covers the
`ev.transcribe()` calls. No assertion, threshold, model choice or skip changes.

`test_asr_real.py` was checked and does not leak: its `use_real_models` fixture uses the
function-scoped `monkeypatch`, which pytest undoes after each test, and it doesn't call `asr_eval`.
It is left unchanged.

### Tests for the fix

- A new test file that runs after the ASR files in one process and asserts `models.models_dir`
  is the test's temporary folder, not `~/.aikinz/models`. It must fail without the fixture.
- The full pytest suite in ONE process with `AIKINZ_TEST_ASR=whisper_base`, with the real model
  folder fingerprinted by SHA-256 before and after: 0 leak failures, and no model file changed.
  (Before the fix this run must not be repeated against the real folder; the check runs only
  after the fixture is in.)
- Same pass and skip counts as the three-part run, so nothing was hidden.

## What this plan does not do

- No change to `tests/e2e/m8_perf.py` or the P2_max limit (handled as a known open issue, `c2932ba`).
- No change to the Chinese noisy ASR case (known open failure, `12295d6`).
- No change to `zoom_stops_at_limit` or the Quick Preview loop-seam race; they stay on the known-flaky list.
- No app code changes. If E2 turns out to be H2 or H4, that is reported as an app bug and planned separately.
- The M8 checklist's known-flaky list is not edited before M8 acceptance.

## Owner decisions

- E-1: for E1, both changes (cancel the leftover job, and narrow `drain` to image-edit jobs), or only one.
- E-2: for E2 under H1, a plain bounded wait (up to 3 s), or a bounded wait plus an explicit
  announcement-latency limit (for example 1 s).
- E-3: whether E2 step 1 (recording the four parts) may go in first, on its own, before step 2.

## Order of work, once approved

1. E3 fixture and its test (stops the model-folder risk for good).
2. E1 changes and the order test.
3. E2 step 1, then wait for a failure or a load run to show the cause, then step 2 for that cause only.
4. One full pytest run in a single process (model folder fingerprinted) and the browser suites; report before any merge.
