# Phase 3 / M8: acceptance checklist audit (S7, before the re-lock)

Status of the 102 rows of the approved plan revision 7, §15.1 (`m8/plan` `d785352`, `docs/PHASE3_M8_PLAN.md`). Audited on 2026-12-16 at `m8/impl` `4aca71d` against committed evidence only, The independent review of the audit at the evidence and review baseline `3c54532` (commit 164) accepted C1 and K4; this checklist was updated for that decision in commit 165 (`60f90df`), not in 164 (the K4 report statement is present at `3c54532`). The review of 165 approved the L2 screenshot reading, recorded in commit 166. Nothing was re-run for this audit, and no criterion, threshold or test expectation was changed.

**This is not the completed checklist.** The checklist is completed only at the M8 closeout, after the `filelock` re-lock, the judged audits and the final §13.2 regression (on or after 2026-12-25, Q-S7-1 option A). S7 and M8 are not accepted.

## How a status is given

| Status | Meaning |
|---|---|
| **Complete** | The row's whole requirement is proven by the evidence named, and an independent review accepted it (the stage acceptance, or the decision named in the row) |
| **Proven, for review** | The evidence covers the row, but no review has yet accepted the row itself, or the row has a wording question for the review |
| **Interim** | The named suites passed at an S7 commit, but the row's evidence is the §13.2 closeout run, which has not happened |
| **Open** | Not yet proven. The row says what is missing and when it can be done |

The final §13.2 regression (L1) re-runs the suites behind every row. A row marked Complete reopens if its suite fails there.

## Summary

| Status | Rows | Count |
|---|---|---|
| Complete | A1–A9, B1–B13, C1, C2, D1, D2, E1, F1–F13, G1–G13, H1–H15, I1, K1–K6, M1–M10, U1–U8 | **93** |
| Proven, for review | none | **0** |
| Interim | I2, L3, L4 | **3** |
| Open, on or after 2026-12-25 | J1, J2, J3, J4, L1 | **5** |
| Open, at the closeout | L2 | **1** |
| **Total** | | **102** |

Stage acceptances used below:
- S1: formally accepted 2026-12-11 (`3e1e777`; B13 correction `852a784`, `074328f`, `879d26d`).
- S2: formally accepted 2026-12-11 (`fa152c1`; review corrections to `e716b5b`).
- S3: formally accepted 2026-12-11 (range `eec0002..2e4976a`).
- S4: formally accepted 2026-12-12 (`m8/impl` `3623f30`).
- S5: formally accepted 2026-12-15 (A9 correction `578d7e5`, report `a3d0064`).
- S8: formally accepted 2026-12-15 at `b384784`.
- S6: formally accepted 2026-12-16 at `20b8f2f`.

Evidence files are in `docs/screenshots/phase3/` unless another path is given.

## A: the whole Video Studio flow (S5)

| # | Status | Evidence |
|---|---|---|
| A1 | Complete | `phase3_m8_full_flow.py` step 1; `e2e-m8-flow-results.json`, three runs at `578d7e5`, 36/36 checks for A1–A8 in each run |
| A2 | Complete | step 2 (document equals the fixture), same file |
| A3 | Complete | step 3, same file |
| A4 | Complete | step 4, same file |
| A5 | Complete | step 5 measures, same file |
| A6 | Complete | steps 6–7, same file |
| A7 | Complete | step 7, same file |
| A8 | Complete | step 8 (re-render reuses unchanged parts; segment 0 PSNR 99), same file |
| A9 | Complete | 3 consecutive passing runs at `578d7e5`, 0 console errors, 0 foreign hosts, after the Q-S5-1 correction `578d7e5`; first failing run at `77b8127` kept |

## B: security (S1)

| # | Status | Evidence |
|---|---|---|
| B1 | Complete | `test_security_sweep.py::test_inventory_matches_the_classification_table` (89 rules / 91 pairs at S1; 90 / 92 after the approved S7-F3 route, `e494f80`, `SECURITY.md` row 67) |
| B2 | Complete | `test_anonymous_answers_are_exact_and_change_nothing` |
| B3 | Complete | `test_header_policy`, `test_logout_header_policy`, `test_no_get_is_state_changing_and_every_state_change_is_csrf_protected`, `test_security.py` (forms) |
| B4 | Complete | `test_header_policy` |
| B5 | Complete | `test_header_policy`; `SECURITY.md` (`Origin: null` → 403, Q13) |
| B6 | Complete | `test_gets_change_nothing` (state hash per GET) |
| B7 | Complete | `test_logout.py` (7); `m8_s1_signout.py` (11 checks) |
| B8 | Complete | `test_other_users_ids_answer_404_and_change_nothing` |
| B9 | Complete | the same, over media, plans, renders, captions, previews and revisions |
| B10 | Complete | `test_shared_file_rules_are_contained`, `test_owner_file_rules_are_contained`, `test_resolve_media_refuses_every_traversal_form` and the two `/studio` tests (accepted `/studio/<path>` exception) |
| B11 | Complete | `test_other_users_job_is_not_listed_or_reachable`; `test_jobs.py` re-run |
| B12 | Complete | `test_socket_origin.py` (5, running server) |
| B13 | Complete | `test_route_specific_malformed_objects_are_refused_without_change` (179 cases), `test_malformed_bodies_never_500` (corrected), `test_valid_and_empty_bodies_keep_their_behaviour`, `test_non_object_bodies_are_refused_without_change`, `test_malformed_ids_never_500`, `test_oversized_bodies_are_refused`, `test_revision_bounds.py`; correction accepted 2026-12-11 |

## C, D, E: Image Studio, the retired UI and the desktop app (S7)

| # | Status | Evidence |
|---|---|---|
| C1 | Complete | The existing Image Studio backend functionality and the original test suite remain compatible: the 70 existing `test_image_*.py` functions are unchanged since `96352a0` and pass (150 cases with parameters: 150 passed at `ed760aa`, `m8-s7-named-suites-ed760aa.json`; again at `ae88019` and `cd039bf`, `m8-s7-f3-*-c1-*.txt`). The backend source did change: the owner-approved S7-F3 added one route and its rules (`24a51c6`, `33b3efd`, `cd039bf`), an additive change with its own tests (`test_image_version_restore.py`). Accepted as complete by the independent review of the audit at `3c54532` (2026-12-16) |
| C2 | Complete | `phase2_image_flow.py` 17/17, 0 console errors, 0 foreign requests, at `ae88019` (142) and `cd039bf` (146); S7-F3 accepted by the independent review of `7598165..47b6c34`; recorded complete in 159 (`63100ad`) |
| D1 | Complete | `tests/test_retired_ui.py` (the 34 pairs from `c99ef68` answer 404; no old files or links), 85 passed at `421daef` (`m8-s7-part1-regression-421daef.json`) |
| D2 | Complete | `test_retired_ui.py` (kept parts), `test_security.py`, `test_logout.py`, `m8_s1_signout.py` ok, `capture_screens.py` 14/14 at `421daef` |
| E1 | Complete | `test_retired_ui.py::test_no_live_code_refers_to_the_desktop_app`; finding S7-F1 corrected in `421daef`; report section "D1, D2, E1, K4" |

## F: keyboard, accessibility and UI (S6)

All from `phase3_m8_keyboard_a11y.py` (`pages` 10/10, `editor` 34/34, `errors` 12/12 at `4c47833`, manifest `m8-s6-regression-runs-4c47833.json`) and the unchanged M6 suites.

| # | Status | Evidence |
|---|---|---|
| F1 | Complete | K1: `phase3_m6_keyboard_a11y.py` 30/30 |
| F2 | Complete | K2: `editor` `K2_*` (0 pointer events; document equals the fixture) |
| F3 | Complete | K3: `editor` five `K3_*` checks |
| F4 | Complete | K4: `pages` and `editor` focus-ring checks; K1 |
| F5 | Complete | K5: `pages` and `editor` name checks |
| F6 | Complete | K6: `editor` `K6_*` (35 bindings) |
| F7 | Complete | K7, K13: axe 0 serious, 0 critical in every state; moderate findings accepted by the review (E1); E4 corrected, the other K13 decisions accepted |
| F8 | Complete | K8 (a) |
| F9 | Complete | K8 (b, c), including the polite failure announcement (S6-F21, `e573ab1`) |
| F10 | Complete | K8 (d) |
| F11 | Complete | K9: four sizes, every page |
| F12 | Complete | K10: `errors` 12/12 and `K10_deleting_the_open_sequence_shows_no_error` |
| F13 | Complete | K11: `phase3_m3_flow` 24/24, `phase3_m6_clip_move` 31/31, `editor` `K11_*` |

## G: performance (S3)

| # | Status | Evidence |
|---|---|---|
| G1–G11 | Complete | `m8-perf-headed.json`, re-run at `944b5a8`: P1–P11 all pass |
| G12 | Complete | `m8-perf-large-media.json`, re-run at `84e819c` (Q16) |
| G13 | Complete | `m8-perf-8track.json` (`5d58929`), diagnostic, reported |

(G1 to G11 are 11 rows, each with its own P-measure in the same file.)

## H: render correctness and parity (S4, plan revision 7)

| # | Status | Evidence |
|---|---|---|
| H1, H2, H6, H7 | Complete | `test_render_matrix.py` / `test_render_measured.py`; `m8-render-evidence.json` at `76003e6`, 161 passed, 0 failed |
| H3 | Complete | all 21 transitions under §10.1 and §10.1.1, including the distance spatial-order check (`6ed98b3`, `76003e6`) |
| H4 | Complete | all 7 looks, 6 limits and effect order, §10.1.2 (T_cb = 4.0) |
| H5 | Complete | R5, including the odd-crop case after S4-F2 |
| H8 | Complete | R8 video formats after S4-F1 (with the custom language codes) and S4-F2 |
| H9, H10 | Complete | R8 audio-only and GIF columns |
| H11 | Complete | R9 parity test; `phase3_m8_parity` 9/9 |
| H12 | Complete | `phase3_m6_caption_position` 41/41 and the text-box check |
| H13 | Complete | `test_caption_fonts.py` (82) and `phase3_m8_parity` |
| H14 | Complete | parity test, vertical wrapping |
| H15 | Complete | R13 after S4-F3 |

## I: `remove_silence` and the processors

| # | Status | Evidence |
|---|---|---|
| I1 | Complete | `test_remove_silence_regression.py` 11/11; failing first `4d89569`, fixes `53337bc`, `4f53a7d`, cleanup `e37a732` (S2) |
| I2 | Interim | `test_processors_regression` 19, `test_processors_m1_fixes` 4, `test_phase1_closeout` 6: 29 passed at `ed760aa`. `processors.py` and `generator.py` have not changed since `421daef` (S7-F1). §13.2 names these suites for the closeout run |

## J: audits

| # | Status | What is missing |
|---|---|---|
| J1 | Open, on or after 2026-12-25 | The judged audit after the re-lock. S2: npm 0 / 0. Pre-re-lock, recorded and not judged: 0 (`docs/audits/m8-s7-audit-pre-relock-final.json`, `e5ea57a`) |
| J2 | Open, on or after 2026-12-25 | The same. Pre-re-lock: 30 `filelock` advisories, each documented (35 documented rows in all, see note 2) |
| J3 | Open, on or after 2026-12-25 | The same. Pre-re-lock: `requirements-ai.txt` 0 / 0 |
| J4 | Open, on or after 2026-12-25 | The policy part is tested (`tests/test_lock_asr_policy.py`, S2). Still to do: the `filelock` re-lock (at least 4.4.2, Q4) under §12 step 3, then `pip-audit` of the ASR lock and the manual upstream GitHub advisory check, recorded separately, including the manual `tokenizers` check (note 3) |

## K: scope labels

| # | Status | Evidence |
|---|---|---|
| K1 | Complete | `test_scope_labels.py` (28/28 at S2) |
| K2 | Complete | `test_scope_labels.py`, the Vitest scan and `m8_s2_scope_scan.py` 14/14 (S2) |
| K3 | Complete | `test_scope_labels.py`, §2.10 group B |
| K4 | Complete | `test_retired_ui.py` (no file, folder or route named after Reels, Shorts or Phase 4; the only text is the accepted vertical preset label), 85 passed at `421daef`; `m8_s2_scope_scan.py` 14/14 at `421daef`; the report statement "no Reels & Shorts or Phase 4 work" is present at `3c54532` (`PHASE3_REPORT.md`, section "D1, D2, E1, K4", "K4, Reels & Shorts and Phase 4", and the S7 lists). Accepted as complete by the independent review of the audit at `3c54532` (2026-12-16) |
| K5 | Complete | `test_scope_labels.py`, §2.10 group E and completeness (23 ids) |
| K6 | Complete | `test_scope_labels.py`, §2.10 groups C and D |

## L: closeout

| # | Status | What is missing |
|---|---|---|
| L1 | Open, on or after 2026-12-25 | The final §13.2 regression after the re-lock and the judged audits. Q-S7-2: green with the accepted E6 exception (S5 sign-in look 15/18). Q-S7-3: the 20 ASR tests with `whisper_base`; 12 Silero and 5 YuNet stay skipped, with their reasons; the `AIKINZ_M8_EVIDENCE` skip counted apart |
| L2 | Open, at the closeout | Done: `ARCHITECTURE.md` (`ee79e71`), `PHASE3_PLAN.md` (`09b79d6`), the M6 row (`1eb2f07`), `SECURITY.md` (`2f4e42f`, `6aefb86`), the report corrections of 162. Screenshot reading approved (2026-12-16, commit 166): the new `m8-final/` set with a manifest, see the L2 decision below. Still to do: the closeout screenshots (below), the M8 closeout text, the final M8 rows in these documents and this checklist completed |
| L3 | Interim | At `ed760aa`: `test_subtitles` 70, `test_captions_api` 19, `test_caption_fonts` 82, `test_caption_position` 63, `test_ass_writer` 23, `test_cues_from_transcript` 74 (331 passed); `phase3_m6_caption_*` suites all pass; `phase3_m6_caption_nav` 21/21 with `whisper_base` at `52a90c1`. No caption code changed since. The row's evidence is the §13.2 run |
| L4 | Interim | At `ed760aa`: `test_video_prepare` 30 passed, `phase3_m2_flow` 13/13; `upload_progress_check` 6/6 at `421daef`. The row's evidence is the §13.2 run |

## M: historical compatibility and recovery (S8)

| # | Status | Evidence |
|---|---|---|
| M1 | Complete | `test_historical_projects.py` (24): all four fixtures (M3 `7f551b1`, M5 `d035a5b`, M6 `16fd1ea`, M7 `96352a0`) open after migration, 0 rows lost; none unproven |
| M2 | Complete | edit and save as N + 1, reopen equals the expected, per fixture; `phase3_m8_historical.py` 29/29 at `de1a9b0` |
| M3 | Complete | S5 steps 6–7 and §7.2; unbroken revision chain per fixture |
| M4 | Complete | migrations 4/5/6/8 → 8, row counts and owners preserved, integrity ok |
| M5 | Complete | every revision read, restored and exported; no field added |
| M6 | Complete | `phase3_m8_recovery.py` R1, R2a, R2b: 3 × 32/32 at `de1a9b0` |
| M7 | Complete | R4a, R4b and `test_m8_recovery.py` |
| M8 | Complete | R5; F1 corrected (`a349cec`); restart during analysis and transcription (`test_m8_restart_analysis_transcribe.py`, 13 runs of 4/4 at `b33d8d3`; F3 corrected in `fd626be`) |
| M9 | Complete | R7; F2 corrected (`de1a9b0`); `test_permanent_delete.py` |
| M10 | Complete | recovery M10 checks (UI, Socket.IO and API agree), `test_render_jobs.py`, `test_render_retry.py`, `test_render_delete.py` |

## U: the unit inventory (S2; U8 also S6)

| # | Status | Evidence |
|---|---|---|
| U1–U7 | Complete | the files the plan names, mapped in the S2 report (section 5, "Unit inventory") and passing in the S2 regression (`6209bce`) |
| U8 | Complete | `test_cutplan.py::test_locked_track_is_refused_not_narrowed`, `test_auto_edit_planner.py::test_locked_dialogue_track_refuses_the_plan`; gaps closed in `34afa12`, `4e97d8a`, `6fde569`, `0662d44`; browser part K12 in S6 |

## Notes for the review

**Review decision (2026-12-16) on the audit at `3c54532` (commit 164):** C1 and K4 are accepted as complete (above), recorded in commit 165 (`60f90df`). At that point the L2 screenshot reading (closeout requirement 5) had not been ruled on; it was approved in the review of 165 (next paragraph).

**L2 decision (2026-12-16), approved by the independent review of 165 (`60f90df`):** "Report, ARCHITECTURE, SECURITY, PLAN and screenshots updated" is satisfied, for the screenshots, by a new final evidence collection, `docs/screenshots/phase3/m8-final/`. It holds the screenshots and results generated during the final §13.2 regression, and a manifest identifying the evidence. Preservation requirements:
1. Existing accepted screenshots and evidence stay unchanged.
2. The 13 S5 baseline files stay identical to their blobs at `a3d0064` (table below).
3. Each suite's newly generated screenshots and results are copied into `m8-final/` before any tracked file a suite overwrote is restored.
4. The blob comparison against `a3d0064` runs before the closeout commit.
5. The S5 sign-in look is not rebaselined, and E6 is not suppressed.

L2 stays open until the closeout: the `m8-final/` set, the closeout text and the final M8 rows are still to come.

I2, L3 and L4 stay interim, and J1–J4, L1 and L2 stay open, as listed. L2 is not complete. S7 and M8 are not accepted.

1. **The full pytest hang (disclosed).** On 2026-12-16 one full pytest run at `db0c76b` stopped making progress at 71% (1447 of 2018 tests) for 77 minutes and was stopped. The rerun on the same code passed (1980 passed, 38 skipped, `m8-share-full-pytest-63100ad.txt`). The cause is not known. The final §13.2 run uses `-o faulthandler_timeout=600`, which prints the stack of any test running longer than 600 s and changes no result.
2. **Advisory count.** Q-S7-1 speaks of 32 advisory records (the plan's count). The accepted S2 audit documents 35 rows (30 pip-audit, 4 `filelock` found by hand, 1 `rembg` found by hand). All 35 are kept.
3. **`tokenizers`.** The audit tool now lists it under "no GitHub repository" (26 repositories instead of 27), because its latest PyPI release has no project URLs. The judged audit records a manual check of `huggingface/tokenizers` separately, as the review asked.
4. **Known checks that can be flaky** (they are re-run before a failure is called a regression, §13.2): `zoom_stops_at_limit` in `phase3_m3_flow`; the intermittent M6 box selection `box_selects_3_clips_on_2_tracks`; the order-dependent pytest failure (`test_render_retry` then `test_image_edit`). The Quick Preview loop-seam race stays excluded.
5. **Q14 backup gap.** There is still no backup before a migration. It is disclosed, not a checklist row, and S7 adds no backup work.

## Closeout evidence requirements (prepared, not run)

On or after 2026-12-25, in this order (Q-S7-1 option A):

1. **Re-lock** `filelock` under §12 step 3 (at least 4.4.2), with `tools/lock_asr.py`, as its own commit; `--check` passes.
2. **Judged audits** with `tools/run_audits.py`, written to a new file (for example `docs/audits/m8-s7-audit-final.json`). The automated audits, then the manual GitHub check, including `tokenizers` by hand (note 3). Exit 0 with no manual errors (S7-F4). Each remaining advisory gets its own documented row.
3. **The final §13.2 regression**, from a clean tree, at one recorded commit:
   - pytest, with `AIKINZ_TEST_ASR=whisper_base` (Q-S7-3), in three processes, each `.venv/Scripts/python.exe -m pytest -rs -q -p no:cacheprovider -o faulthandler_timeout=600` followed by:
     1. `tests --ignore=tests/test_asr_multilingual.py --ignore=tests/test_transcribe_job.py`;
     2. `tests/test_asr_multilingual.py`, in its own process;
     3. `tests/test_transcribe_job.py`, in its own process.

     The two files run in their own processes, as in every earlier full regression (PHASE3_REPORT.md, "The two separate processes"). With `AIKINZ_TEST_ASR` set, a fixture in `test_asr_multilingual.py` points the model folder at the real `~/.aikinz/models` for the rest of its process. The item B practice run on 2026-12-17, in one process, failed 23 tests and errored 1 because of this, and a test deleted the owner's real YuNet model. Over the three processes, the expected skips are 12 Silero, 5 YuNet and 1 `AIKINZ_M8_EVIDENCE`, each with its reason.

     **Known open failure, for the owner's decision at the closeout review:** `test_asr_multilingual.py::test_quiet_chinese_speech_with_and_without_include_quiet_speech[mixed_-25dB_noise]`.
     - With Include quiet speech, base over pink noise loses more speech than the default: 165 against a limit of 133 + 2, at `c135106` (fixed-noise seed).
     - It also failed with the earlier, unseeded cached noise (145 against 135 + 2), at both `1b09627` and `d6e655e`. Its pass on 2026-12-10 depended on which random noise was cached.
     - Since `c135106` the result is the same on every run. It is reported as a failure, not skipped, and its limit is not changed.
     - Fixing the behaviour is transcription work outside M8. How it counts towards M8 acceptance is the owner's decision at the closeout review;
   - the named suites, reported one by one: captions (L3), uploads (L4), processors (I2), Image Studio (C1), historical projects (S8);
   - frontend: `tsc -b`, `oxlint --deny-warnings`, Vitest, `npm run build`;
   - every browser suite: the 25 existing ones (`tests/e2e/` at `96352a0`, apart from the `m5_timeline_perf.py` script), the four new M8 suites named in §13.2 (`phase3_m8_full_flow --runs 3`, `phase3_m8_recovery`, `phase3_m8_keyboard_a11y --part all`, `phase3_m8_parity`), the other M8 suites (`phase3_m8_historical`, `m8_s1_signout`, `m8_s2_scope_scan`, `m8_s3_quick_preview`, `m8_s5_signin_look`, `m8_s7_version_numbering`, `m8_s7_version_restore_keyboard`), and `phase3_m6_caption_nav` with `whisper_base`;
   - the perf script once more, headed (`m8_perf.py`);

     **Known open issue, for the owner's decision at the closeout review:** `P2_max_ms` (limit 100 ms, unchanged).
     - The accepted 2026-12-11 evidence ran on Edge 158.0.4370.61 with no spike. Edge auto-updated to 159.0.4402.55 on 2026-12-12.
     - Since then, practice runs at `9b48908` fail it in most runs: medians of 303.3 (in the full closeout practice), and 196.0, 45.4 and 265.0 when run alone on an idle PC. Every other gate passes, including `P2_p95_ms` (about 22 ms), `P4` and `P5`.
     - The spike is one long frame (120–800 ms) on the first few wheel steps of a measured run, never in the warm-up. Its long-animation-frame entry has no script and 0 ms blocking. Studio's heap, DOM nodes and listeners match 2026-12-11.
     - A browser trace on 2026-12-18 put both spikes in Edge's GPU process: 463 ms in `RasterDecoderImpl::DoFlushTileRasterGraphiteCommandsCHROMIUM` (tile raster) and 771 ms in `DXGISwapChainImageBacking::Present`. No renderer main-thread work was involved.
     - The script and limit are not changed and no warm-up scroll is added. A failure is reported as a failure. How it counts towards M8 acceptance is the owner's decision at the closeout review;
   - `capture_screens.py`.
4. **The S5 baseline is not overwritten.** `phase3_m8_full_flow.py` and `m8_s5_signin_look.py` write into the S5 baseline files. After each suite, the files it wrote are copied to a new folder, `docs/screenshots/phase3/m8-final/<suite>/`. Every tracked file is then restored with `git checkout`. Before the closeout commit, these 13 blobs must equal those of `a3d0064`, checked with `git diff --quiet a3d0064 -- <paths>`:

   | File (`docs/screenshots/phase3/`) | Blob |
   |---|---|
   | `e2e-m8-flow-results.json` | `fde215744eeb` |
   | `m8-s5-01-uploaded.png` | `00ffcf309a20` |
   | `m8-s5-02-position.png` | `62ee2fe69611` |
   | `m8-s5-02-transition.png` | `74e3feb87f61` |
   | `m8-s5-03-captions.png` | `d67ee7de438a` |
   | `m8-s5-04-audio.png` | `b2656c3799fc` |
   | `m8-s5-05-export-history.png` | `ba3505ea1f9c` |
   | `m8-s5-07-reopened-playing.png` | `8bdc52c7e157` |
   | `m8-s5-08-rerendered.png` | `d0923cfe971e` |
   | `m8-s5-signin-forgot-password.png` | `af4ae71fd2c7` |
   | `m8-s5-signin-login.png` | `c7ce2e7cf5b6` |
   | `m8-s5-signin-look-results.json` | `44948fa695ba` |
   | `m8-s5-signin-register.png` | `e18ca6d5e89d` |

   The sign-in look result is reported as it comes out. Under Q-S7-2 the expected result is 15/18, with the three pixel differences named (Login, Register, Forgot password; E6). It is neither suppressed nor rebaselined.
5. **The other tracked screenshots and results** that earlier milestones committed are treated the same way: copied to `m8-final/`, then restored. "Screenshots updated" (L2) is met by the new `m8-final/` set and its manifest, not by replacing accepted evidence. The review approved this reading on 2026-12-16 (the L2 decision in the notes above, recorded in 166).
6. **Then** this checklist is completed row by row against the closeout evidence, and the M8 closeout section is written and submitted for independent review.
