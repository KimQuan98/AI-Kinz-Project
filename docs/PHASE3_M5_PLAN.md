# Phase 3 / M5: AI-assisted editing — implementation plan and test strategy

Status: **for review, nothing implemented.** Builds on M4 (accepted at `dfa0baf`). Follows `PHASE3_PLAN.md` §7 and the M5 row in §10, including the additions approved after M3.

"AI-assisted" means rules over **measured** M4 findings. Every operation states its reason and the measurement behind it. The scoring is heuristic, not content understanding. There is no language model and no generative video.

---

## 1. What M5 builds on (audited)

| Existing piece | Where | How M5 uses it |
|---|---|---|
| Timeline schema v1 with `markers`, audio track `role` (`dialogue` / `music` / `effects` / `other`), `link` ids | `studio_api/video/timeline.py` | A plan's result is a normal timeline and passes `validate_timeline` unchanged. No schema change is needed. |
| Revisions with pinned reason `plan` ("Auto Edit applied" in the history), restore endpoint, 409 conflict, `_check_media_in_tx` | `sequences.py`, `video_api.py` | Applying = one save with reason `plan`. Undo = the existing restore of the previous revision. |
| M4 analysis per media (silence, speech/sound, black, frozen, dead air, scenes) in source seconds | `video_analyses` | The planners' input. |
| Light lane, data-only jobs, `on_commit` with re-checks under the write lock | `jobs/runner.py`, `video/analyze.py` | The pattern for the new `video.plan` job. |
| TS edit commands, Quick Preview, filmstrip (80-tile cap), clip marks | `frontend/src/features/video/` | Review UI, preview of the result, virtualisation. |
| Auto Edit tab, currently "Auto Edit is not built yet" | `VideoStudioPage.tsx` | Becomes live. |
| YuNet face model (Model Center, pinned) | `models.py` | Optional face-centred 9:16 reframing (decision R2). |

---

## 2. CutPlan (`studio_api/video/cutplan.py`, pure)

### 2.1 Schema v1 (closed and allow-listed, like Phase 2's `EditPlan`)

```json
{"version": 1, "goal": "remove_silences", "sequence_id": "<32 hex>", "base_revision": 41,
 "params": {"min_silence_s": 1.0, "padding_s": 0.2, "source": "silence"},
 "ops": [
  {"id": "o_1", "op": "remove_range", "start_us": 12000000, "end_us": 13450000,
   "tracks": ["t_v1", "t_a1"], "reason": "1.45 s silence below −30 dB (M4: 11.80–13.65 s in interview.mp4, padded 0.2 s)",
   "evidence": {"finding": "silence", "media_id": "<32 hex>", "source_range_s": [11.8, 13.65]}, "enabled": true},
  {"id": "o_2", "op": "add_marker", "at_us": 61000000, "label": "Scene change (score 24.9)", "enabled": true}
 ]}
```

| Op | Fields | Effect |
|---|---|---|
| `remove_range` | `start_us`, `end_us`, `tracks` | Removes the sequence range on the listed tracks and ripples later material left on exactly those tracks (§2.3). |
| `keep_only_ranges` | `ranges` (sorted, non-overlapping), `tracks` | Keeps only these ranges and closes the gaps. Used by short-form suggestions on a **new** sequence. |
| `split_at` | `at_us`, `tracks` | Splits clips at a point (scene cuts, optional). |
| `add_marker` | `at_us`, `label` | Adds a timeline marker. |
| `set_gain` | `item`, `gain_db` (−60…+24) | Sets one clip's gain. |
| `add_transition` | `item`, `type` (the schema's transition list), `duration_us` | Sets one clip's `transition_in`. |

**Validator rules:**
- Closed objects: unknown fields and ops are rejected.
- `version` must be 1. Ids are unique and match `^o_[0-9a-z]{1,24}$`.
- Integers are µs inside `0…sequence duration`, with `start < end`. Each op that cuts has a minimum length of 1 frame.
- `reason` and `label` are plain text with length limits; control characters are rejected. They are never interpreted.
- At most 2,000 ops. Total plan JSON ≤ 1 MB.
- Track and item ids must exist in the **base revision**. `evidence.media_id` must be media in that sequence, owned by the caller, in its project and not purged.
- Strings are never paths, commands or filter syntax. A future language-model planner could only produce this JSON, which goes through the same validator (§7 of the plan).

**Scope note:** planners in M5 emit `remove_range`, `keep_only_ranges`, `split_at` and `add_marker`. `set_gain` and `add_transition` are validated and applied (tested) but **no M5 goal emits them**. Manual transition editing remains M7 (decision R3).

### 2.2 One applier, on the server

`apply_plan(timeline, plan, enabled_ids) → (new timeline, summary)` is a pure Python function. Its result goes through `validate_timeline`.
- The browser does **not** reimplement it. The review UI asks the server for the result: `POST /plans/<id>/preview` with the enabled op ids returns the resulting document without saving it.
- This avoids a second implementation that could drift (M3 kept TS commands and checked them against Python fixtures; here a single implementation is simpler and safer).
- Results are frame-exact: every cut position is snapped to the sequence frame grid with the same half-even rule as `timebase.py` and `commands.ts`.

### 2.3 Which tracks ripple (approved addition)

`remove_range` lists its tracks explicitly. The planner's default, shown in the review panel and stored in the op:
- **Ripple:** all video tracks, all audio tracks with role `dialogue`, `effects` or `other`, and caption tracks (their cues).
- **Music** (`role: music`) is **not** rippled unless the user ticks "Also cut music". The music then keeps playing continuously under the shortened edit.
- **Markers** after the range move left with the rippled tracks.
- **Linked pairs** must be cut together: a link spanning a rippled and a non-rippled track is rejected ("would put picture and sound out of sync").
- **Locked tracks** are never changed. If a locked track would need to ripple for sync, that op is refused with the reason "track is locked" rather than silently skipped.

The validator enforces the link and lock rules for hand-written plans too.

---

## 3. Goals (planners, `studio_api/video/planner.py`, pure over findings)

All findings are in **source** seconds. Each clip maps them to sequence time through its `in_us`, `out_us` and `speed`; only the part inside the clip counts. Pieces of one source range under several clips become separate ops.

1. **Remove silences.**
   - **Sources:**
     - `silence`: M4 `silencedetect`, −30 dB, ≥ 0.5 s
     - `pauses`: gaps between Silero speech ranges, offered only when Silero is installed. It is labelled "pauses between speech", never "silence".
   - **Parameters (user-adjustable):**
     - minimum length: default 1.0 s, 0.3–10 s
     - padding kept on each side: default 0.2 s, 0–1 s
   - Ranges shorter than the minimum after padding are skipped, and the panel counts them ("7 shorter pauses kept").
   - Each op's reason gives the length, the level threshold and the source range.
2. **Remove dead air at the start and end.**
   - Leading and trailing sequence ranges where the picture is black or frozen **and** the sound is silent. This is M4's dead-air rule, measured per clip and mapped.
   - Edge silences also count when there is no picture. Each edge becomes one `remove_range`.
3. **Scene markers:** M4's confirmed cuts → `add_marker` (label with the score), and optionally `split_at` (off by default).
4. **Short-form clip suggestions** (heuristic scoring, labelled as such).
   - **Windows:** 15–60 s windows, user-adjustable, default 30 s, on a 1 s grid along the sequence.
   - **Score:** a weighted sum of per-window measures, each normalised to 0–1 within the sequence:

     | Measure | Weight | Notes |
     |---|---|---|
     | Speech density | 0.5 | Silero speech share, or the energy sound share, labelled as such |
     | Loudness energy | 0.3 | Mean short-term level relative to the sequence median |
     | Scene-change rate | 0.2 | |

     Windows that are mostly dead air score zero.
   - The panel shows the breakdown, for example "speech 82% · level +3 dB · 2 scene changes".
   - **Boundaries:** M6 adds sentence boundaries once a transcript exists. Until then, window edges snap to the nearest pause between speech (or silence) within ±2 s, and that is stated.
   - **Output:** the top N (default 3) non-overlapping windows. Each can be created as a **new sequence** (`keep_only_ranges` applied to a copy of the source timeline). The source sequence is never modified, and a test checks that its revision is unchanged.
   - **New sequence name:** "<source> – clip 1 (0:42–1:20)". Aspect: "keep", or "9:16" (decision R2).
   - **Analysis addition:** the loudness measure needs a per-second level series, so M5 adds one to the stored analysis result: rounded dB per second, about 15 KB per hour. This raises `ANALYZER_VERSION` to 5, so files are analysed again on first use (decision R4).

---

## 4. Job, storage and API

### 4.1 `video.plan` job (light lane, data-only)

- **Input:** sequence id, base revision, goal and parameters.
- **Missing analysis:** the API first checks that every media item in the sequence has a current-version analysis. If any is missing it answers **409 `needs_analysis`** with the list. The UI then queues those analyses (the existing deduplicated M4 endpoint) and re-requests the plan automatically, so there are no nested jobs.
- **Re-checks:** at job start, and again in `on_commit` under the write lock:
  - owner
  - sequence in the same project and not deleted
  - every referenced media item live, owned, in the project and not purged
  - the sequence revision still equal to `base_revision`
- **Commit:** if the revision moved, the plan is stored with status `stale` ("The sequence changed while planning; plan again"). If the job was cancelled or the sequence deleted, nothing is stored.
- **Migration `0005_cut_plans.sql` (additive):**

  ```
  cut_plans(id, owner_user_id, project_id, sequence_id, base_revision, goal, params_json, plan_json,
            status [proposed | applied | discarded | stale], applied_revision, created_at)
  ```

  Purging a referenced media item or deleting the sequence deletes its plans (`media_delete.py`, as for analyses).

### 4.2 Endpoints (login, CSRF, same Origin, owner and project checks, 404 for anything not the caller's)

| Endpoint | What it does |
|---|---|
| `POST /sequences/<sid>/plans` `{goal, params, base_revision}` | 202 with the job, 409 `needs_analysis`, or 409 conflict when `base_revision` is not current |
| `GET /sequences/<sid>/plans` | Latest plans with status, and the running job |
| `GET /plans/<pid>` | The plan |
| `POST /plans/<pid>/preview` `{enabled}` | The resulting timeline and a summary (removed duration, op counts). No write. |
| `POST /plans/<pid>/apply` `{enabled, base_revision, confirm: true}` | One `BEGIN IMMEDIATE` transaction:<br>1. Re-check owner, project and media (`_check_media_in_tx`).<br>2. Require plan status `proposed` and `base_revision == plan.base_revision == stored revision`; otherwise 409.<br>3. Validate the plan and apply the enabled ops.<br>4. Run `validate_timeline` on the result.<br>5. Save with reason `plan`, label for example "Remove silences: 12 cuts, −0:38".<br>6. Mark the plan `applied`.<br>A second apply is refused. |
| `POST /plans/<pid>/discard` | Marks the plan `discarded` |
| `POST /plans/<pid>/sequences` `{suggestions:[…], aspect}` | Creates new sequences for chosen short-form suggestions (reason `create`). The source sequence is untouched. |

Original media files are never opened for writing. Plans and new revisions are database rows only.

---

## 5. Review and approval UI (Auto Edit tab)

1. Pick a goal and its parameters, then press **Plan**. Analyses are queued first if needed, with progress from the owner-only job events.
2. **The plan on the timeline:**
   - Each removed range is shaded across the tracks it ripples, with music shown as unaffected.
   - Markers and splits appear as ticks.
   - Hovering or selecting an op highlights its range.
3. **Op list:**
   - each op with its toggle, its reason, the measured evidence and a time chip that seeks
   - "All / none"
   - running totals ("12 of 14 cuts, removes 0:38")
4. **Show result:** the timeline and Quick Preview switch, read-only, to the server-computed preview. Quick Preview plays the edited result, gap-free at cuts (§6.2). **Back to plan** returns.
5. **Apply** needs an explicit click and a confirmation that names what will change. The result is a new revision, shown in the history as "Auto Edit applied".
   - **Undo** right after applying, or **Restore** from the history, returns to the previous revision.
6. **Short-form:** a list of suggestions with score breakdowns and time chips. Previewing one plays that window. **Create as new sequence** opens it in the sequence list.
7. Everything is worded as measured and heuristic. For example: "Suggested by speech density, loudness and scene changes; not by understanding what is said."

---

## 6. Approved additions

### 6.1 Horizontal timeline virtualisation

- **Rendering:** only items overlapping the visible time range plus an overscan (one viewport each side) are rendered. The same applies to marks, markers, plan shading and ruler ticks. The scroll extent stays the full sequence length.
- **Filmstrips:** tiles are computed only for the visible part of each clip, so the existing 80-tile cap now bounds the tiles per **visible** slice.
  - Today, a clip wider than 80 tiles goes blank after the 80th tile. With virtualisation the visible part is always tiled.
  - The cap stays as a safety bound.
- Pure helpers `visibleItems` and `filmstripTiles` with unit tests.
- **Measurement:** a long many-clip sequence (4 h, 2,000 clips), generated through the API:
  - scroll and Ctrl+wheel zoom are scripted in Edge
  - frame times come from `requestAnimationFrame` deltas (p50, p95, max) and the DOM node count
  - recorded **before** (the M3 code) and **after**
  - the 4-hour, 2,000-clip performance release gate stays in M8; M5 provides the measurement method and first numbers

### 6.2 Gap-free Quick Preview at cuts (two players swapped)

- **Mechanism:** two `<video>` elements, A and B. A pure scheduler (`nextCut(doc, t)`, unit-tested) finds the next picture change. About 1.5 s before it, the idle element loads that clip's preview copy and seeks to its in point while paused. At the cut it becomes visible and plays, and the other becomes idle. A seek within the same file uses the idle element too.
- **Audio:** stays on the existing Web Audio graph, one element per audible clip.
- **Measurement:** in Edge, `requestVideoFrameCallback` timestamps around each cut give the longest gap between presented frames at cuts, before and after.
  - target: ≤ 2 frame intervals (≈ 67 ms at 30 fps)
  - the measured numbers are reported as they are, even if headless decoding differs

---

## 7. Test strategy

**Python (pytest):**
- **CutPlan validator abuse, ≥ 60 cases:**
  - structure: unknown op or field, wrong types, bool-as-int, NaN/∞ and huge integers, version ≠ 1, duplicate op ids
  - ranges and limits: `start ≥ end`, sub-frame ranges, ranges past the sequence end or negative, too many ops or oversized JSON, unsorted or overlapping `keep_only_ranges`, out-of-range gain, unknown transition type, transition longer than the clip
  - references: unknown or caption-only tracks for cuts, unknown item ids, `evidence.media_id` belonging to another user / another project / purged / not in the sequence
  - track rules: music in `tracks` without the flag, links split across rippled and non-rippled tracks, locked tracks
  - text: reason or label with control characters or over the limit; path, shell and filter-like strings that stay inert text
- **Applier fixtures** (`tests/fixtures/cutplan/*.json`: timeline + plan + enabled ids → expected timeline), checking:
  - exact µs on the frame grid at 30 and 29.97 fps
  - a range inside one clip (split and close up)
  - ranges across clip boundaries and several tracks
  - linked pairs stay linked with new link ids per piece
  - music untouched (or cut when asked)
  - markers and caption cues shifted
  - speed ≠ 1
  - disabled ops ignored
  - every result passes `validate_timeline`
- **Planners on M4's generated clips:**
  - `long_silence`: exactly the 8–11.5 s pause, minus padding, removed; shorter pauses kept
  - `dead_air` at the start and end
  - `scenes`: markers at 5, 10 and 15 s
  - short-form windows on a 3-minute synthetic edit with known dense and empty parts: the dense part ranks first and dead air scores zero
  - mapping through in points and speed on multi-clip sequences
- **"Removes exactly the detected ranges", checked on the output** (decision R1):
  - apply the silence plan
  - make a **test-only reference cut** of the applied timeline with FFmpeg (trim and concat of the kept source ranges; not the M7 renderer)
  - re-analyse it with the M4 analyser: no silence ≥ the minimum remains, the duration equals the timeline duration within 1 frame, and the kept speech is intact (the Silero speech share rises)
- **Job:** light lane; re-checks at start and on commit (revision moved → `stale`; purge or sequence delete → nothing stored); cancel; dedup per sequence and goal.
- **API and security:**
  - another user gets 404 on every plan route and the plan job
  - anonymous is refused; CSRF and Origin are required
  - plans from another project, a stale `base_revision` (409), a double apply, or apply without `confirm` are refused
  - the source sequence revision is unchanged after creating suggestions
  - the apply revision is pinned with reason `plan`; undo and restore return the exact previous document
  - original media files are byte-identical before and after (hash check)

**Frontend (vitest):** `visibleItems` and `filmstripTiles` (window math, overscan, the cap on the visible slice), `nextCut` and the A/B scheduling, plan-shading geometry (ranges → px per track, music excluded), and the op toggles' running totals.

**Browser (Edge, `tests/e2e/phase3_m5_flow.py`, port 5066, real worker):**
1. Upload a clip with silences and dead air, then analyse.
2. Remove silences: shaded ranges and reasons appear; switch one op off.
3. Show result: Quick Preview plays the shorter edit; measured duration and audio meters are recorded.
4. Apply: a new "Auto Edit applied" revision; then Undo and Restore.
5. Dead-air trim and scene markers.
6. Short-form: two suggestions become new sequences, and the source revision is unchanged.
7. Another user gets 404. 0 console errors. Screenshots.

**Measurements** (`tests/e2e/m5_timeline_perf.py`): virtualisation frame times and gap-at-cut, before and after.

**Regression:** full pytest (with and without Silero), vitest, tsc, oxlint, build, both 21-clip calibrations (re-run because of R4), and every earlier browser test (M1–M4, M3 closeout, Phase 1/2, upload, delete).

---

## 8. Decisions for review

| # | Question | Recommendation |
|---|---|---|
| **R1** | §10 says the silence plan is "checked by re-analysing the render", but the renderer is M7. | A **test-only reference cut** (FFmpeg trim and concat of the kept ranges) is re-analysed in M5. It is labelled as a test helper, not a product renderer. The check on the real render becomes part of M7's render tests. |
| **R2** | §7 allows 9:16 suggestions "with face-centred reframing". | Implement a **static** face-centred position per clip. YuNet runs on sampled preview-copy frames and gives the median face centre, stored as the clip's `fit: cover` plus `transform.x`. Quick Preview shows it, since it already applies `fit` and can apply the x offset via `object-position`. There is no tracking (that is §11, not in Phase 3). Without the YuNet model it stays centred and says so. Alternative: defer 9:16 to M7 with the transform controls. |
| **R3** | `set_gain` and `add_transition` are in the op list, but no M5 goal needs them. | Validate, apply and test them, but don't emit them. Manual transition editing stays M7. |
| **R4** | Short-form loudness needs a per-second level series. | Add it to the analysis result (about 15 KB per hour) and raise `ANALYZER_VERSION` to 5, so files are analysed again on first use. |
| **R5** | Where the plan is applied. | One server-side Python applier. The client previews through `/preview` with no second implementation. |
| **R6** | Silence source. | M4 `silencedetect` by default. "Pauses between speech" from Silero is offered only when it is installed. |

## 9. Not in M5

These stay labelled "not implemented":
- transcript-based boundaries (M6)
- transition and effect editing UI (M7)
- rendering (M7)
- motion-tracked reframing, keyframes and speed ramps (§11)
- generative video and AI B-roll (§11)
- language-model planning (§7: future, and only through this validator)

## 10. Order of work

1. CutPlan validator, applier, fixtures and abuse tests.
2. Planners, the analysis per-second series (R4) and the reference-cut check (R1).
3. Migration 0005, the `video.plan` job and the API, with security tests.
4. The Auto Edit UI: plan shading, op toggles, server preview, apply, undo/restore.
5. Short-form suggestions → new sequences (+ R2).
6. Virtualisation with before/after measurement.
7. Two-player gap-free preview with before/after measurement.
8. Browser E2E, full regression, report.
9. One closeout commit.
