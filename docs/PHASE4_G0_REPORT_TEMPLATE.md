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
Test set version:    <id and date, §4.6>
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

## 2. Software and model versions

| Component | Exact version / commit / revision | Source | SHA-256 (files) |
|---|---|---|---|
| Python | | | |
| PyTorch (+CUDA build) | | | |
| Diffusers, Transformers, Accelerate | | | |
| ONNX Runtime (+providers) | | | |
| Each model and component | | | |
| Measurement scripts | | | |

## 3. Licence verification records

| Record id | Code licence | Weight licence | Components complete? | Commercial use | Gated? | Result (acceptable / owner sign-off / excluded) | Blocking items |
|---|---|---|---|---|---|---|---|

Each row links to its full record (licence record template). Any incomplete record means the model is not recommended.

## 4. Download and storage

| Model | Download size (measured) | Size on disk (measured) | Host | Allow-listed? | Download time |
|---|---|---|---|---|---|

Total disk for the recommended set: <GB> (measured). Compared with the 40 GB provisional ceiling (P4-Q8).

## 5. Runtime compatibility

| Model | Windows | CUDA on sm_120 | DirectML/ONNX | CPU | Inside AppContainer | Notes |
|---|---|---|---|---|---|---|

Values: works (measured) / fails (measured) / not tested / assumption.

## 6. Performance benchmarks

Per model and configuration (preparation §4.3-§4.4): median and maximum of 5 runs; raw values in the appendix.

| Model | Config (size, steps, mode) | Load cold / warm (s) | Generation (s) | Peak VRAM (MiB) | Peak RAM (MiB) | CPU mean/peak (%) | Output (px, s, fps) | Failure rate | OOM behaviour |
|---|---|---|---|---|---|---|---|---|---|

Low-memory modes: one row per mode, with the quality change noted in §7.

## 7. Quality evaluation

Scored by the owner, names hidden, order randomised (preparation §4.6).

| Model | Capability | Criterion | Median | % scored 1 | Critical defects | Pass under the approved rule? |
|---|---|---|---|---|---|---|

Acceptance rule used: <the rule the owner approved before G0, verbatim>.

## 8. Security and isolation results

| Test (S-01…S-15) | Result: pass / fail / inconclusive | Evidence reference | Notes, grants needed |
|---|---|---|---|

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
