# Phase 4 G0 report (template)

To be filled in after G0 runs, which needs M8 formal acceptance and the owner's separate approval of downloads, installations and experiments. Every number carries one of these labels:
- **measured**: observed in G0 on the reference machine, with its evidence reference;
- **estimate**: a planning figure not yet measured;
- **assumption**: a statement taken as true and not tested.
A result without a label is not accepted.

```text
Report version:      <n>        date: <YYYY-MM-DD>
Plan revision:       <PHASE4_PLAN.md revision and commit>
Preparation doc:     <PHASE4_PRE_G0_PREPARATION.md commit>
Test set version:    <id and date, preparation §4.6>   owner approval: <reference, date>
Acceptance rule:     <as approved by the owner before G0, preparation §4.8>
Tolerances, margin:  <§5.1 margin M and §5.2 tolerances as reviewed before G0>
Evidence folder:     <path>     manifest SHA-256: <...>
Authors:             <names>
G0 approval:         <owner approval reference and date>
```

## 1. Hardware and environment snapshot

Compared with the preliminary snapshot (preparation §4.1); every difference is listed.

| Item | Preliminary (2026-12-16) | At G0 (measured) | Changed during G0? |
|---|---|---|---|
| OS edition, version, build | Windows 11 Home, 10.0.26300 (reported) | | |
| CPU | AMD Ryzen 7 7800X3D, 8 cores | | |
| RAM | 31.1 GB | | |
| GPU, VRAM | RTX 5070 Ti, 16,303 MiB, CC 12.0 | | |
| NVIDIA driver | 610.88 | | |
| Free disk on model drive | 704 GB on C: | | |
| Power plan, AC power | — | | |
| Windows build (exact, with update level) | — | | |
| NVIDIA "CUDA - Sysmem Fallback Policy" (read, not changed) | — | | |
| Idle VRAM used / free; margin M; budget B (preparation §5.1), per day | — | | |

## 2. Software and model versions

| Component | Exact version / commit / revision | Source | SHA-256 (files) |
|---|---|---|---|
| Python | | | |
| PyTorch (+CUDA build) | | | |
| Diffusers, Transformers, Accelerate | | | |
| ONNX Runtime (+providers, each with version) | | | |
| Windows App SDK / Windows ML (only if evaluated) | | | |
| Each model and component | | | |
| Measurement scripts | | | |

Windows ML execution providers (only if evaluated; preparation §2.3):

| Provider | Acquisition (catalog-managed / bring-your-own) | Version | Source | Licence record | File SHA-256 | Update behaviour | Version before / after each run (unchanged?) |
|---|---|---|---|---|---|---|---|

## 3. Licence verification records

| Record id | Code licence | Weight licence | Components complete? | 6.1 Commercial use | Gated? | Result (acceptable / owner sign-off / excluded) | Blocking items |
|---|---|---|---|---|---|---|---|

Distribution methods and outputs (licence record item 6 and its Decision block):

| Record id | Local use after direct official download | Redistribution | Bundling | Hosting / mirroring | Output clause type (grants / claims no rights / silent / open) | Conditions to pass on |
|---|---|---|---|---|---|---|

Each row links to its full record (licence record template). Any incomplete record means the model is not recommended. An open distribution question blocks that method only; it is reported, not resolved by assumption. No row states copyright ownership of outputs.

## 4. Download and storage

| Model | Download size (measured) | Size on disk (measured) | Host | Allow-listed? | Download time |
|---|---|---|---|---|---|

Total disk for the recommended set: <GB> (measured). Compared with the 40 GB provisional ceiling (P4-Q8).

## 5. Runtime compatibility

Each execution path is recorded separately (preparation §2.3, S-15a-c):

| Model | Path (PyTorch CUDA / PyTorch CPU / ORT CPU / ORT DirectML / Windows ML + provider) | Windows build | Runtime and version | Provider and version | Loads? | Operators on CPU fallback | Output equivalent to reference (§5.2) | Outside AppContainer | Inside AppContainer | Notes |
|---|---|---|---|---|---|---|---|---|---|---|

Values: works (measured) / fails (measured) / not tested / assumption.

## 6. Performance benchmarks

Per model and configuration (preparation §4.3-§4.4): median and maximum of 5 runs; raw values in the appendix. Common-settings and native-settings results are reported in separate tables and never mixed (preparation §4.6).

Common settings:

| Model | Test ids | Config (size, frames, steps, mode) | Load cold / warm (s) | Generation (s) | Peak VRAM (MiB) | Process dedicated GPU (MiB) | Shared GPU memory usage increase (MiB; not assumed to be spill) | Peak RAM (MiB) | CPU mean/peak (%) | Output (px, s, fps) | Failure rate | Comparable? |
|---|---|---|---|---|---|---|---|---|---|---|---|---|

Native settings: the same columns.

Ladder steps not attempted because the expected need exceeded B (preparation §4.4): <list>.

Memory-limit and OOM tests (preparation §4.5):

| Model | Mode and path | Containment shown? (allocation path, counter check, O_max and its range) | Budget B / allocator limit (type, MiB) | Job limit (type `JOB_OBJECT_LIMIT_PROCESS_MEMORY`, L; commit headroom H; peak commit P; read-back and membership evidence) | Result: pass / fail / inconclusive / not attempted (reason, e.g. "no adequate containment") | Stop condition hit | VRAM and RAM recovery (s, MiB) | TDR, reset, freeze or hang? (evidence) |
|---|---|---|---|---|---|---|---|---|

The allocator limits are allocator-specific (PyTorch caching allocator, ONNX Runtime arena), not process-wide VRAM limits.

Low-memory modes: one row per mode, with the quality change noted in §7.

## 7. Quality evaluation

Scored by the owner under the blind procedure of preparation §4.7.

```text
Raw output manifest SHA-256:      <...>
Mapping file SHA-256 (at creation, before scoring):  <...>
Scores file SHA-256 (before unblinding):             <...>
Shuffle seed:                      <...>
Known blinding limits:             <native-size giveaways, watermarks, outputs seen live>
```

| Model | Capability | Criterion | Median | % scored 1 | Critical defects | Pass under the approved rule? |
|---|---|---|---|---|---|---|

Acceptance rule used: <the rule the owner approved before G0, verbatim>.

## 8. Security and isolation results

| Test (S-01…S-14, S-15a-c) | Result: pass / fail / inconclusive / not applicable (P4-Q17) | Evidence reference | Notes, grants needed |
|---|---|---|---|

Also recorded:
- Every file, registry or device grant made for the AppContainer SID: object, access mask, SID, reason. All are for independent review; a broad grant makes the test "fail as designed".
- S-04 and S-15a-c: the §5.1 records for both sides, including the monitoring of each inference, and the §5.2 full-output equivalence results (identical arrays, or the measured metrics against the outside run-to-run spread and the reviewed tolerance). File hashes are integrity evidence only. Any first-step latent comparison is listed separately as diagnostic, and never counts towards equivalence.
- S-02, S-10, S-12: the target-list validation (safe targets only); the Packet Monitor and audit preflight results (a refused preflight is reported, with nothing changed); the worker identity and token record; the correlation table (probe → WFP event → package SID shown or "not shown by the event" → filter origin or "unknown" → packet capture), the positive-control results, the owner's exclusive-use confirmations for Packet Monitor (at the preflight and before the destructive cleanup, with times; without them the destructive cleanup was not run), the ownership checks made before each Packet Monitor cleanup command, including the status and filter-list reads immediately before `pktmon filter remove` (passed, or the exact unexpected state left untouched for the owner), and the before/after comparison of the audit policy, the net-event option, the Packet Monitor status and filter list, and the PktMon driver's loaded state, showing they are identical. A setting not shown identical is reported as "not restored". A restoration claim reads "restored, with exclusive use confirmed by the owner": the records show no persistent difference, but cannot by themselves prove that no concurrent Packet Monitor state was erased during a command window.
- The owner-run system-resolver exception (plan §4.5 evidence item 3), if run, is listed separately: label used, configured resolver addresses recorded, result. It is not a positive control.
- S-13 covers the throwaway G0 launcher only. The Studio's unavailable and error states are G2 tests and are not reported here.

Statement: D7 remains a proposal until reviewed; these are feasibility results.

## 9. Known limitations

<per model and per capability>

## 10. Failed and inconclusive tests

| Test | Result | Cause | Repeated? | Effect on recommendation |
|---|---|---|---|---|

Inconclusive results are treated as failed for gating.

## 11. Recommended model per capability

| Capability | Recommended model and tier | Evidence | Conditions (owner sign-off, P4-Qn) |
|---|---|---|---|
| F1 text to image | | | |
| F2 image to image | | | |
| F3b restoration | | | |
| F3c removal and fill | | | |
| F3c click-to-select | | | |
| F3d AI upscaling | | | |
| F4 text to video | | | |
| F5b image to video | | | |
| Chaining interpolation | | | |
| Safety classifier (§5.7) | | | |

These are recommendations for review, not selections.

## 12. Models excluded, and why

| Model | Reason (licence / gated / hardware / quality / security) | Evidence |
|---|---|---|

## 13. Decisions still requiring the owner

<P4-Q15…Q18 if still open; any OpenRAIL sign-off; acceptance thresholds; manual-download arrangements; anything new from G0>

## 14. Overall G0 recommendation

```text
Recommendation:   PASS | PASS WITH CONDITIONS | FAIL
Conditions:       <list>
Blocking items:   <list>
Next step:        <e.g. review of this report; G1 only after owner approval>
```

Measured results, estimates and assumptions are separated above; no estimate is reported as measured.
