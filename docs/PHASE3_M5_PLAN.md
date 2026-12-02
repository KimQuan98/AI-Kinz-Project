# Phase 3 / M5: AI-assisted editing — implementation plan and test strategy

Status: **revision 3, approved (`34da156`); implemented in the M5 closeout.** The deviations found during implementation are listed in `PHASE3_REPORT.md` → M5.
- Revision 1 (`11a4135`) was approved in direction. R1, R3, R4, R5 and R6 were accepted with clarifications, and R2 as static reframing only.
- Revision 2 (`b190a1a`) answered review items 1–9. This revision answers the five final clarifications (preflight, no measurable audio, music and duration, multi-track scoring, transitions). Both change logs are at the end.
- It builds on M4 (accepted at `dfa0baf`) and follows `PHASE3_PLAN.md` §7 and the M5 row in §10, including the additions approved after M3.

"AI-assisted" means rules over **measured** M4 findings (and, where stated, an extra measurement pass with the same FFmpeg filter). Every operation states its reason and the measurement behind it. The scoring is heuristic, not content understanding. There is no language model and no generative video.

---

## 1. What M5 builds on (audited)

| Existing piece | Where | How M5 uses it |
|---|---|---|
| Timeline schema v1: `markers`, audio track `role` (`dialogue` / `music` / `effects` / `other`), `link` ids, caption cues of 0.2–20 s | `studio_api/video/timeline.py` | Every plan result is a normal timeline and passes `validate_timeline` unchanged. No schema change. |
| Frame maths: `frame_of` (halves round **up**), `time_of` (ceil), `item_length_us` (Python `round`, the existing length rule) | `studio_api/video/timebase.py`, mirrored in `commands.ts` | The applier uses these helpers only (§2.4). |
| Revisions with pinned reason `plan` ("Auto Edit applied"), restore, 409, `_check_media_in_tx` | `sequences.py`, `video_api.py` | Apply = one save with reason `plan`. Undo = restore of the previous revision. |
| M4 analysis per media, in source seconds: silences (−30 dB, ≥ 0.5 s), speech or sound ranges, black, frozen, dead air, scene cuts | `video_analyses` | The planners' input. |
| Light lane, data-only jobs, `on_commit` with re-checks under the write lock, tracked FFmpeg | `jobs/runner.py`, `video/analyze.py` | The pattern for `video.plan`. |
| TS edit commands, Quick Preview (applies clip `fit`; transforms not drawn), filmstrip (80-tile cap), clip marks | `frontend/src/features/video/` | Review UI, result preview, virtualisation. |
| Auto Edit tab, currently "Auto Edit is not built yet" | `VideoStudioPage.tsx` | Becomes live. |
| YuNet face model (Model Center, pinned) | `models.py` | Static portrait framing (§3.4). |

---

## 2. CutPlan (`studio_api/video/cutplan.py`, pure)

### 2.1 Schema v1 (closed and allow-listed)

```json
{"version": 1, "goal": "remove_silences", "sequence_id": "<32 hex>", "base_revision": 41,
 "params": {"source": "silence", "threshold_db": -30, "min_pause_s": 1.0, "padding_s": 0.2},
 "ripple_tracks": ["t_v1", "t_a1", "t_c1"],
 "ops": [
  {"id": "o_1", "op": "remove_range", "start_us": 12000000, "end_us": 13450000,
   "reason": "Pause of 1.85 s below −30 dB on every dialogue track; 0.2 s kept each side",
   "evidence": [{"media_id": "<32 hex>", "track": "t_a1", "source_range_s": [11.8, 13.65], "measure": "silencedetect −30 dB"}],
   "enabled": true},
  {"id": "o_2", "op": "add_marker", "at_us": 61000000, "label": "Scene change (score 24.9)",
   "evidence": [{"media_id": "<32 hex>", "track": "t_v1", "source_range_s": [61.0, 61.0], "measure": "scdet 24.9, confirmed"}],
   "enabled": true}
 ]}
```

| Op | Fields | Effect |
|---|---|---|
| `remove_range` | `start_us`, `end_us` | Removes the range on the plan's **`ripple_tracks`** and closes the gap on those tracks (§2.3, §2.4). |
| `keep_only_ranges` | `ranges` | Used only to build a **new** sequence: keeps these ranges on **every** track and concatenates them (§2.5). Not allowed together with other ops. |
| `split_at` | `at_us` | Splits clips on the `ripple_tracks` at that point. |
| `add_marker` | `at_us`, `label` | Adds a sequence marker. |
| `set_gain` | `item`, `gain_db` (−60…+24) | Sets a clip's gain (on every piece if cuts split it). |
| `add_transition` | `item`, `type`, `duration_us` | Sets a clip's `transition_in` (on its first piece). |

**One track list, at plan level.** `ripple_tracks` is the **sole authority** for which tracks a plan cuts, splits or shifts. There is no per-op track list and no separate music flag.
- The default list, which the planner builds and the panel shows, contains every video track, every audio track whose role is not `music`, and every caption track.
- **"Also cut music"** in the panel adds the music tracks' ids to this list. A test checks that the default plan never lists a music track.

**Validator rules:**
- **Structure:**
  - closed objects; unknown fields or ops rejected
  - `version` = 1; op ids unique and matching `^o_[0-9a-z]{1,24}$`; `enabled` is a boolean
- **Times:**
  - integer µs inside `0 … base duration`; `start < end`; every cut range ≥ 1 frame
  - `remove_range` ranges must not **overlap** each other (adjacent ranges are allowed and merged, §2.4)
  - `keep_only_ranges.ranges`: sorted, non-overlapping, each 1 frame–4 h
- **`ripple_tracks`:**
  - existing track ids of the base revision, no duplicates
  - must contain at least one **video or audio** track; a list of only caption tracks is invalid
  - must not include a **locked** track: such a plan is refused with "track X is locked", never silently narrowed
  - **links:** if an item on a listed track is linked to an item on an unlisted track, the plan is rejected ("would put picture and sound out of sync")
- **Item ids** (`set_gain`, `add_transition`) must exist in the base revision.
- **`evidence`** is a list of 1–64 entries. Each `media_id` must be in the sequence, owned by the caller, in its project and not purged; each `track` must exist.
- **Text:** `reason`, `label` and `measure` are plain text (≤ 300 / 80 / 120 characters), with control characters rejected. They are never interpreted as paths, commands or filters.
- **Size limits:** at most 2,000 ops; plan JSON ≤ 1 MB.
- **Future LLM planner:** it could only produce this JSON, through the same validator.

**Ops emitted in M5:** the planners emit `remove_range`, `keep_only_ranges`, `split_at` and `add_marker`. `set_gain` and `add_transition` are validated, applied and tested but not emitted (R3). Transition editing stays M7.

### 2.2 One applier, on the server (R5)

`apply_plan(base_timeline, plan, enabled_ids) → (timeline, report)` is pure. Its result passes `validate_timeline`.
- `POST …/preview` and `POST …/apply` call **the same function** with the same arguments.
- The server rejects unknown or duplicate ids in `enabled` (422) and an empty `enabled` set (422, "nothing to apply").
- The `report` lists what was done and what was dropped, and why (for example "split at 0:42.0 dropped: inside a removed range").

### 2.3 Which tracks ripple, and what happens to markers and captions

- **On every `ripple_tracks` track,** material inside a removed range goes and later material moves left by the removed length.
- **Tracks not listed** (music by default) are untouched: their clips keep their times and lengths. Nothing is trimmed or moved to make the sequence look shorter.
- **Sequence duration:** the validator's rule is unchanged: duration = the latest end across all tracks and cues. So if music is not listed and still runs to its original end, **the sequence keeps that length**.
  - The rippled tracks end earlier, and the rest is an **audio-only tail** (music over no picture or dialogue).
  - The report gives, before → after: the rippled tracks' end, the sequence duration and the audio-only tail. For example: "Picture and dialogue 1:00 → 0:50; sequence stays 1:00 because the music runs on; 0:10 of music after the picture ends."
  - The panel shows this text and shades the tail on the timeline. It never says the sequence got shorter when it did not.
  - With **"Also cut music"**, the music clips are cut by the same ranges, and the duration shrinks accordingly.
- **Markers** are sequence-level and follow the ripple mapping (§2.4):
  - a marker after a removed range moves left
  - a marker **inside** a removed range (start ≤ at < end) moves to the cut point and keeps its label; the report says so
  - after mapping, markers at the same time are kept; the timeline allows that
- **Caption cues** on listed caption tracks are **remapped by the applier** (caption tracks take part through `ripple_tracks`, the one representation):
  - a cue entirely inside a removed range is deleted
  - a cue crossing one edge is trimmed to its remaining part
  - a cue spanning a whole removed range stays one cue, shortened by the removed length; it is not split, so the text stays one caption
  - a cue left shorter than the timeline minimum (0.2 s) is deleted
  - every deletion and trim is listed in the report
  - cues still follow the validator's rules: sorted, no overlap, 0.2–20 s
  - caption tracks the user removes from `ripple_tracks` are untouched
- **Partly covered clips** are split at the range edges. The pieces keep source continuity (`in_us` and `out_us` adjusted through `speed`).
- **Linked pairs** stay linked: each surviving piece pair gets a fresh shared link id. The link rule in §2.1 guarantees that both members are on listed tracks.

### 2.4 Simultaneous operations: one mapping in base coordinates

All op times are in the **base revision's** coordinates. Earlier cuts never move later ops.
1. **Merge:** collect the enabled `remove_range` ops and snap each edge to the frame grid with `timebase.frame_of` / `time_of`. That is round-half-**up**, the existing convention; no second rule is introduced. Merge adjacent ranges; overlapping ones were already rejected by the validator. The result is a sorted, disjoint list R.
2. **Mapping** `m(t)` = t − (total length of R before t), for t outside R. For t inside a range [a, b), `m(t)` = `m(a)`, the cut point.
3. **Clip pieces:** each clip on a listed track is cut against R in one pass. Each surviving piece gets `start = m(piece start)`, with `in_us`, `out_us` and lengths through `timebase.item_length_us`, the existing length rule.
4. **`split_at`:** mapped through `m`. A split inside R, or exactly on a range edge, is dropped and reported, because the cut already makes a boundary there.
5. **`add_marker` and existing markers:** mapped through `m` (inside R → the cut point).
6. **`set_gain` and `add_transition`:** applied to the referenced item's surviving pieces. Gain goes on all pieces; the transition goes on the first piece, and is clamped by the timeline's transition rules or dropped and reported. If the item was removed entirely, the op is dropped and reported.
7. **Order:** toggling ops only changes R and the set of markers and splits. The result does not depend on op order.

### 2.4a Existing transitions (`transition_in`)

A clip's `transition_in` belongs to its **boundary**: the time b where the previous clip on the same track ends and this one starts. It uses `left` frames before b and `right` frames after b (`split_transition`). After the cut, the applier keeps a transition only if **all** of these hold. Otherwise it drops it and reports the reason in the preview and apply report.
1. **The boundary survives:** b is not inside or on the edge of a removed range (or, for `keep_only_ranges`, outside the kept ranges or on a range join), and the pieces on both sides of b still exist. If the previous clip was removed entirely → dropped: "the clip before it was removed".
2. **No cut passes through it:** no removed range intersects the transition's span [b − left, b + right). If one does → dropped: "a removed range cuts through the transition". For `keep_only_ranges`, a kept range that starts or ends inside the span → dropped: "the clip range starts or ends inside the transition".
3. **It still fits:** after mapping, the existing validator rules hold. The neighbours touch, `left` ≤ the previous piece's length, `right` ≤ this piece's length, and the two transitions on a clip's ends fit together. These are checked with the same `timebase` helpers. If not → dropped: "the clip is now too short for the transition".

**Other rules:**
- **New boundaries** created by a cut, where pieces are brought together, are **hard cuts**: a plan never invents a transition (R3).
- **Split items:** the transition stays on the **first** piece only.
- **Validation:** the result then passes `validate_timeline`, and a test asserts that this never fails because of a transition.

### 2.5 `keep_only_ranges`: short-form extraction into a new sequence

- **Input and output:** the input is a copy of the source timeline. The output is a **new** sequence; the source sequence and its revision are never written, and a test asserts it.
- **Tracks:** every track takes part, including music and captions. `ripple_tracks` is ignored for this op, and the validator rejects plans that mix this op with others.
- **Mapping:** the kept ranges K = [k₁, k₂, …] (frame-snapped) are concatenated. `n(t)` = (length of the kept ranges before t's range) + (t − start of t's range).
  - Clips are trimmed to K and placed at `n(…)`, with `in_us` advanced by the trimmed amount × speed. So the new sequence starts at 0 with the audio and picture that were at k₁ in the source: no original-time offset.
  - Links get fresh ids per piece pair. Cues are mapped with the §2.3 rules, and so are markers inside K; markers outside K are dropped.
  - Track settings (name, role, gain, mute, duck, style) are copied.
- **Duration and empty tracks:** the duration is the sum of the kept lengths. Tracks that end up empty are kept (with their settings), so the structure matches the source and the user can add to them; the panel notes "Music track is empty in this clip".
- **Evidence:** a suggestion spanning several clips or files carries one evidence entry **per source range**, with media id, track, source range and its measures (§3.3).

---

## 3. Goals (planners, `studio_api/video/planner.py`, pure over measurements)

Findings are in **source** seconds. They are mapped to sequence time through each clip's `in_us`, `out_us` and `speed`; only the part inside the clip counts.

### 3.0 Which media each goal needs analysed (preflight)

"Relevant" clips are decided per goal. Only **video or audio** media are ever sent to M4 analysis: the existing `video.analyze` endpoint accepts only those, and **still images never are**.

| Goal | Relevant clips (analysis required) | Not analysed |
|---|---|---|
| Remove silences | Clips on `ripple_tracks` audio tracks whose role is not `music` | Video tracks, music tracks, images |
| Dead air | Video-media clips on **non-hidden** video tracks, plus the silence goal's audio clips | Images (a still image is visible content, never dead air) |
| Scene markers | Video-media clips on non-hidden video tracks | Images; audio tracks |
| Short-form | Speech/sound and level: non-music audio clips (every audio track, since extraction keeps all tracks). Scene rate and dead air: video-media clips on non-hidden video tracks. | Images (for 9:16 an image item is read directly by YuNet: one frame, no M4 job) |

- **`needs_analysis`** lists only relevant **video or audio** media without a current-version analysis. If a goal has no relevant sources at all, the API answers **422 with a goal-specific code** (`no_measurable_audio`, `no_video_to_analyse`) and a message. It queues no job and makes no plan.
- **Tests:**
  - an image-only V1 with the scene-marker goal → 422 `no_video_to_analyse`, with no M4 job requested
  - an image on V1 plus dialogue on A1 with the dead-air goal → `needs_analysis` lists only the dialogue's media
  - the M4 endpoint is never called with an image id; a spy on `analyze.queue` checks this

### 3.1 Remove silences

**Parameters** (all stored in `params`; ranges enforced by the validator):

| Parameter | Default | Range | Meaning |
|---|---|---|---|
| `source` | `silence` | `silence` / `pauses` | `silence` = FFmpeg `silencedetect` (M4's filter). `pauses` = gaps between Silero speech ranges. It is offered only when Silero is installed and labelled **"pauses between speech"**, never "silence". |
| `threshold_db` | −30 | −60 … −20 dB, 1 dB steps | The `silencedetect` noise level. Not used (greyed out) for `pauses`. |
| `min_pause_s` | 1.0 | **0.5** … 10 s | The minimum length of a **detected** pause, **before** padding. 0.5 s is M4's detection minimum, so no smaller value is offered. |
| `padding_s` | 0.2 | 0 … 1 s, and < `min_pause_s` / 2 | Kept at each side of a pause. **Removed amount** = pause − 2 × padding. |

**Detection pass:**
- **No new pass** when `source = silence`, `threshold_db = −30` and `min_pause_s ≥ 0.5`: M4's stored silences are used, keeping those ≥ `min_pause_s`.
- **Any other threshold:** the `video.plan` job runs **one extra `silencedetect` pass** per media item over the original audio, as a tracked, cancellable FFmpeg process in the job. It uses the same parsing (`analysis.parse_silence`) with `d = 0.5` and the chosen threshold. Its results belong to the plan (keyed by the parameters, §4.1) and are not written into the M4 analysis.
- **`pauses`:** the gaps between M4's stored Silero speech ranges, keeping those ≥ `min_pause_s`.
- **Emitting:** an op is emitted only if the removed amount after padding is ≥ 2 frames. The panel counts the pauses kept because they were too short.

**Safety rule: a cut must be quiet on every affected audio track** (review item 3). Candidates are built at **sequence level**, never from one source alone:
1. For each listed non-music audio track, compute where it is quiet: each clip's quiet source ranges, mapped to sequence time. Quiet means its media's silences, or pauses for `pauses`, under the same parameters. A track's gaps (no clip) are **neutral**: they neither block nor support a cut.
   - A clip whose media has **no current analysis** counts as **not quiet**; the API asks for analysis first (§4.1).
   - Muted clips and tracks still count. They are in the edit and would lose material, so they must be quiet too. This is conservative and stated.
2. A time t is a candidate only if **at least one** relevant audio clip covers t **and** every relevant audio clip covering t is measured quiet there. Times covered by no relevant audio clip are **unmeasured, never silent**: an empty intersection is not evidence of silence, and no silence evidence is ever fabricated for them. Audio on an unlisted track (music by default) does not block a cut, because it is not cut.
3. `min_pause_s` and padding then apply to each intersected range.
4. Ranges blocked or shortened by another track are reported, for example "3 pauses kept: Dialogue 2 has sound there".
5. When "Also cut music" is on, music tracks are cut but not required to be quiet. This is the user's explicit choice, and the panel says so.

**Picture is not checked** for silence removal: a jump cut over visible content is the purpose of this goal. Dead air (§3.2) is different.

**No measurable non-music audio:** if the sequence has no non-music audio track, or no clip on one, the API answers 422 `no_measurable_audio` and makes no plan. The panel says "There is no dialogue or effects audio to measure silence in. Music is not used for this." The same applies when every listed non-music audio track is empty. Tests: a video-only sequence and a music-only sequence → 422, no ops, no evidence.

**Regression fixture:**
- track A1 (dialogue) has a silence at 8.0–11.5 s, and track A2 (dialogue) has speech at 9.0–10.0 s
- the plan must contain only 8.0–9.0 and 10.0–11.5, before min-length and padding
- the A2 speech at 9.0–10.0 must remain in the result
- a second fixture: the same with A2 muted (still blocks)

### 3.2 Remove dead air at the start and end

- **The top visible picture is used, not a lower clip.** At each time, the deciding picture is the clip Quick Preview shows: the top non-hidden video track with a clip there (`pictureAt`). A **lower** clip's black or frozen finding never counts while an upper visible clip covers it.
- **Opacity:** if the top clip's opacity is < 1, the clips below must also be dead for the time to count. This is conservative, because Quick Preview does not composite.
- **Dead time** = (top picture black or frozen, or no picture at all) **and** the §3.1 audio condition holds (with M4's `silence` at −30 dB): at least one relevant audio clip covers the time and every one covering it is quiet.
  - Picture-dead times with **no** relevant audio clip are unmeasured. They are reported ("black at the start, no dialogue audio to confirm silence"), not cut.
  - A video-only or music-only sequence therefore gets no dead-air cuts. Its black or frozen edges are reported, and the 422 rule for silences does not apply here.
- Only the **leading** run from 0 and the **trailing** run to the end become cuts (one `remove_range` each, ≥ 2 frames). Dead air in the middle is reported as a finding, not cut by this goal.
- **Fixture:** V1 has black at 0–3 s, V2 has a visible title at 1–2 s, and the sound is silent at 0–3 s. Only 0–1 s is cut; 1–2 s stays because V2 covers it, and 2–3 s is not leading any more.

### 3.3 Scene markers

M4's confirmed cuts of the **top visible picture** become `add_marker` ops, with labels like "Scene change (score 24.9)". `split_at` at the same points is an option, off by default.

### 3.4 Short-form clip suggestions (heuristic scoring)

- **Parameters:** window length L (15–60 s, default 30 s), number of suggestions N (1–10, default 3) and aspect (`keep` or `9:16`).
- **Candidates:** windows [s, s+L) for every whole second s with s+L ≤ the sequence duration. A sequence shorter than 15 s gets no suggestions, with the reason given.
- **Per-window measures** (on the top visible picture and the listed non-music audio):
  - `speech` = the seconds of Silero speech in the window ÷ L; without Silero, the energy-based sound seconds ÷ L, labelled "sound (energy-based)"
  - `level` = the mean of the per-second levels in the window (R4: per-second dB from the analysis, floored at −60 dBFS)
  - `scenes` = confirmed scene cuts in the window per minute
- **Several audio tracks** (deterministic):
  - **Speech:** the **union** of the speech intervals (or energy-based sound intervals) of every relevant non-music audio clip, mapped to sequence time and frame-snapped. Overlapping tracks count once, so speech ≤ 100% of L.
  - **Engine:** Silero speech is used only if **every** relevant clip has Silero results; otherwise energy-based sound is used for all, labelled. The two are never mixed.
  - **Per-second level:** at each sequence second, the **power sum** of the clips heard then, `10·log10(Σ 10^((lₖ + gainₖ)/10))`. Here lₖ is the clip's media level at the mapped source second and gainₖ its clip + track gain. Muted clips and tracks contribute nothing, because this measures what is heard. A second with no heard clip is −60 dBFS (the floor).
  - **Missing levels:** if any relevant clip lacks the per-second series, the `level` measure is **excluded for the whole sequence** (stated), never filled in. The same goes for `speech` if any relevant clip has no speech or sound ranges.
  - **Order:** clips are processed sorted by (track order, start, id). Scores are compared after rounding to 1e-9, and ties go to the earlier window. The same input always gives the same scores and ranking.
- **Normalisation:** each measure is min–max normalised across **all** candidate windows of this sequence: `(x − min) / (max − min)`.
  - If `max − min` < 1e-9 (the measure is constant) or the measure is missing (for example no audio), it is **excluded** and the remaining weights are renormalised. The panel says "loudness was constant here and not used".
  - If every measure is excluded, there are no suggestions, with the reason given.
- **Score:** `Σ wᵢ·nᵢ / Σ wᵢ` over the used measures, with w = 0.5 speech, 0.3 level, 0.2 scenes, giving 0–1. A window that is **more than 50% dead air** (§3.2's rule, anywhere in the sequence) scores 0.
- **Selection:** greedy. Take the highest-scoring window and remove every window overlapping it, then repeat until N are chosen or none remain. Ties go to the earlier window.
- **Edge snapping** (no transcript until M6):
  - The start moves to the **end** of the nearest pause and the end to the **start** of the nearest pause, within ±2 s. Pauses come from the same quiet intersection as §3.1, with M4 silence or Silero pauses.
  - If snapping would make the length < 15 s or > 60 s, or overlap an already-chosen window, that edge keeps its unsnapped value.
  - An edge with no pause within ±2 s keeps its grid value.
  - The suggestion states which edges were snapped ("start on a pause, end not snapped: no pause within 2 s").
- **Evidence:** one entry per source range covered (media, track, source range, and that range's speech seconds, mean level and cuts).
- **Output:** each chosen window can be created as a new sequence (§2.5), named "<source> – clip 1 (0:42–1:20)".

**Static portrait framing (R2; static only).** With aspect `9:16`:
- **Sequence:** the new sequence's settings are **1080 × 1920** at the source sequence's frame rate and sample rate. Every video item gets `fit: cover` and a static `transform.x`.
- **Unit definition:** M5 defines `transform.x` as a horizontal offset in units of the **output width** (positive = right). The schema allows −2…2. During implementation this unit will be added to `PHASE3_PLAN.md` §3.2, so the M7 compiler uses the same meaning; this revision changes only this document.
- **Face centre, per item** (not per media: the same file used twice with different source ranges is measured twice):
  - YuNet runs on preview-copy frames sampled **within the item's own source in/out range**, one per second, at most 30, evenly spread.
  - The largest face with confidence ≥ 0.6 in each sampled frame counts, and the median of their centres gives `cx` (0–1 of the source width).
  - At least 30% of samples must contain a face.
- **Offset:** with the source scaled to cover 1080 × 1920, the visible part is a horizontal window. The offset is chosen so `cx` sits at the centre, clamped so the frame stays covered (no black edges).
- **No face or no model:** if YuNet is not installed or no face meets the rule, the item is **centred** (`x = 0`) and the suggestion says "centred (no face found)" or "centred (face model not installed)". It never says "face-tracked".
- **Static:** one position per item. No tracking, keyframes or motion-following (§11).
- **Quick Preview:** shows the framing by applying `object-position` from `transform.x`. Scale and rotate stay undrawn until M7, as today.

---

## 4. Job, storage and API

### 4.1 `video.plan` job (light lane, data-only)

- **Input:** sequence id, base revision, goal, and the **normalised** parameters (defaults filled, numbers rounded to their step, keys sorted).
- **Missing analysis:** if any **relevant video or audio** media item for the goal (§3.0) lacks a current-version analysis, the API answers **409 `needs_analysis`** with the list. Images are never listed. If there are no relevant sources, it answers the goal-specific 422 (§3.0). The UI queues those analyses through the deduplicated M4 endpoint and requests the plan again when they finish, so there are no nested jobs.
- **Deduplication key** = SHA-256 of the canonical JSON of:
  - `sequence_id`, `base_revision`, `goal`, the normalised `params`
  - `ANALYZER_VERSION`, `PLANNER_VERSION`
  - the measurement mode: `silence` with the threshold, or `pauses` with the Silero model's SHA-256; energy-based or Silero for short-form speech
  - the YuNet model's SHA-256, or "none", for 9:16
- **Effect of the key:** an identical key returns the existing **proposed** plan, or the waiting or running job; a different key always makes a new job. Two plans for the same sequence and goal with different settings can therefore never be confused. Queueing is atomic, in one transaction, as for `video.analyze`.
- **Re-checks:** at job start, and in `on_commit` under the write lock:
  - the owner
  - the sequence: not deleted, same project
  - every referenced media item: live, owned, in the project, not purged
  - the sequence revision is still `base_revision`
  - A moved revision stores the plan as **`stale`** ("the sequence changed while planning; plan again"). Cancel, sequence delete or purge stores nothing.
- **Extra passes:** the extra `silencedetect` passes (§3.1) and YuNet sampling (§3.4) run inside this job, with tracked FFmpeg, its own cancel and the time limit.

**Migration `0005_cut_plans.sql`** (additive):

```
cut_plans(id, owner_user_id, project_id, sequence_id, base_revision, goal, params_json, plan_key,
          plan_json, report_json, status [proposed | applied | discarded | stale],
          applied_revision, created_at, updated_at)
```

- An index on `(owner_user_id, sequence_id, plan_key)`.
- Purging a referenced media item, or deleting the sequence or project, deletes the plans (`media_delete.py`, as for analyses).

### 4.2 Endpoints

All require login, CSRF and same Origin, check owner and project, and return 404 for anything that is not the caller's.

| Endpoint | Behaviour |
|---|---|
| `POST /sequences/<sid>/plans` `{goal, params, base_revision}` | 202 with the job; 200 with an existing proposed plan for the same key; 409 `needs_analysis`; 409 conflict if `base_revision` is not current |
| `GET /sequences/<sid>/plans` | Latest plans with status, and the running job |
| `GET /plans/<pid>` | The plan and its report |
| `POST /plans/<pid>/preview` `{enabled}` | The resulting timeline and report. No write. Same function as apply (§2.2). |
| `POST /plans/<pid>/apply` `{enabled, base_revision, confirm: true}` | See below |
| `POST /plans/<pid>/discard` | `UPDATE … WHERE status='proposed'`. 409 if it was already applied, discarded or stale. |
| `POST /plans/<pid>/sequences` `{suggestions, aspect}` | Creates the new sequences (reason `create`) in one transaction. The source sequence is untouched. |

**Apply** runs in one `BEGIN IMMEDIATE` transaction:
1. Re-check the owner, project and media (`_check_media_in_tx`).
2. `enabled` must be non-empty, known and without duplicates.
3. `base_revision` must equal both the plan's and the stored revision; otherwise 409.
4. Validate the plan, apply it and run `validate_timeline` on the result.
5. Save with reason `plan` and a label such as "Remove silences: 12 cuts, −0:38".
6. `UPDATE cut_plans SET status='applied' … WHERE id=? AND status='proposed'` must change exactly one row, or everything rolls back with 409.

So a concurrent apply/apply or apply/discard pair can never both succeed; a test runs them on two threads.

Original media files are never opened for writing.

---

## 5. Review and approval UI (Auto Edit tab)

1. Pick a goal and set its parameters, with ranges and greyed-out fields as in §3.1. Then press **Plan**; analyses are queued first if needed.
2. **The plan on the timeline:**
   - Removed ranges are shaded on the `ripple_tracks`. Music tracks are shown "not affected" unless "Also cut music" is on.
   - Markers and splits appear as ticks. Hovering an op highlights it.
3. **Op list:**
   - Each op shows its toggle, reason, evidence (source file and range) and a time chip.
   - "All / none", and running totals ("12 of 14 cuts, removes 0:38").
   - Blocked candidates are listed separately ("kept: Dialogue 2 has sound").
4. **Show result:**
   - The server preview (§2.2) is shown read-only on the timeline and plays in Quick Preview, gap-free at cuts (§6.2).
   - The report lists trimmed or deleted cues, moved markers and dropped splits.
   - **Back to plan** returns.
5. **Apply:**
   - Needs an explicit click, and a confirmation naming the changes.
   - The result is a new "Auto Edit applied" revision, followed by **Undo** or **Restore** to the previous revision.
6. **Short-form:** suggestions with score breakdowns, evidence, snapping notes and the framing note for 9:16; each plays its window. **Create as new sequence** produces it.

---

## 6. Approved additions

### 6.1 Horizontal timeline virtualisation

- **Rendering:** only items overlapping the visible range ± one viewport of overscan are rendered. The same goes for marks, markers, plan shading and ruler ticks. The scroll extent is unchanged.
- **Filmstrips:** tiles are computed only for the visible slice of each clip, so the 80-tile cap bounds the visible tiles. This also fixes today's blank tail past the cap.
- **Pure helpers** (`visibleItems`, `filmstripTiles`) have unit tests.
- **Reproducible measurement** (`tests/e2e/m5_timeline_perf.py`):
  - **Sequence:** generated with a fixed seed through the API.
    - 4 h, 2,000 clips: 1,000 on V1 and 1,000 linked on A1
    - clip lengths drawn uniformly from 3–11 s, from 4 media items made by `videolib`, with prepared filmstrips
    - plus 1 music clip on A2
  - **Viewport:** Edge headless at 1600 × 1000, device scale factor 1.
  - **Procedure:**
    - zoom to fit, then zoom so 60 s spans the view
    - 3 runs of 60 wheel scroll steps of 400 px at 16 ms spacing
    - 20 Ctrl+wheel zoom steps with the pointer at x = 800
    - one warm-up run discarded
  - **Recorded:**
    - `requestAnimationFrame` frame-time p50, p95 and max, the median over the 3 runs
    - DOM node count under `.tl-tracks`
    - Edge version (`browser.version`), CPU model and thread count, RAM, OS build and commit
  - The **before** numbers come from the M3/M4 code (current `phase3/video-studio` HEAD), the **after** numbers from M5, using the same script.
  - The M8 4-hour, 2,000-clip release gate stays in M8.

### 6.2 Gap-free Quick Preview at cuts (two picture players)

- **Mechanism:** two `<video>` elements, A and B; **exactly one is visible and playing at a time**.
  - A pure scheduler (`nextCut(doc, t)` → the next picture change: clip boundary, or a jump within the same media) is unit-tested.
  - About 1.5 s before a cut, the idle element loads that clip's preview copy and seeks to the mapped source time while paused. At the cut, the visible element pauses and hides, and the idle one shows and plays.
- **Same media on both sides of a cut** uses the idle element too, so the active element is never re-seeked mid-play.
- **Seeking** resets both: the visible element seeks, and the idle one is re-scheduled for the next cut.
- **Not ready at the cut** (`readyState` < 2 or still seeking): the visible element keeps the last frame until the idle one reports `seeked` and can play, then swaps. This is counted as a "late swap" with its delay.
- **Audio is unchanged:** it stays on the one Web Audio graph, one element per audible clip, independent of the picture elements. The video elements are always muted, so a swap cannot duplicate or interrupt sound.

**Tests:**
- **vitest:** the scheduler for cuts between different media, cuts within the same media, seeks before and after a pending pre-load, back-to-back short clips under 1.5 s, and the not-ready path. An invariant is checked: at most one element is visible.
- **Browser (Edge):**
  - `requestVideoFrameCallback` timestamps around each cut give the longest gap between presented frames, before (single player) and after.
  - Target: ≤ 2 frame intervals where measurable. Late swaps and every result are reported as measured.
  - At every sampled moment, only one picture element is visible and playing.
  - Over a cut, an audio-element continuity check: `currentTime` advances without restarting, and there is exactly one audio element per audible clip. The `window.__aikinzAudio` meters show no level doubling.

---

## 7. Test strategy

### 7.1 pytest

- **CutPlan validator abuse (≥ 60 cases):**
  - structure: unknown op or field, wrong types, bool-as-int, NaN/∞, huge integers, version ≠ 1, duplicate op ids
  - ranges: `start ≥ end`, sub-frame ranges, ranges past the end or negative, overlapping `remove_range`s (rejected) and adjacent ones (accepted)
  - `keep_only_ranges`: unsorted, overlapping, or mixed with other ops
  - parameters out of range: threshold, `min_pause_s` < 0.5, padding ≥ `min_pause_s` / 2, L, N, gain
  - transitions: unknown type, or longer than the clip
  - `ripple_tracks`: empty, caption-only, unknown, duplicate or locked; a link split across listed and unlisted tracks
  - evidence: missing; `media_id` belonging to another user, another project, a purged item or an item not in the sequence; more than 64 entries
  - text: reason or label with control characters or over the limit; path, shell and filter-like strings that stay inert
  - limits: too many ops, oversized JSON
- **Applier fixtures** (`tests/fixtures/cutplan/*.json`: base timeline + plan + enabled ids → expected timeline and report). Frame snapping uses `timebase` (halves **up**) at 30 and 30000/1001 fps. Cases:
  - **Single cuts:**
    - one cut inside one clip
    - a cut across clip boundaries
  - **Several cuts:**
    - several disjoint cuts with a subset toggled (the result equals applying just that subset)
    - adjacent cuts merged
  - **Tracks:**
    - music untouched by default; music cut when its id is listed
    - linked pairs keep fresh shared link ids
    - speed ≠ 1
    - an empty track
  - **Markers, splits and cues:**
    - markers before, inside and after a cut
    - `split_at` before, inside, on an edge of and after a cut
    - caption cues: inside (deleted), crossing (trimmed), spanning (shortened), and left under 0.2 s (deleted)
  - **Ops on items:**
    - `set_gain` on a split item
    - `add_transition` on a removed item (dropped)
  - **Music and duration:**
    - a 60 s edit with a 60 s music clip and one 10 s removal: picture and dialogue end at 50 s, the music is unchanged (same start, `in_us`, `out_us`), the sequence duration stays 60 s, and the report gives a 10 s audio-only tail
    - the same with the music listed: the music is cut identically and the duration is 50 s
  - **Existing transitions:**
    - a transition before the affected range stays and is valid
    - a transition intersected by a removed range is dropped, with the reason
    - a transition whose preceding clip is removed is dropped, with the reason
    - a transition whose clip becomes too short is dropped, with the reason
    - `keep_only_ranges` starting inside a transition, and one ending inside a transition: dropped
    - a transition fully inside a kept range stays
    - every result passes `validate_timeline`
  - Every result passes `validate_timeline`.
- **Preflight fixtures:** image-only V1 (scene markers → 422 `no_video_to_analyse`, no M4 job); image V1 + dialogue A1 (only the dialogue requested); a spy asserts `analyze.queue` never receives an image.
- **No measurable audio:** a video-only and a music-only sequence → 422 `no_measurable_audio` for silences, and no dead-air cuts with the edges reported; the gaps-are-neutral rule (a video-only stretch between dialogue clips is never cut).
- **Safety fixtures:**
  - the two-dialogue-track silence (§3.1), plus the muted variant
  - a clip without analysis (blocks)
  - dead air under an upper visible clip (§3.2), plus the opacity variant
- **Short-form fixtures:**
  - **Extraction:**
    - dialogue on A1 and continuous music on A2 from 0 s; the window at 42–72 s becomes a new sequence whose V1, A1 and A2 items start at 0 with `in_us` = 42 s (source), and the music's first audio is the source's audio at 42 s
    - linked pairs stay in sync
    - cues and markers are remapped
    - empty tracks are kept
    - the source revision and document are unchanged
  - **Scoring:**
    - the multi-track fixture: dialogue on A1 with speech at 0–20 s, effects on A2 with sound at 10–30 s → the union 0–30 s, speech ≤ 100%; two −20 dB tracks power-sum to −17 dB; a muted track adds nothing; run twice, identical scores and ranking
    - a relevant clip without the level series → `level` excluded for the whole sequence
    - Silero results missing for one clip → energy used for all, labelled
    - constant measures excluded with renormalised weights
    - no measures → no suggestions
    - a window > 50% dead air scores 0
    - greedy selection without overlaps
  - **Snapping:**
    - snapped edges
    - snapping refused when it would break 15–60 s or overlap a chosen window
    - no pause within ±2 s
  - **Evidence:** a suggestion spanning two media items carries per-source evidence.
- **Portrait framing:** generated clips with a face (the scikit-image astronaut photo) at the left, centre and right of a 1920×1080 frame give the expected clamped `transform.x`. There are also these cases:
  - a no-face clip (`testsrc2`) → centred, with the note
  - YuNet missing → centred, with the note
  - one media item with the face on the left for 0–10 s and on the right for 10–20 s, used twice with different source ranges → two different offsets
- **Planners on M4's generated clips:**
  - `long_silence`: the 8–11.5 s pause minus padding is removed; shorter pauses are kept
  - a changed threshold triggers the extra pass and changes the result (e.g. −45 dB keeps a quiet, noisy pause)
  - `dead_air` at the start and end; `scenes` markers at 5, 10 and 15 s
- **R1 reference cut** (test-only; it validates **source-range cut semantics**, not the M7 production renderer):
  - Apply the silence plan to a sequence of the speech fixture with inserted pauses.
  - Build the reference output with FFmpeg trim and concat of the kept source ranges.
  - Re-analyse it with M4 (silence, and Silero when available). The checks:
    - its duration equals the timeline duration within 1 frame
    - no silence ≥ `min_pause_s` remains apart from the kept padding
    - **every original speech interval** (from the original analysis, mapped through `m`) has a matching interval in the reference output, with start and end within ±60 ms (VAD resolution 32 ms plus a frame), and none is split or lost
  - The real-render check remains in M7.
- **Job:**
  - light lane; deduplication by key (same parameters → same plan; one changed parameter → a new job and plan)
  - re-checks at start and commit (moved revision → `stale`; purge or sequence delete → nothing stored); cancel kills only its own extra FFmpeg pass
- **API and security:**
  - another user gets 404 on every plan route and on the plan job and its cancel
  - anonymous requests are refused; CSRF and Origin are required
  - plans across projects are refused; a stale `base_revision` gets 409
  - an empty, unknown or duplicate `enabled` gets 422; a missing `confirm` is refused; a double apply gets 409
  - apply and discard racing on two threads: exactly one succeeds
  - the source sequence is unchanged after creating suggestions
  - the apply revision is pinned with reason `plan`, and undo/restore return the exact previous document
  - **media files are byte-identical** (SHA-256) before and after planning, preview, apply and suggestion creation

### 7.2 vitest

`visibleItems` and `filmstripTiles`; `nextCut` and the A/B scheduler with its invariants (§6.2); plan-shading geometry (ranges → px on `ripple_tracks`, music excluded unless listed); op toggles' running totals; the `object-position` mapping from `transform.x`.

### 7.3 Browser (Edge, `tests/e2e/phase3_m5_flow.py`, port 5066, real worker)

1. Upload a clip with pauses and dead air, plus a second dialogue clip, then analyse.
2. **Remove silences:**
   - the panel shows shading, reasons and evidence, and lists a candidate blocked by the second track
   - change the threshold (the extra pass runs, and the result differs)
   - switch one op off
3. **Show result:** Quick Preview plays the shorter edit; the measured length and audio meters are recorded.
4. **Apply:** a new "Auto Edit applied" revision, then Undo and Restore.
5. Dead-air trim and scene markers.
6. **Music tail:** a 60 s edit with 60 s music and one 10 s cut. The panel says the sequence stays 1:00 with a 0:10 music tail. After applying, Quick Preview plays the tail with no picture and the music audible, and the timeline duration reads 1:00. Then "Also cut music" gives a 0:50 sequence.
7. **Short-form:** two suggestions become new sequences, one of them 9:16 with a face; the source revision is unchanged.
8. Another user gets 404. 0 console errors. Screenshots.

Plus `m5_timeline_perf.py` (§6.1) and the gap-at-cut measurement (§6.2), before and after.

### 7.4 Regression

Full pytest (with and without Silero), vitest, tsc, oxlint, build, both 21-clip calibrations (re-run because of R4), and every earlier browser test: M1–M4, M3 closeout, Phase 1/2, upload and delete.

---

## 8. Decisions (status after review)

| # | Decision | Status |
|---|---|---|
| R1 | A test-only FFmpeg reference cut validates cut semantics; speech intervals are compared one by one. The real render check is in M7. | Accepted, with clarifications (§7.1) |
| R2 | Static per-item face-centred 9:16 framing; no tracking | Accepted as static only (§3.4) |
| R3 | `set_gain` and `add_transition` validated and applied but not emitted | Accepted |
| R4 | Per-second level series in the analysis; `ANALYZER_VERSION` 5 | Accepted |
| R5 | A single server-side applier; preview and apply use the same function | Accepted (§2.2) |
| R6 | `silencedetect` by default; Silero "pauses between speech" optional | Accepted; threshold and minimum defined (§3.1) |

## 9. Not in M5

These stay labelled "not implemented":
- transcript sentence boundaries (M6)
- transition and effect editing UI (M7)
- rendering, and the real-render check (M7)
- motion-tracked reframing, keyframes and speed ramps (§11)
- generative video and AI B-roll (§11)
- language-model planning (§7: future, only through this validator)
- compositing of lower tracks in Quick Preview (§11)

## 10. Order of work

1. CutPlan validator, applier (`timebase` helpers), fixtures and abuse tests.
2. Planners (safety rule, dead air, markers, short-form), the R4 analysis series, the extra silence pass, and the R1 reference-cut check.
3. Migration 0005, the `video.plan` job (key, re-checks), the API and security and race tests.
4. Auto Edit UI: shading, toggles, server preview, apply, undo/restore.
5. Short-form → new sequences, with static portrait framing.
6. Virtualisation, with before/after measurement.
7. Two-player gap-free preview, with before/after measurement.
8. Browser E2E, full regression, report.
9. One closeout commit.

---

## Change log (revision 2, answering the plan review)

1. **Rounding:** cut positions use `timebase.frame_of` / `time_of` (halves round **up**, the existing rule) and item lengths use `item_length_us`. The half-even claim was wrong and is removed.
2. **Silence settings:**
   - `threshold_db` added: −30 by default, −60…−20.
   - A changed threshold runs one extra `silencedetect` pass in the plan job; M4's stored silences are used only at −30 dB.
   - `min_pause_s` starts at 0.5 (M4's detection minimum) and applies **before** padding; removed amount = pause − 2 × padding.
   - Silero gaps are named "pauses between speech".
3. **Safety rule:**
   - Cuts come from the **intersection** of quiet across all listed non-music audio tracks. A clip without analysis blocks; muted material still counts.
   - Dead air uses the **top visible** picture.
   - Fixtures added: the two-dialogue-track case and the upper-video-track case.
4. **One track list:**
   - `ripple_tracks` at plan level is the sole authority; music is excluded by default and "Also cut music" adds its ids.
   - Caption tracks take part through that list; a caption-only list is invalid.
   - Markers inside a cut move to the cut point.
   - Cue rules: deleted, trimmed, or shortened as one; deleted if under 0.2 s.
5. **Simultaneous operations:**
   - All ops are in base coordinates, with one mapping `m`; adjacent ranges are merged, overlapping ones rejected.
   - Mapping rules are defined for `split_at`, markers, gain and transitions.
   - Preview and apply share one function; empty, unknown or duplicate enabled ids are rejected.
6. **Short-form extraction:** all tracks including music, mapped to start at 0; links, cues and markers handled; empty tracks kept; per-source-range evidence; the music + dialogue fixture.
7. **Job and apply:** the deduplication key covers parameters, versions and measurement modes; an empty apply is rejected; apply and discard use a conditional status update, so concurrent requests cannot both succeed.
8. **Scoring and framing:**
   - Scoring: min–max normalisation with constant or missing measures excluded, an explicit formula, greedy non-overlap, and snapping fallbacks.
   - Framing: 1080 × 1920; per-item median face centre within the item's own range; a centred fallback with a note; the `transform.x` unit defined; test cases listed.
9. **Tests:**
   - R1 compares speech intervals one by one and is stated to validate cut semantics only.
   - Two-player tests cover one active picture, no duplicated or interrupted audio, same-media cuts, seeking and not-ready.
   - The virtualisation measurement is fully specified for reproducibility.

## Change log (revision 3, final clarifications)

1. **Preflight per goal (§3.0):** a table of relevant clips per goal. Only video or audio media go to M4 analysis, and images never do (images are read directly by YuNet for 9:16). No relevant sources → a goal-specific 422 with no job. Tests: image-only V1, image + dialogue, and a spy on `analyze.queue`.
2. **No measurable audio (§3.1, §3.2):** a track's gaps are neutral; a time needs at least one covering relevant audio clip, all measured quiet. Unmeasured times are never cut and no evidence is fabricated. Video-only or music-only sequences → 422 `no_measurable_audio` for silences, and dead-air edges reported but not cut. Tests added.
3. **Music and duration (§2.3):** unlisted music keeps its times, and the sequence keeps its duration (the validator's max-end rule). The report and panel show the rippled end, the unchanged duration and the audio-only tail; nothing is silently trimmed. Applier and browser tests: a 60 s edit with 60 s music and a 10 s cut → 60 s with a 10 s tail; "Also cut music" → 50 s.
4. **Multi-track scoring (§3.4):** speech is the union across tracks (≤ 100%), using one engine for all; the per-second level is the power sum of heard clips with gains (muted add nothing, −60 dBFS floor). A missing series excludes the measure for the whole sequence. The ordering is deterministic, and the multi-track fixture is run twice.
5. **Existing transitions (§2.4a):** kept only if the boundary survives, no cut passes through its span, and it still fits the validator's rules; otherwise dropped with a reason. New joins are hard cuts, and a split item keeps its transition on the first piece. Fixtures for all four requested cases, plus too-short and fully-kept.
