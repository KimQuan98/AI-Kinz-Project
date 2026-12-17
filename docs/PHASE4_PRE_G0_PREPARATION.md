# Phase 4 P0: Pre-G0 preparation

Branch `phase4/pre-g0-prep`, created from `phase4/plan` at `f900ff1` (plan revision 11). Prepared 2026-12-16. Planning and desk research only.

**Document revision 2** (correction after the independent review of revision 1, `31619b8`). Changes:
- the fully specified test set (§4.6) and blind-scoring procedure (§4.7);
- separate distribution and output-rights questions in the licence record (§3.1, §3.2a and the template);
- a measured VRAM budget and a full minimal inference for S-04 (§5.1, §5.2);
- a contained, safe OOM procedure (§4.5);
- S-13 limited to the throwaway launcher;
- Windows ML alongside DirectML and CPU (§2.3, S-15a-c);
- correlated network evidence with audit-policy restoration (§5.3).
No owner decision changed.

**Document revision 3** (correction after the independent review of revision 2, `fdd16f0`). Changes:
- Packet Monitor preflight and cleanup that never touch existing captures or filters (§5.3);
- the plan's safe network targets restored for every probe and positive control (§5.3);
- GPU limits described as allocator-specific, with containment demonstrated before any capped OOM test (§4.5);
- the Job Object limit based on commit headroom (§4.5);
- S-04 equivalence decided on the full decoded output only (§5.2);
- shared GPU memory described as usage, not proof of spill;
- Windows ML catalog-managed versus bring-your-own providers, with version control (§2.3, S-15c).
No owner decision changed.

**Document revision 4** (correction after the independent review of revision 3, `d7974e0`). Changes:
- Packet Monitor cleanup repeats the ownership checks immediately before stopping a capture, removing filters or unloading the driver, and leaves any unexpected state untouched for the owner (§5.3, S-12);
- the PktMon driver's loaded state is part of the restoration evidence (§5.3);
- the owner-run system-resolver test is described as a separate exception that may reach the machine's configured resolver, not as a positive control (§5.3);
- the G0 report template's version tables corrected (template §2).
No owner decision changed.

**Document revision 5** (correction after the independent review of revision 4, `87fb322`). Changes:
- `pktmon status` is read again, with the filter list, immediately before `pktmon filter remove`; removal needs no capture running and the exact test filters (§5.3);
- an owner-controlled exclusive-use window for Packet Monitor is required and recorded before the test changes anything and again before the destructive cleanup; without it the destructive cleanup is not run (§5.3, S-12);
- the limitation stated plainly: the restoration evidence detects persistent differences, but cannot prove that no concurrent state was erased during a command window (§5.3).
No owner decision changed.

**Document revision 6** (`f243ec3`; correction after the independent review of revision 5, `f7a2eb0`). Change:
- the S-12 Pass cell (§5.4) now explicitly requires exclusive use of Packet Monitor confirmed by the owner at the preflight and reconfirmed immediately before the destructive cleanup, keeps the existing evidence and before/after requirements, and uses the wording "restored, with exclusive use confirmed by the owner", subject to the command-window limitation of §5.3. Nothing else changed.
No owner decision changed.

Companion files:
- [`PHASE4_LICENCE_RECORD_TEMPLATE.md`](PHASE4_LICENCE_RECORD_TEMPLATE.md): the licence record each model must complete before approval.
- [`PHASE4_G0_REPORT_TEMPLATE.md`](PHASE4_G0_REPORT_TEMPLATE.md): the report to fill in after G0.

## 0. Status, authority and boundaries

- **Authority.** [`PHASE4_PLAN.md`](PHASE4_PLAN.md), revision 11 (`f900ff1`), is the authoritative preparation plan. This document prepares G0 within it and changes none of its decisions. If the two ever disagree, the plan wins and this document is corrected.
- **Nothing here is approved.** P4-Q15, P4-Q16, P4-Q17 and P4-Q18 remain **OPEN / OWNER DECISION**. The recommendations in §2 are recommendations only. D7 (network isolation) remains **proposed**; the checklist in §5 does not accept its design or its feasibility. The model list in §3 is a **research shortlist**, not a selection.
- **G0 has not started.** It may begin only after M8 is formally accepted **and** the owner separately approves the downloads, installations and experiments (P4-Q1). Phase 4 implementation needs its own approval as well.
- **What was not done:** no model or weights downloaded; no PyTorch, CUDA, Diffusers, Transformers or ONNX package installed; no driver change; no inference or GPU benchmark; no AppContainer profile and no Windows security change; no environment-variable or runtime change; no paid API call; no application code; no change to `phase4/plan`, `m8/impl`, `m8/plan` or `phase3/video-studio`.
- **Evidence labels used throughout.**
  - **Verified (official page, 2026-12-16):** read on the publisher's own repository or model page on that date. It is still a desk check: G0 re-reads it at the pinned revision and records the SHA-256 of the licence text.
  - **Reported (secondary):** from a mirror, a third-party article or search metadata. It is never enough for approval.
  - **Estimate:** a planning figure that G0 must replace with a measurement.
  - **Open:** an unresolved question. An open licence question blocks the model.

## 1. Starting point (verified 2026-12-16)

| Item | State |
|---|---|
| `phase4/plan` HEAD | `f900ff1` "Phase 4 plan revision 11: harness-local handle comparison and native call boundary (planning only)", equal to `origin/phase4/plan`; working tree clean; `docs/PHASE4_PLAN.md` identical to the committed revision 11 |
| `phase4/pre-g0-prep` | did not exist; created from `f900ff1` in a separate worktree, so `phase4/plan` is untouched. Revision 1 of this document: `31619b8`; revision 2: `fdd16f0`; revision 3: `d7974e0`; revision 4: `87fb322`; revision 5: `f7a2eb0`; revision 6: `f243ec3` (S-12 Pass cell only). Revision 7 is the commit that adds this record (history and confirmation bookkeeping only) |
| `m8/impl` | `1b09627` (local = origin), main checkout clean |
| `m8/plan` | `d785352` (local = origin) |
| `phase3/video-studio` | `96352a0` (local = origin) |

Application files named in this document were read at `m8/impl` `1b09627`, read only.

## 2. Owner decision briefs (all four OPEN / OWNER DECISION)

Each brief states the question, why it matters, the options and their consequences, a recommendation and what the plan would need if the owner chose each option. The owner's answer is recorded in the plan only after the owner gives it explicitly.

### 2.1 P4-Q15: model licences (OPEN / OWNER DECISION)

**Question.** May Phase 4 use weights under an OpenRAIL-family licence (for example SDXL under CreativeML Open RAIL++-M) with explicit owner sign-off per model, or only weights under permissive licences (Apache-2.0, MIT, BSD)?

**Why it matters.** It decides which image models G0 may even evaluate as candidates, what terms AI Kinz must pass on to its users, and how much legal review every future model needs. Open RAIL licences allow commercial use but attach a list of use restrictions that travel with the model and with derivatives, and that the distributor must pass on.

**What the shortlist looks like under each option** (licence facts from §3):

| Candidate | Weight licence | Allowed if permissive only | Allowed if OpenRAIL with sign-off |
|---|---|---|---|
| FLUX.1 [schnell] | Apache-2.0 (verified) | yes (but gated, P4-Q18) | yes |
| FLUX.2 [klein] 4B | Apache-2.0 (verified) | yes | yes |
| SDXL 1.0 base, SDXL inpainting 0.1 | CreativeML Open RAIL++-M (verified tag) | **no** | yes, after sign-off |
| LTX-Video 2B 0.9.5 | Open RAIL-M, 2025-03-05 (verified file) | **no** | yes, after sign-off |
| Wan 2.2 TI2V-5B, Wan 2.1 1.3B, CogVideoX-2B, SAM 2.1, GFPGAN, Real-ESRGAN, RIFE, LaMa | permissive (verified or reported, §3) | yes | yes |

**Options.**

- **A. Permissive only.** Apache-2.0, MIT, BSD (and equivalent OSI-approved licences) for code and weights.
  - Technical: image generation depends on FLUX.2 [klein] 4B (and FLUX.1 [schnell] only if P4-Q18 allows gated downloads). Inpainting and fill need a permissive inpainting path; FLUX.1 Fill [dev] is non-commercial and excluded, so G0 must check whether FLUX.2 [klein] 4B's image editing (or an Apache-2.0 alternative) covers F3c fill and canvas extension. If not, F3c is limited to LaMa removal.
  - Licensing and distribution: the simplest position. No use-restriction list to pass on; attribution and licence notices only.
  - Users: no extra terms to read. Fewer model choices.
  - Maintenance: the lowest review load; a licence change upstream is rarer and easier to assess.
- **B. Permissive by default; OpenRAIL-family only with explicit owner sign-off per model** (the plan's current recommendation, not approved).
  - Technical: SDXL (and its large ecosystem of inpainting and control models) becomes available as an alternative and as an inpainting fallback; LTX-Video 0.9.5 could be evaluated.
  - Licensing: the owner signs off each OpenRAIL model after reading its restrictions. The restrictions must be shown to users (Model Center and the app's terms), and AI Kinz must not knowingly enable a restricted use. The content policy of plan §5.7 must cover every restriction in the licence's use-policy attachment.
  - A specific open point: the SDXL model cards say "intended for research purposes only" in their Direct Use section, while the Open RAIL++-M licence itself grants commercial use. The licence text governs, but the record must resolve this wording explicitly before sign-off (§3.5).
  - Users: one more set of terms; more model choice.
  - Maintenance: each OpenRAIL model needs a per-model legal reading and a check that the app's content policy covers its restrictions.
- **C. Allow OpenRAIL-family weights generally, without per-model sign-off.**
  - Not recommended: OpenRAIL texts differ by version (for example LTX-Video 0.9 and 0.9.1 use a RAIL-M text that limits use to academic or research purposes, while 0.9.5 uses Open RAIL-M without that limit). A blanket rule would admit a research-only text by accident.

**Recommendation (not approved): B.** Permissive by default, OpenRAIL-family only with per-model owner sign-off after the licence record is complete, the use restrictions are shown to users, and the content policy is checked against them. Reasons: it keeps the default clean while leaving SDXL available as a fallback if FLUX.2 [klein] 4B fails G0 on quality, memory or fill. If FLUX.2 [klein] 4B passes G0 for F1, F2 and F3c, option A loses little and is simpler; the owner could then choose A with no practical cost.

**Plan changes by choice.**
- A: §3.2 removes SDXL and LTX-Video 0.9.5 from the shortlist; §3.3 acceptance rule loses its OpenRAIL line; §2.2 F1 drops "SDXL as an alternative"; F3c's fill path depends on G0 finding a permissive inpainting route; §10 records the answer.
- B: §3.3 keeps its rule; the licence record (template, item 6) must list every use restriction; §4.7 Model Center and §5.7 content policy name the restrictions; §10 records the answer.
- C: the same as B without per-model sign-off; not recommended.

### 2.2 P4-Q16: existing visible UI text (OPEN / OWNER DECISION)

**Question.** May G1 change the existing visible texts that describe cloud providers and API keys (the `dalle3`/`kling` capability details, the Generator page provider lists, the Settings API-key notice), so that they describe the local-only direction accurately?

**Why it matters.** Since revision 5 Phase 4 has no cloud providers, no API keys and no paid services. Several existing texts still say that DALL·E 3 and Kling will arrive once API keys can be stored, which will be untrue once Phase 4 starts. Changing visible text is a behaviour change, so it needs owner approval, and it touches assertions and screenshots from M8.

**Every affected item found at `1b09627` (read only).**

Studio (React) and API, in scope of the question:

| Where | Current text or value | Proposed by the plan (not approved) |
|---|---|---|
| `studio_api/capabilities.py:152-153` | `dalle3`: label "DALL·E 3 text-to-image (cloud)", status `disabled`, detail "Disabled until API keys can be stored securely (Phase 4)." | Status stays `disabled`; detail becomes "Not part of AI Kinz: paid cloud services are not used. Local generation is used instead." (plan §5.6). Whether the label keeps "(cloud)" is part of the decision |
| `studio_api/capabilities.py:154-155` | `kling`: label "Kling image-to-video (cloud)", same detail | Same as `dalle3` |
| `frontend/src/pages/Generator/GeneratorPage.tsx:14` | Text to Image providers `['sd', 'dalle3']` | `dalle3` removed from the list |
| `frontend/src/pages/Generator/GeneratorPage.tsx:17` | Image to Video providers `['ken_burns', 'cogvideox', 'kling']` | `kling` removed |
| `frontend/src/pages/Generator/GeneratorPage.tsx:30-31` | "…(Stable Diffusion, slideshow, Ken Burns, CogVideoX and Kling) becomes available here in Phase 4." | Wording without Kling; the final model names follow G0 |
| `frontend/src/pages/Generator/GeneratorPage.tsx:66` | "Cloud providers (DALL·E 3, Kling) stay disabled in the Studio until API keys can be stored securely in…" | Removed or replaced by a local-only sentence |
| `frontend/src/pages/Settings/SettingsPage.tsx:36, 85-90` | Section link "AI providers" (line 36) and card "AI providers" with notice "API key storage arrives in Phase 4" / "Cloud providers (DALL·E 3, Kling) need API keys. They will be stored in Windows Credential Manager…" | "AI Kinz runs its AI models on this computer. No account or API key is needed" (plan §4.7); the card title is part of the decision |
| `frontend/src/pages/Home/HomePage.tsx:82` | Generator tile status summarises `['sd', 'cogvideox', 'ken_burns', 'dalle3', 'kling']` | `dalle3` and `kling` removed from the summary list (no visible wording of their own, but the summary could otherwise count a disabled cloud provider) |

Not visible in the Studio, listed for completeness (not part of the question unless the owner wants them included):
- `.env.example:53` comment "Provider API keys (OpenAI, Kling) are intentionally NOT configured here."
- `requirements.txt:26-27` comment "Cloud generation providers (DALL-E 3, Kling, Deezer)" and `openai==3.61.0` for the legacy `generator.py`. Removing a dependency is a separate change, not a text change.

**Legacy sign-in pages: a separate matter.** The sign-in pages still carry old marketing text that promises DALL·E 3 and a "Kling AI Cloud" fallback:
- `templates/login.html:384, 411-412, 599, 622-623, 690`;
- `static/js/i18n.js` keys `dd.img_desc`, `dd.kling_title`, `dd.kling_desc`, `cap.img_p`, `cap.cloud_h`, `cap.cloud_p` and `req.net_p`, in English, Chinese and Spanish (lines 32-125, 211-304 and 390-483).
These are part of the S5 sign-in look, whose screenshots are **never rebaselined** (Q-S7-2; E6 stays at 15/18). Changing them would change those pages. They are therefore **not** in the G1 change this question proposes. If the owner wants them corrected, that needs its own decision after M8 is accepted, with its own handling of the S5 screenshot evidence.

**Assertions and evidence the change touches.**
- `tests/test_scope_labels.py:39` and `tests/test_v2_api.py:115` assert only that `dalle3` and `kling` are `disabled`. Under the plan's proposal they stay `disabled`, so these assertions do not change.
- `frontend/src/features/scopeLabels.test.ts` scans source files for scope words with per-file budgets (for example line 40, `SettingsPage.tsx`); any new wording must be re-checked against these budgets, and no budget may be raised to make new text pass.
- `frontend/src/features/scopeLabels.test.ts:75-81` and `tests/e2e/m8_s2_scope_scan.py:246-266` assert that the Generator cannot generate and that Model Center rows read "Not implemented · Phase 4". The text change must keep these true until the real G2+ features replace them under their own approved tests.
- Screenshots that show the old text: `docs/screenshots/phase1/06-generator.png`, `docs/screenshots/phase1/09-settings.png` (produced by `tests/e2e/capture_screens.py:147-148`) and `docs/screenshots/phase3/m8-s1-signout-settings.png` (`tests/e2e/m8_s1_signout.py:125`). They are historical evidence and are not rewritten; G1 adds new screenshots instead.

**Options.**
- **A. Yes: one flagged G1 change** covering the Studio and API items above, listing every assertion and screenshot it touches, with before-and-after screenshots for review.
  - Technical: small; ids and statuses unchanged, so API clients and existing assertions keep working.
  - Users: no longer told that paid cloud providers are coming.
  - Maintenance: removes text that would otherwise become wrong.
- **B. Yes, and also remove the `dalle3` and `kling` ids** from the capability report.
  - Technical: breaks `test_scope_labels.py:39` and `test_v2_api.py:115`, and any client that reads those ids; contradicts the plan's P4-Q6 response (keep them as `disabled` compatibility ids). Not recommended.
- **C. No: leave the texts until a later phase.**
  - Users would see "arrives in Phase 4" cloud wording while Phase 4 ships local-only generation, which conflicts with the honest-labels principle (plan §2.1 item 5).

**Recommendation (not approved): A**, limited to the Studio and API items; the sign-in pages stay out of it. Reasons: accurate text at no compatibility cost; the frozen S5 evidence is not disturbed.

**Plan changes by choice.** A: none beyond recording the answer in §10 (§4.7 and §5.6 already describe it). B: §5.6 and the P4-Q6 response must change, and the two assertions with them. C: §4.7 and §5.6 lose the text change, and G1 keeps the old notices.

### 2.3 P4-Q17: hardware support (OPEN / OWNER DECISION)

**Question.** Should Phase 4 prioritise NVIDIA CUDA while also evaluating DirectML/ONNX for workloads where it fits, or aim for broad GPU compatibility (AMD, Intel and NVIDIA) from the start?

**Why it matters.** The reference machine has an NVIDIA RTX 5070 Ti (Blackwell, compute capability 12.0, 16 GB). The future desktop app (a private proposal, not part of Phase 4) will reach users with other GPUs or none. The choice decides G0's workload, which runtimes the generation bundles carry, and which features can be honestly offered to which users.

**Facts and constraints.**
- The image and video diffusion candidates are published as PyTorch/Diffusers pipelines, with CUDA as the tested path. Blackwell (sm_120) needs a PyTorch build compiled for CUDA 12.8 or later (reported; G0 must prove one pinned build, plan §3.1 item 2).
- ONNX Runtime 1.32 is already installed on the reference machine with the CPU provider only (plan §1.5). LaMa and Real-ESRGAN have ONNX exports (reported); FLUX, Wan and CogVideoX would need custom export work, and their quality and memory on any ONNX path are unknown.
- **DirectML status** (verified, official page `learn.microsoft.com/en-us/windows/ai/directml/dml`, page metadata 2026-01-09, read 2026-12-16): "DirectML is in sustained engineering. DirectML continues to be supported, but new feature development has moved to Windows ML for Windows-based ONNX Runtime deployments."
- **Windows ML** (verified, official pages `.../windows/ai/new-windows-ml/overview` and `.../supported-execution-providers`, read 2026-12-16):
  - It is "the Windows-supported and maintained copy of ONNX Runtime (ORT), available as a system-wide copy or self-contained", delivered with the Windows App SDK.
  - Execution providers built in: CPU, DirectML (listed as "legacy") and an experimental "Windows ML CG EP", which is "not supported for use in production".
  - Hardware-specific providers are downloaded on demand through the `ExecutionProviderCatalog` APIs and need Windows 11 24H2 (build 26100) or later. For NVIDIA this is `NvTensorRtRtxExecutionProvider` (GeForce RTX 30xx and later). Others include AMD GPU, OpenVINO, QNN, VitisAI and WebGPU; MIGraphX is marked deprecated.
  - Not confirmed: the delivery channel for downloaded providers, and the general-availability date.
- **Two ways to obtain a Windows ML execution provider** (verified, official pages `.../new-windows-ml/initialize-execution-providers`, `.../update-execution-providers`, `.../bring-your-own-eps` and `.../windows-ml-eps-vs-bring-your-own`, read 2026-12-16):
  - **Catalog-managed providers:**
    - "dynamically downloaded, installed, and shared system-wide via the Windows ML ExecutionProviderCatalog APIs, and are automatically updated";
    - "Windows ML automatically updates it in the background";
    - the app states a minimum version ("a specific version or later"); an exact-version pin is not confirmed;
    - "Once an EP is loaded, its binaries are pinned and can't be replaced in the running process";
    - a network connection is needed on first use if the provider is not installed.
  - **Bring-your-own providers:** meant for use "in offline environments, or when you need strict version control". The provider binaries "must be included in your app package or installer — they are not downloaded at runtime", are registered by path (`RegisterExecutionProviderLibrary`), and "You are responsible for updating EP packages". Windows ML "doesn't guarantee" their compatibility with future Windows ML or ONNX Runtime releases.
- **Version control rule for G0** (proposal):
  - Bring-your-own binaries, pinned by SHA-256 and taken from the vendor's official source, are preferred for the evaluation. Their download is itself an owner-approved acquisition with its own licence record.
  - A catalog-managed provider may be evaluated only if its version is recorded before and after every run. An automatic update must never silently change the runtime being evaluated: any version change between or during runs voids the affected results, and they are rerun.
  - Windows Update or provider-update settings are not changed to prevent updates without their own owner approval.
  - For every provider G0 records the acquisition method, version, source, licence, file hashes and update behaviour.
- **Consequence for D7** (assessment): provider acquisition, by either method, happens outside the network-isolated worker, as an owner-approved step like the download helper of plan §4.5. Inside the AppContainer, Windows ML must work offline with providers already present. Whether the shared system copy of ONNX Runtime and catalog-managed providers fit the "pinned runtime, verified by hash" rule (plan §3.1) is **open**.
- **CPU execution** is a separate path in every option. It needs no GPU driver inside the container, but its speed and memory are unknown for each model. G0 measures it separately where the model supports it (PyTorch CPU or the ONNX Runtime CPU provider), and does not count it as a fallback for a failed GPU path.
- For every execution path G0 records the exact Windows build, runtime and version (PyTorch with its CUDA build; ONNX Runtime; or the Windows ML / Windows App SDK version), the execution provider name and version, and each model's compatibility: whether it loads, how many operators fall back to CPU, and whether its output matches the reference path within the §5.2 tolerance.
- D7 isolation must be proven separately for every execution path: CUDA in an AppContainer (X31, X33) and each ONNX path that is evaluated: CPU, DirectML and Windows ML (S-15a-c).

**Options.**
- **A. CUDA first; ONNX paths evaluated in G0 only for the light, ONNX-capable models** (LaMa, Real-ESRGAN, possibly SAM 2.1 and RIFE). The ONNX paths are the CPU provider, DirectML through ONNX Runtime, and Windows ML with its built-in providers and, for NVIDIA, the RTX execution provider. CPU paths are kept where practical. (The plan's recommendation, not approved. This revision only names Windows ML next to DirectML; the recommendation itself is unchanged.)
  - Technical: one main runtime to pin and secure, and a small second path for light models. Which ONNX path (DirectML or Windows ML) to keep is decided from G0 evidence, not here. DirectML's sustained-engineering status favours Windows ML for anything long-term, but Windows ML's on-demand provider downloads must first pass the D7 and pinning questions above.
  - Users without NVIDIA: get CPU or ONNX-GPU removal, upscaling and selection if they pass G0. Image and video generation shows as unavailable with the reason (plan §4.5).
  - Maintenance: moderate. One more runtime family to track (Windows App SDK releases), if Windows ML is kept.
- **B. CUDA only.**
  - Simplest; non-NVIDIA users get only CPU paths. Leaves the desktop direction with a larger gap later.
- **C. Broad GPU support from the start** (CUDA, DirectML, Windows ML or another vendor runtime for every feature).
  - Technical: every generation model needs a second (or third) export, its own memory and quality evaluation and its own isolation proof; the vendor runtimes differ in operator support. Roughly doubles G0 and G2 effort with uncertain quality.
  - Not recommended for Phase 4: the owner's reference machine cannot measure AMD or Intel behaviour, so claims for them could not be verified.

**Recommendation (not approved): A, unchanged from revision 1.** It keeps Phase 4 achievable and honest on the one machine that can measure it, gives non-NVIDIA users the CPU-friendly tools, and records what a later broad-GPU phase would need (from the G0 ONNX-path results). The broad target belongs with the desktop direction after Phase 4. P4-Q17 stays **OPEN / OWNER DECISION**.

**Plan changes by choice.** A: the answer is recorded in §10 (§3.1, §4.5 and X26 already describe a CUDA-first approach). A later plan revision would name Windows ML next to DirectML in §3.1 item 2 and X26, and add the provider-download question to §4.5; that revision is not made here. The G0 checklist keeps S-15a-c. B: drop S-15b (DirectML) and S-15c (Windows ML) from G0 (S-15a, the CPU path, stays); §3.1 item 2 and X26 change. C: §3.1, §4.4 (bundles per runtime), §4.5 (isolation per runtime), §7 and §8 (G0, G2 effort) all grow, and a non-NVIDIA test machine becomes a G0 entry condition.

### 2.4 P4-Q18: model access (OPEN / OWNER DECISION)

**Question.** Should Phase 4 exclude models whose official download needs a free account, login, terms acceptance or access token, or allow some gated models under a separately controlled arrangement?

**Why it matters.** Plan §4.4 lets the model manager download only ungated files from allow-listed hosts, without any token, and §5.1 keeps no API keys or external accounts. A gated model breaks one-click installs, needs a credential stored somewhere, and its terms can change. Mirrors that re-host gated files are not official sources and cannot be used.

**What the desk research found** (2026-12-16; G0 re-checks logged out):
- **FLUX.1 [schnell] is gated** on its official Hugging Face page: "You need to agree to share your Hugging Face information to access this model" (verified). Its licence is Apache-2.0, but the official download needs an account.
- **SAM 3 / SAM 3.1** is gated ("agree to share your contact information", reported for `facebook/sam3.1`) and under the custom SAM License (§3.11); SAM 2.1 on GitHub is not.
- FLUX.2 [klein] 4B, SDXL, Wan, CogVideoX-2B, LTX-Video: no gate text seen on the official pages (to re-check logged out in G0).
- RIFE weights are hosted on Google Drive and Baidu Netdisk: not gated by an account, but not on an allow-listed host and subject to quotas (§3.14). This is a hosting question, not a gating question, but it has the same effect on one-click installs.

**Options.**
- **A. Exclude gated models in Phase 4** (the plan's recommendation, not approved).
  - Technical: no credential handling anywhere; downloads stay fully automatic and verifiable by hash.
  - Effect: FLUX.1 [schnell] is not available from its official source, so F1 relies on FLUX.2 [klein] 4B (and SDXL if P4-Q15 allows it).
  - Users and maintenance: simplest and most reliable.
- **B. Allow gated models for the owner only, with a one-time manual step.** The owner accepts the terms and downloads the files once, by hand, into the model folder; the app verifies them by SHA-256 against the licence record and never handles a token.
  - Technical: no token in the app; the files are verified locally; the model is installable only on machines where the owner put the files, so it cannot be offered to other users or to the future desktop app.
  - Licensing: the terms accepted at the gate become part of the licence record and must be compatible with our use.
  - Maintenance: manual updates; the gate terms must be re-read at each update.
- **C. Allow gated models with a stored free token** (owner-only).
  - Technical: reintroduces credential storage, which revision 5 removed (former Credential Manager design, Appendix A.2), and a network login path that D7's download helper must support. Not recommended for Phase 4.
- **D. Allow gated models for all users**, each with their own account.
  - Conflicts with "no external account" (plan §5.1) and one-click use. Not recommended.

**Recommendation (not approved): A for Phase 4.** If G0 shows that FLUX.1 [schnell] is clearly better than every ungated permissive candidate, the owner can then decide on option B as a separate, later decision with that evidence in hand.

**Plan changes by choice.** A: none beyond recording the answer (§3.3 item 7, §4.4 and §5.1 already describe it); FLUX.1 [schnell] moves to "excluded: gated" in the G0 shortlist. B: §4.4 gains a "manually supplied files" install path with hash verification and an owner-only flag; §3.3 item 7 records the gate terms; G0 evaluates FLUX.1 [schnell] only with files the owner downloads by hand after approving it. C: Appendix A.2's credential design would have to come back for review, with new risks. D: §5.1 changes fundamentally.

## 3. G0 model evaluation package (research shortlist, not a selection)

### 3.1 Rules for this package

- Each record below is a **pre-filled draft** of the licence record in [`PHASE4_LICENCE_RECORD_TEMPLATE.md`](PHASE4_LICENCE_RECORD_TEMPLATE.md). G0 completes it at a pinned revision (commit hash for code, file revision and SHA-256 for every weight file), with the SHA-256 of each licence text as read.
- "Free to download" is never taken to mean "commercial use allowed".
- **Any incomplete or unclear licence item blocks approval.** That includes every component model (text encoders, VAEs, helper models) and the runtime libraries.
- Default acceptance rule (plan §3.3): permissive code and weights acceptable after sign-off; OpenRAIL-family only with explicit owner sign-off (P4-Q15, open); non-commercial, revenue-limited or territory-limited weights excluded; gated downloads per P4-Q18 (open).
- VRAM, RAM, speed and size figures are **estimates** unless the row says "verified (official page)". Only G0 measurements count.
- Model cards that say a figure on a GPU other than the reference machine are recorded as the publisher's statement, not as a fact about the RTX 5070 Ti.
- **Separate legal questions (revision 2).** The record answers eight questions separately (template item 6), because one answer does not imply another:
  1. commercial use of the model by AI Kinz;
  2. redistribution of the weights;
  3. bundling or embedding the weights in an AI Kinz installer or application;
  4. hosting or mirroring the weights for the model manager;
  5. downloading the weights directly from the official publisher;
  6. the licensor's position on generated outputs;
  7. whether the licence grants output rights, states that the licensor claims none, or is silent;
  8. user restrictions, attribution, notices and other conditions.
- **Local use is not distribution.** A model may be usable locally after a direct official download (questions 1 and 5) while redistribution, bundling or mirroring (questions 2-4) is still unresolved. The plan's model manager uses only direct official downloads (plan §4.4). Bundling is not part of the plan. Mirroring appears only as a contingency (plan §3.1 item 9), and a self-hosted mirror is a redistribution. **An unresolved commercial-use or redistribution question blocks the distribution method it concerns**: an open question 1 blocks the model altogether; an open question 2, 3 or 4 blocks redistribution, bundling or mirroring respectively; an open question 5 blocks the direct download, and with it local use through the model manager.
- **Outputs.** A permissive licence (Apache-2.0, MIT, BSD) licenses the model and code. It does not, by itself, give anyone copyright ownership of generated outputs, and no record or user-facing text may say that it does. Whether an output is protected at all, and who owns it, depends on the law that applies, not on the model licence. The record states only what the licence or the publisher says: a grant, a statement that the licensor claims no rights, or silence. Note for a later plan revision, not changed here: the plan's Model Center licence summary "Commercial use of outputs: yes / with conditions" (plan §4.7) should be reworded to match this.
- **Every component has its own record.** Every component model, text encoder, tokenizer, VAE, helper model, safety classifier and runtime library has its own record. A model is no more approvable than its least-resolved component (§3.2b).

### 3.2 Summary matrix (desk research, 2026-12-16)

| # | Candidate | Feature | Weight licence | Gated (official source) | Status entering G0 |
|---|---|---|---|---|---|
| 3.3 | FLUX.1 [schnell] | F1, F2 | Apache-2.0 (verified) | **Yes** (verified) | Blocked by P4-Q18 under option A; components open |
| 3.4 | FLUX.2 [klein] 4B | F1, F2, possibly F3c | Apache-2.0 (verified) | Not seen | Candidate; components open |
| 3.5 | SDXL 1.0 base; SDXL inpainting 0.1 | F1, F2, F3c | Open RAIL++-M (verified tag) | Not seen | Only if P4-Q15 allows OpenRAIL; "research purposes" wording open |
| 3.6 | Wan 2.2 TI2V-5B | F4, F5b | Apache-2.0 (verified) | Not seen | Candidate; text encoder licence open |
| 3.7 | Wan 2.1 T2V-1.3B (smaller variant) | F4 (lighter) | Apache-2.0 (verified) | Not seen | Candidate for the lighter tier; no image-to-video at this size (open) |
| 3.8 | CogVideoX-2B | F4 | Apache-2.0 incl. transformer and VAE (verified) | Not seen | Candidate only if its T5 encoder copy's licence is clean (open) |
| 3.8 | CogVideoX-5B, CogVideoX-5B-I2V, CogVideoX 1.5 | F4, F5b | CogVideoX LICENSE (custom; verified tag "other") | Commercial use needs registration (reported) | **Excluded by default rule** |
| 3.9 | LTX-Video 2B 0.9.5 | F4, F5b | Open RAIL-M 2025-03-05 (verified file) | Not seen | Only if P4-Q15 allows OpenRAIL |
| 3.9 | LTX-Video 0.9, 0.9.1 | — | RAIL-M, academic or research only (verified file) | — | **Excluded** (non-commercial) |
| 3.9 | LTX-Video 0.9.6 and later, LTX-2 | — | LTXV Open Weights License; paid licence at ≥ US$10M revenue (verified file) | — | **Excluded** (revenue-limited) |
| 3.10 | LaMa (big-lama) | F3c removal | Apache-2.0 (reported) | Not seen; hosted on a third-party HF repo and Google Drive | Candidate; licence and official hosting open |
| 3.11 | SAM 2.1 (tiny/small/base+/large) | F3c click-to-select | Apache-2.0, code and checkpoints (verified) | Not seen | Candidate |
| 3.11 | SAM 3 / 3.1 | — | SAM License (custom) | Yes (reported) | **Excluded by default rule** (custom licence, gated) |
| 3.12 | GFPGAN v1.4 + facexlib helpers | F3b | Apache-2.0 (verified, code); helper weights open | Not seen | Candidate; third-party exceptions, helper weights and training-data question open |
| 3.13 | Real-ESRGAN x4plus | F3d | BSD-3-Clause (verified, repo) | Not seen | Candidate; already used by Phase 3 `ai_deblur` |
| 3.14 | RIFE 4.25 (Practical-RIFE) | chaining (§3.5 of plan) | MIT, code and weights (verified) | Not gated; Google Drive / Baidu hosting | Candidate; official allow-listed hosting open |
| — | HunyuanVideo, SD 3.5, FLUX.1/2 [dev], FLUX.2 [klein] 9B, CodeFormer | — | territory-, revenue- or non-commercial-limited (plan §3.2) | — | **Excluded** (unchanged from the plan) |

### 3.2a Distribution and output questions per candidate (desk state, 2026-12-16)

The numbers refer to the eight questions in §3.1.
- "Std. Apache §4" means that the standard Apache-2.0 text permits redistribution if a copy of the licence, the NOTICE file (if any) and change notices go with it. Whether the copy at the pinned revision is the unmodified standard text, and whether the card, the repository or a gate adds terms, stays **open** until G0 reads and hashes it.
- "Not read" means the desk check did not read a statement on that question. It is not a "no", and it is not a "yes".

At this desk stage **every distribution method is blocked for every candidate**, because no record is complete. The table shows what G0 has to resolve.

| Candidate | 1 Commercial use | 2 Redistribution | 3 Bundling | 4 Mirroring | 5 Direct official download | 6-7 Outputs (licensor's position) | 8 Conditions to pass on |
|---|---|---|---|---|---|---|---|
| FLUX.1 [schnell] | Apache-2.0; card: "personal, scientific, and commercial purposes" (verified) | Std. Apache §4; gate terms may add conditions: **open** | **open** (gate terms, components) | **open** (gate terms) | **gated** (P4-Q18) | Not read: **open**. The commercial-use sentence is about the model, not a grant of output ownership | Apache notices; gate terms |
| FLUX.2 [klein] 4B | Apache-2.0 (verified wording) | Std. Apache §4; any use policy on the card to read: **open** | **open** | **open** | No gate seen (re-check logged out) | Not read: **open** | Apache notices; components |
| SDXL base / inpainting | Open RAIL++-M with use restrictions (P4-Q15); card "research purposes only": **open** | Permitted only with the use restrictions passed on as enforceable terms (reported; licence §§ to read): **open** | Same; app terms would have to carry the restrictions: **open** | Same: **open** | No gate seen | Licensor reported to claim no rights in outputs, with uses still bound by the restrictions (reported; to read) | Attachment A restrictions; licence copy; notice of modified files |
| Wan 2.2 TI2V-5B, Wan 2.1 T2V-1.3B | Apache-2.0 (verified) | Std. Apache §4; `LICENSE.txt` "further terms": **open** | **open** | **open** | No gate seen | "We claim no rights over the your generated contents" (verified, card): the licensor **claims no rights**; this is not a grant of ownership | Apache notices; `LICENSE.txt` responsible-use terms; umT5 record |
| CogVideoX-2B | Apache-2.0 for the transformer and VAE (verified); the T5 copy's licence is **open**, so the whole pipeline is blocked | **open** (T5) | **open** (T5) | **open** (T5) | No gate seen | Not read: **open** | Apache notices; T5 record |
| LTX-Video 2B 0.9.5 | Open RAIL-M 2025-03-05, not purpose-limited (verified file); P4-Q15 | With Attachment A passed on (to read): **open** | **open** | **open** | No gate seen | Output clause to read: **open** | Attachment A restrictions; licence copy |
| LaMa (big-lama) | Licence reported only: **open** | **open** | **open** | **open** | Official weights on a third-party HF account and Google Drive: **open** (plan §4.4 allow-list) | Not read: **open** | Not known |
| SAM 2.1 | Apache-2.0, code and checkpoints (verified) | Std. Apache §4 | Std. Apache §4, to confirm | Std. Apache §4, to confirm | Meta download links (to pin) | Not read: **open** | Apache notices; `LICENSE_cctorch` only if that extension is used |
| GFPGAN v1.4 + facexlib helpers | Code Apache-2.0 (verified); weights reported; third-party exceptions and FFHQ question: **open** | **open** | **open** | **open** | GitHub releases (official) | Not read: **open** | Apache notices; helper-weight licences; dataset question for the owner |
| Real-ESRGAN x4plus | Code BSD-3-Clause (verified); weights reported | BSD-3 permits with notice; weight terms to confirm | Same, to confirm | Same, to confirm | GitHub release (official) | BSD-3 is silent on outputs | Copyright notice, disclaimer, no-endorsement clause |
| RIFE 4.25 | MIT, code and weights (verified) | MIT permits with notice | MIT permits with notice | MIT permits with notice. A self-hosted mirror would solve the hosting problem, but is itself a distribution method that needs an owner decision and a plan change (plan §4.4) | Google Drive / Baidu: not allow-listed: **open** | MIT is silent on outputs | Copyright and permission notice |

### 3.2b Component inventory: records required per candidate

Each line below is a separate licence record (template). Tokenizer files are listed because they can come from a different repository or carry a different licence than the model that uses them.

| Candidate | Records required |
|---|---|
| FLUX.1 [schnell] | transformer; T5-XXL v1.1 encoder copy; T5 tokenizer; CLIP ViT-L/14 encoder copy; CLIP tokenizer; autoencoder (VAE) |
| FLUX.2 [klein] 4B | transformer; text encoder and its tokenizer (to identify from the pinned `model_index.json`); VAE |
| SDXL base / inpainting | base UNet; inpainting UNet; VAE (and any replacement VAE separately); CLIP ViT-L encoder and tokenizer; OpenCLIP ViT-bigG encoder and tokenizer; the invisible-watermark library if the pipeline uses it |
| Wan 2.2 TI2V-5B | DiT weights; Wan 2.2 VAE; umT5-XXL encoder copy; umT5 tokenizer |
| Wan 2.1 T2V-1.3B | DiT weights; Wan VAE; umT5 encoder copy; tokenizer |
| CogVideoX-2B | transformer; VAE; T5 encoder copy (from `CogVideoX-5b`: open); T5 tokenizer |
| LTX-Video 2B 0.9.5 | transformer; VAE; T5 encoder copy; tokenizer |
| LaMa | big-lama generator checkpoint; any ONNX export (separately) |
| SAM 2.1 | the chosen checkpoint; the optional `cc_torch` extension, if used |
| GFPGAN v1.4 | GFPGAN weights; `detection_Resnet50_Final.pth`; `parsing_parsenet.pth`; Real-ESRGAN background upsampler, if used |
| Real-ESRGAN x4plus | `RealESRGAN_x4plus.pth` |
| RIFE 4.25 | the flownet weights of the chosen version |
| Safety classifier (plan §5.7) | its own model, encoder and tokenizer records, once a candidate is named |
| Runtime libraries | one record each (§3.15), including the NVIDIA CUDA libraries inside the PyTorch wheels (their redistribution terms block bundling until read) and, if evaluated, the Windows App SDK / Windows ML runtime and each execution provider |

### 3.3 FLUX.1 [schnell] (Black Forest Labs)

1. **Sources:** model `https://huggingface.co/black-forest-labs/FLUX.1-schnell` (official); code `https://github.com/black-forest-labs/flux` (official reference code; to confirm at G0) or the Diffusers `FluxPipeline`.
2. **Version to evaluate:** the `main` revision at G0, pinned by commit; the original BF16 weights. Quantised variants only from the official publisher or made by us locally.
3. **Code licence:** Diffusers Apache-2.0 (reported); BFL reference code licence to verify.
4. **Weight licence:** Apache-2.0. Verified (official page): "Released under the `apache-2.0` licence, the model can be used for personal, scientific, and commercial purposes."
5. **Components:** T5-XXL v1.1 text encoder (Google; Apache-2.0 reported), CLIP ViT-L/14 text encoder (OpenAI; MIT reported), the autoencoder in the repo. Each copy's licence at its pinned revision: **open**.
6. **Commercial use, distribution and outputs:** commercial use of the model permitted by Apache-2.0 (verified card wording). Distribution questions and the licensor's position on outputs are in §3.2a; the card's commercial-use sentence is not read as a grant of output ownership.
7. **Account or token:** **gated**. Verified: "You need to agree to share your Hugging Face information to access this model." P4-Q18.
8. **Download and storage (estimate):** about 12B parameters in BF16 for the transformer (≈24 GB) plus T5-XXL (≈9-10 GB) and CLIP and VAE (<1 GB): roughly 33-35 GB. To measure.
9. **Runtime:** PyTorch with CUDA; Diffusers, Transformers, SentencePiece, Accelerate (versions pinned in G0).
10. **Windows / CUDA / RTX 5070 Ti:** depends on a PyTorch build for sm_120 (CUDA 12.8+; reported). Unverified on Windows Blackwell.
11. **VRAM and RAM (estimate):** BF16 does not fit in 16 GB without offloading or FP8/NF4 quantisation; with model CPU offload, peak VRAM estimated at 12-16 GB and system RAM at 25-35 GB, which is close to the 31.1 GB available. High OOM risk; to measure.
12. **Execution paths:** CUDA. CPU impractical. DirectML not available without custom export.
13. **Maintenance:** official repository active (reported); the distilled 1-4-step model is stable.
14. **Limitations and exclusion reasons:** gated (P4-Q18); memory pressure on 16 GB VRAM and 31 GB RAM; no official inpainting variant under Apache-2.0 (FLUX.1 Fill [dev] is non-commercial).

### 3.4 FLUX.2 [klein] 4B (Black Forest Labs)

1. **Sources:** `https://huggingface.co/black-forest-labs/FLUX.2-klein-4B` (official).
2. **Version:** `main` at G0, pinned. Not the 9B variant (non-commercial) and not FLUX.2 [dev].
3. **Code licence:** Diffusers Apache-2.0 (reported); any BFL reference code to verify.
4. **Weight licence:** Apache-2.0. Verified: "Open weights available for commercial use under the Apache 2.0 license."
5. **Components:** the text encoder and VAE the pipeline loads: to identify from the pinned `model_index.json` and check one by one (**open**). The model card's safety section names the FLUX Non-Commercial License for the 9B variant; G0 must confirm that no file in the 4B repo falls under it.
6. **Commercial use, distribution and outputs:** commercial use of the model permitted by Apache-2.0 (verified wording); distribution and outputs: §3.2a (outputs not read: open).
7. **Account or token:** no gate text seen (re-check logged out in G0).
8. **Download and storage (estimate):** 4B parameters BF16 ≈ 8 GB plus the text encoder and VAE; roughly 10-18 GB. To measure.
9. **Runtime:** PyTorch with CUDA; Diffusers (a version that includes FLUX.2 support), Transformers.
10. **Windows / CUDA / RTX 5070 Ti:** same sm_120 dependency as 3.3.
11. **VRAM and RAM:** publisher statement (verified): "fits in ~13GB VRAM and is accessible on NVIDIA RTX 3090/4070 and above." Estimate for the reference machine: 13-15 GB VRAM at 1024 px, 16-24 GB RAM. To measure.
12. **Execution paths:** CUDA. CPU impractical.
13. **Maintenance:** newest BFL open-weights line; active (reported).
14. **Limitations:** whether its image-editing mode can serve F2 and F3c fill (open, G0 quality test); the text encoder's licence (open).

### 3.5 SDXL 1.0 base and SDXL inpainting 0.1 (Stability AI; Hugging Face Diffusers team)

1. **Sources:** `https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0`; `https://huggingface.co/diffusers/stable-diffusion-xl-1.0-inpainting-0.1` (both official).
2. **Version:** `main` at G0, pinned; FP16 weights. The refiner is optional and not planned.
3. **Code licence:** Diffusers Apache-2.0 (reported).
4. **Weight licence:** CreativeML Open RAIL++-M (verified tag "openrail++"; the inpainting card links the base repo's `LICENSE.md`). The full text, including the use-restriction attachment: to read and hash in G0.
5. **Components:** OpenCLIP ViT-bigG and CLIP ViT-L text encoders (named on the card; verified); their licences at the pinned copies: **open**. VAE (the original SDXL VAE has a known FP16 overflow; any replacement VAE needs its own record).
6. **Commercial use, distribution and outputs:** the licence grants commercial use with use restrictions (P4-Q15); distribution and outputs: §3.2a. **Open point:** both model cards say "The model is intended for research purposes only" in Direct Use (verified). The licence record must resolve how this wording relates to the licence before any sign-off.
7. **Account or token:** no gate text seen.
8. **Download and storage (estimate):** about 7 GB (FP16) per model, about 14 GB for both.
9. **Runtime:** PyTorch CUDA, Diffusers, Transformers. Mature ecosystem.
10. **Windows / CUDA / RTX 5070 Ti:** sm_120 dependency as above; otherwise widely run on Windows (reported).
11. **VRAM and RAM (estimate):** 8-11 GB VRAM at 1024 px FP16; 12-16 GB RAM.
12. **Execution paths:** CUDA; ONNX/DirectML exports exist in the ecosystem (reported, unverified quality).
13. **Maintenance:** frozen release (2023); widely mirrored.
14. **Limitations:** OpenRAIL (P4-Q15); card wording above; native 1024 px; lower prompt adherence than newer models (reported).

### 3.6 Wan 2.2 TI2V-5B (Wan-AI, Alibaba)

1. **Sources:** `https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B` (official; also a `-Diffusers` repo by the same organisation); code `https://github.com/Wan-Video/Wan2.2` (to confirm).
2. **Version:** `main` at G0, pinned; choose the original or the Diffusers format in G0 and record it.
3. **Code licence:** Apache-2.0 (reported for the GitHub code; to verify).
4. **Weight licence:** Apache-2.0. Verified: "The models in this repository are licensed under the Apache 2.0 License." The full `LICENSE.txt` (which the card says contains further terms): to read and hash.
5. **Components:** Wan 2.2 VAE (in the repo); umT5-XXL text encoder (acknowledged from `google/umt5-xxl`; Apache-2.0 reported): **open** at the pinned copy.
6. **Commercial use, distribution and outputs:** commercial use of the model under Apache-2.0. Card: "We claim no rights over the your generated contents" (verified): the licensor claims no rights, which is not a grant of ownership (§3.1). Responsible-use terms in `LICENSE.txt` to read; distribution: §3.2a.
7. **Account or token:** no gate text seen.
8. **Download and storage (estimate):** about 20-35 GB including the text encoder.
9. **Runtime:** PyTorch CUDA; the Wan code base or Diffusers; possibly FlashAttention (optional; on Windows it may need a source build, which is a risk).
10. **Windows / CUDA / RTX 5070 Ti:** unverified; sm_120 dependency; any custom kernels must work on Windows.
11. **VRAM and RAM:** publisher statement (verified): "can run on a GPU with at least 24GB VRAM (e.g, RTX 4090 GPU)" with model offload and the text encoder on the CPU. The 16 GB reference GPU is below that, so G0 must test FP8 or other quantisation with offloading; third-party reports of 8-12 GB are unverified. RAM estimate 24-32 GB, near the 31.1 GB limit. High OOM risk; to measure.
12. **Execution paths:** CUDA only in practice.
13. **Maintenance:** active (reported).
14. **Limitations:** VRAM below the publisher's minimum; generation time per clip likely several minutes (estimate); 720p 24 fps native output (reported by the card).

### 3.7 Smaller Wan variant: Wan 2.1 T2V-1.3B

1. **Sources:** `https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B` (official).
2. **Version:** `main` at G0, pinned.
3. **Code licence:** Apache-2.0 (reported; the Wan 2.1 GitHub repository to verify).
4. **Weight licence:** Apache-2.0 (verified, same wording as 3.6).
5. **Components:** Wan-VAE; T5/umT5 encoder (licence **open**); optional prompt extension with Qwen models (not used; excluded from the bundle).
6. **Commercial use, distribution and outputs:** as 3.6 (same card wording); §3.2a.
7. **Account or token:** no gate text seen.
8. **Download and storage (estimate):** about 15-20 GB including the text encoder.
9. **Runtime:** as 3.6.
10. **Windows / CUDA / RTX 5070 Ti:** as 3.6.
11. **VRAM:** publisher statement (verified): "requires only 8.19 GB VRAM"; a 5-second 480p clip "in about 4 minutes" on an RTX 4090. Estimate for the 5070 Ti: similar memory, longer time. To measure.
12. **Execution paths:** CUDA.
13. **Maintenance:** stable release.
14. **Limitations:** 480p; text-to-video only at this size; a lighter image-to-video option (for F5b and chaining) needs a separate candidate, for example a 1.3B VACE variant (licence and suitability **open**; not added to the shortlist without review).

### 3.8 CogVideoX (Zhipu AI / THUDM, now `zai-org`)

- **CogVideoX-2B** (`https://huggingface.co/zai-org/CogVideoX-2b`, official):
  - Licence (verified): "The CogVideoX-2B model (including its corresponding Transformers module and VAE module) is released under the Apache 2.0 License."
  - Components: the card's quantisation example loads the T5 text encoder from `THUDM/CogVideoX-5b`, whose transformer is under the CogVideoX LICENSE. The licence of the T5 copy G0 would load is **open**, and blocks the model until resolved (a T5 v1.1 XXL copy under Apache-2.0 from its original publisher may be substitutable; to verify).
  - VRAM, publisher statement (verified): diffusers FP16 "starting from 4GB" with memory optimisations; SAT FP16 "18GB". Estimate on the 5070 Ti: 6-12 GB depending on settings.
  - Output: 720×480, 6 s at 8 fps (reported); text-to-video only.
  - Gate: not seen.
- **CogVideoX-5B and CogVideoX-5B-I2V** (`https://huggingface.co/zai-org/CogVideoX-5b-I2V`): licence tag "other", "released under the CogVideoX LICENSE" (verified). Reported terms: free commercial use only after registering for a basic commercial licence, with a further licence above 1 million visits a month. **Excluded** by the default rule (custom terms with registration and a usage threshold). Plan §3.2's note "CogVideoX only if Wan fails G0 and its licence passes" therefore applies only to the 2B model, which has no image-to-video mode.
- **Note for P4-Q16 and later phases:** the existing Studio capability id `cogvideox` ("CogVideoX image-to-video (local)") describes the 5B-I2V model. If CogVideoX-5B-I2V stays excluded, that capability's future is a G1 question, not decided here.

### 3.9 LTX-Video (Lightricks)

From the official repository `https://huggingface.co/Lightricks/LTX-Video` (verified, per-version licence files):
- 2B 0.9 and 0.9.1: RAIL-M (2024-11-22) with Permitted Purpose "for academic or research purposes only". **Excluded.**
- 2B 0.9.5: **Open RAIL-M (2025-03-05)**, grant not purpose-limited, use restrictions in Attachment A. File `ltx-video-2b-v0.9.5.safetensors`, 6.34 GB (verified). **Evaluable only if P4-Q15 allows OpenRAIL-family weights**, after reading Attachment A.
- 0.9.6 and later (all 0.9.7 and 0.9.8 2B and 13B variants and upscalers): LTX-Video Open Weights License 0.X; entities with "annual revenues of at least $10,000,000" need a paid commercial licence. **Excluded** (revenue-limited). The newer LTX-2 line is reported to use a similar revenue-threshold licence: excluded unless a later review finds otherwise.
- Components of 0.9.5: text encoder (T5 family, licence **open**), VAE in the repo.
- VRAM (estimate) for 2B 0.9.5: 8-12 GB; speed reported as fast relative to other video models (secondary).
- Maintenance: 0.9.5 is a superseded release; the repository's last README change is "over 1 year ago" (verified, relative date).

### 3.10 LaMa (big-lama)

1. **Sources:** code `https://github.com/advimman/lama` (official). Weights: the official README points to `https://huggingface.co/smartywu/big-lama` (a third-party Hugging Face account) and to a Google Drive folder, and says the original Yandex links are dead (verified).
2. **Version:** the `big-lama` checkpoint; pin by SHA-256.
3. **Code licence:** Apache-2.0 (reported by repository metadata services; the fetched page showed a "License" link without its name): **to verify** from the `LICENSE` file at a pinned commit.
4. **Weight licence:** Apache-2.0 (reported by mirrors only): **open**; the authors' own statement on the weights is needed.
5. **Components:** none for inference (a ResNet-based perceptual-loss model is training-only, reported).
6. **Commercial use, distribution and outputs:** depends on items 3-4; all open (§3.2a).
7. **Account or token:** none, but the official weight hosting is a third-party account and Google Drive: **open** against the plan's allow-listed-hosts rule (§4.4).
8. **Download and storage (estimate):** about 200 MB (PyTorch), about 200 MB ONNX (reported).
9. **Runtime:** PyTorch; or ONNX Runtime with a third-party ONNX export (Carve/LaMa-ONNX, Apache-2.0 reported; its own record needed).
10. **Windows / RTX 5070 Ti:** small model; low risk.
11. **VRAM and RAM (estimate):** under 2 GB VRAM; 1-3 GB RAM on CPU at 1-2 MP crops.
12. **Execution paths:** CPU, CUDA, DirectML (via ONNX; to verify).
13. **Maintenance:** research code, not actively maintained (reported); weights stable.
14. **Limitations:** best on moderate masks; the official hosting problem above.

### 3.11 SAM-family segmentation: SAM 2.1

1. **Sources:** `https://github.com/facebookresearch/sam2` (official); checkpoints from Meta's download links named in the README (to pin), or Meta's official Hugging Face repositories (to confirm).
2. **Version:** SAM 2.1 `hiera_tiny` or `hiera_small` for interactive selection (larger variants as a quality comparison).
3. **Code licence:** Apache-2.0 (verified). Third-party notes: demo fonts under SIL OFL 1.1 (not needed); optional `cc_torch` post-processing under BSD-3-Clause (`LICENSE_cctorch`).
4. **Weight licence:** Apache-2.0. Verified: "The SAM 2 model checkpoints, SAM 2 demo code (front-end and back-end), and SAM 2 training code are licensed under Apache 2.0."
5. **Components:** none beyond the checkpoint.
6. **Commercial use, distribution and outputs:** commercial use of the model under Apache-2.0; distribution and outputs: §3.2a.
7. **Account or token:** no gate seen.
8. **Download and storage (estimate):** tiny about 40 MB; large about 900 MB.
9. **Runtime:** PyTorch; an optional CUDA extension (may be skipped, reported); ONNX exports exist in the ecosystem (third-party).
10. **Windows / RTX 5070 Ti:** the optional CUDA extension may not build on Windows; the fallback path must be confirmed.
11. **VRAM (estimate):** under 2 GB (tiny); CPU possible at interactive but slower speed.
12. **Execution paths:** CPU, CUDA; DirectML through a third-party ONNX export (to verify).
13. **Maintenance:** active Meta repository.
14. **Excluded alternative:** SAM 3 and 3.1, under the custom SAM License (reported: licence copy must travel with redistribution, a no-reverse-engineering clause, and terms Meta may change) and gated. Excluded by the default rule.

### 3.12 GFPGAN v1.4 and its helper models

1. **Sources:** `https://github.com/TencentARC/GFPGAN` (official; weights on its GitHub releases); helpers via `https://github.com/xinntao/facexlib` (official).
2. **Version:** GFPGAN v1.4 (`GFPGANv1.4.pth`) with the "clean" architecture, which needs no custom CUDA ops (reported; to verify). The README's quick start names v1.3; both are recorded in G0.
3. **Code licence:** Apache-2.0 (verified: "GFPGAN is released under Apache License Version 2.0"). The `LICENSE` file is reported to list third-party components under their own licences (StyleGAN2 CUDA ops from NVIDIA, DFDNet); G0 must confirm none of them is on the inference path used (**open**).
4. **Weight licence:** Apache-2.0 (reported by mirrors; the official release's statement to verify).
5. **Components (all must have records):**
   - `detection_Resnet50_Final.pth` (RetinaFace face detector) loaded by facexlib: facexlib is MIT (verified); its sources table names Pytorch_Retinaface (MIT) for detection, but does not map this file to that source: **open**.
   - `parsing_parsenet.pth` (face parsing) loaded by facexlib: the sources table names face-parsing.PyTorch (MIT) for parsing, without mapping this file: **open**.
   - Background upsampler: Real-ESRGAN (3.13), optional.
   - Training-only files (StyleGAN2 prior, landmarks, ArcFace) are not needed and are not downloaded.
6. **Commercial use, distribution and outputs:** Apache-2.0 for code and (reported) weights; distribution and outputs: §3.2a (open). **Open question for the owner's legal judgement:** the face models are reported to be trained on FFHQ, a dataset distributed under CC BY-NC-SA. Whether a dataset licence affects weights is unsettled; the record must state it and the owner decides.
7. **Account or token:** none (GitHub releases).
8. **Download and storage (estimate):** about 350 MB GFPGAN plus about 100-200 MB helpers.
9. **Runtime:** PyTorch; `basicsr` (pinned; known compatibility problems with newer torchvision, reported), facexlib.
10. **Windows / RTX 5070 Ti:** low risk if the clean architecture is used; `basicsr` compatibility to verify.
11. **VRAM (estimate):** 1-3 GB; CPU possible but slow.
12. **Execution paths:** CPU, CUDA; ONNX exports exist (third-party).
13. **Maintenance:** largely unmaintained since 2022-2023 (reported); `basicsr` packaging issues.
14. **Limitations:** faces only; invents detail (label "AI-restored"); dataset question above.

### 3.13 Real-ESRGAN x4plus

1. **Sources:** `https://github.com/xinntao/Real-ESRGAN` (official); `RealESRGAN_x4plus.pth` from its v0.1.0 GitHub release.
2. **Version:** `RealESRGAN_x4plus.pth` as used by Phase 3 (`~/.cache/aikinz/RealESRGAN_x4plus.pth`, loaded through `spandrel`). The SHA-256 reported by a mirror (`4fa0d389…82f1`) must be checked against the official release asset in G0, not taken from the mirror.
3. **Code licence:** BSD-3-Clause (verified, repository sidebar).
4. **Weight licence:** BSD-3-Clause (reported by mirrors; same repository; to confirm the release states no other terms).
5. **Components:** none.
6. **Commercial use, distribution and outputs:** BSD-3-Clause allows commercial use and redistribution with notice; it is silent on outputs (§3.2a).
7. **Account or token:** none.
8. **Download and storage:** about 64 MB (estimate).
9. **Runtime:** PyTorch + `spandrel` (already used by Phase 3); ONNX exports exist.
10. **Windows / RTX 5070 Ti:** already part of the Phase 3 tool chain on this machine (the Phase 3 capability shows "available" only with its files present).
11. **VRAM (estimate):** 1-4 GB depending on tile size.
12. **Execution paths:** CPU, CUDA, DirectML via ONNX (to verify).
13. **Maintenance:** stable, little recent activity (reported).
14. **Limitations:** invents detail (label "AI-enhanced"). Phase 3's `ai_deblur` labelling is unchanged by Phase 4 (plan §2.2).

### 3.14 RIFE 4.25 (Practical-RIFE)

1. **Sources:** code `https://github.com/hzwer/Practical-RIFE` (official). Weights: per-version links to Google Drive and Baidu Netdisk in the README (verified), for example "4.25 - 2024.09.19", recommended by default. A Hugging Face repository `hzwer/RIFE` appears in search results; whether it is the author's official upload of 4.25 is **open**.
2. **Version:** 4.25 (and 4.26 for comparison).
3. **Code licence:** MIT (verified).
4. **Weight licence:** MIT. Verified: "The content of these links is under the same MIT license as this project."
5. **Components:** none.
6. **Commercial use, distribution and outputs:** MIT allows commercial use and redistribution with notice; it is silent on outputs (§3.2a).
7. **Account or token:** none; but Google Drive has download quotas and is not an allow-listed host (plan §4.4): **open**. Options for G0: an official Hugging Face upload by the author, or an owner-downloaded file verified by SHA-256.
8. **Download and storage (estimate):** tens of MB.
9. **Runtime:** PyTorch.
10. **Windows / RTX 5070 Ti:** low risk.
11. **VRAM (estimate):** 1-3 GB at 1080p.
12. **Execution paths:** CPU (slow), CUDA; NCNN/Vulkan ports exist (third-party, not planned).
13. **Maintenance:** maintained by the author (reported).
14. **Limitations:** interpolation artefacts on fast motion; used only for smoothing chained clips.

### 3.15 Runtime libraries (each needs a record, plan §3.3 item 4)

PyTorch (BSD-style), torchvision, Diffusers (Apache-2.0), Transformers (Apache-2.0), Accelerate (Apache-2.0), SentencePiece (Apache-2.0), safetensors (Apache-2.0), ONNX Runtime (MIT), `spandrel` (MIT), `basicsr` and `facexlib` (Apache-2.0 / MIT), NVIDIA CUDA runtime libraries shipped in PyTorch wheels (NVIDIA EULA terms; redistribution conditions to review, and bundling blocked until they are read), and, only if P4-Q17 leads to its evaluation, the Windows App SDK / Windows ML runtime and each execution provider it uses (Microsoft and vendor terms; to read). All licences listed here are **reported**; G0 pins versions, reads each licence, and flags any copyleft or redistribution condition. The 14-day rule for new releases applies (plan §3.1 item 7).

## 4. Reference-machine benchmark protocol

### 4.1 Reference snapshot and what is re-measured

The plan's snapshot (§1.5, read 2026-12-16) is a **starting point only**:
- Windows 11 Home (OS build reported as 10.0.26300);
- AMD Ryzen 7 7800X3D, 8 cores;
- 31.1 GB RAM;
- NVIDIA GeForce RTX 5070 Ti, 16,303 MiB VRAM, compute capability 12.0, driver 610.88;
- 704 GB free on C:;
- ONNX Runtime 1.32 (CPU provider only); PyTorch, Diffusers and keyring not installed.

At the start of G0, and again at the start of each benchmark day, record (template §1):
- OS edition, version and build; Windows update state; power plan; whether the machine is on AC power;
- CPU model, cores and threads, current clock behaviour; BIOS version; memory size, speed and slots;
- GPU name, VRAM, driver version, CUDA driver version (`nvidia-smi`), power limit, temperature at idle;
- free disk space on the model drive, and the drive type (NVMe or SATA);
- installed Python, PyTorch, CUDA toolkit (bundled in the wheel), Diffusers, Transformers, ONNX Runtime and their providers;
- other GPU users (browser, games, the Studio itself) closed; background tasks noted.

Any change between days (a driver update, a Windows update) is recorded, and the affected benchmarks are repeated. No driver is installed or updated as part of G0 without its own owner approval.

### 4.2 Run conditions

- Throwaway environment outside the repository (plan §8 G0); network off during runs, except for the approved downloads.
- Each configuration: one warm-up run (discarded), then 5 measured runs with fixed seeds (seeds 1-5). Report the median and the maximum; report all five raw values in the appendix.
- Cold load: the first load after a reboot. Warm load: a second load in a new process without a reboot. Both are recorded.
- No other heavy application running. GPU temperature at start below 50 °C (recorded).
- Each run in a separate process, so memory is fully released between runs.
- The same runs are repeated inside the AppContainer worker once §5's isolation tests make that possible; results inside and outside are reported side by side.

### 4.3 Metrics and how each is measured

| Metric | Method | Unit |
|---|---|---|
| Model load time | wall-clock from process start to "ready" (weights on the device), cold and warm | s |
| Generation time | wall-clock per image, per clip, per upscale, per interpolation; plus steps per second where relevant | s |
| Peak VRAM | `nvidia-smi --query-gpu=memory.used --format=csv -lms 100` sampled during the run, minus the idle baseline; plus `torch.cuda.max_memory_allocated` and `max_memory_reserved` in-process | MiB |
| Process dedicated GPU memory | Windows counter `\GPU Process Memory(pid_<pid>*)\Dedicated Usage`, sampled every 500 ms; checked against a known allocation before use (§4.5) | MiB |
| Shared GPU memory usage | Windows counters `\GPU Process Memory(pid_<pid>*)\Shared Usage` and `\GPU Adapter Memory(*)\Shared Usage`, sampled every 500 ms. An increase is recorded as "increased shared GPU memory usage". It may come from the driver placing allocations in system memory, but it is not treated as proof of paging or spill unless G0 validates that meaning on the reference machine. The abort threshold of §4.5 and §5.1 applies either way | MiB |
| Limits in force | the margin M and budget B of §5.1; for capped tests the allocator limit, O_max and the Job Object commit limit of §4.5 (each with its type) | MiB |
| Peak system RAM | peak working set of the process (sampled every 100 ms) and the system commit charge peak | MiB |
| CPU utilisation | per-process CPU % sampled every 500 ms; mean and peak | % of all cores |
| GPU utilisation | `nvidia-smi` utilisation sampled every 100 ms; mean | % |
| Disk and download size | bytes downloaded (from the download log) and bytes on disk after install, per model and per component | GB |
| Output resolution | measured on the output file (image header; `ffprobe` for video) | px |
| Video duration and frame rate | `ffprobe`: duration, frame count, average and real frame rate | s, fps |
| Quality | §4.8 rubric, owner-judged under the §4.7 blind procedure | score 1-5 |
| Failure rate | failed runs / attempted runs, per configuration | % |
| OOM behaviour | §4.5 | pass / fail / not attempted (with reason) |

The measurement scripts themselves are part of the G0 environment and are listed with their versions in the report.

### 4.4 Configurations per capability (the "ladder")

Each model is run at a ladder of settings, smallest first. Before each step the runner compares the step's expected need with the budget B of §5.1. The expected need is extrapolated from the measured peaks of the previous steps, or for the first step taken from the publisher's statement plus 25 %. A step whose expected need exceeds B is **not run**; it is recorded as "not attempted: over budget". A step that fails for memory ends the ladder for that mode (§4.5).
- Images (F1/F2): 512², 768², 1024², 1024×576 and 576×1024; the model's default steps and a "fast" setting.
- Video (F4/F5b): the model's native resolution and length; then the next lower resolution; frame counts at native, half and (if supported) double.
- Restoration, removal, upscaling (F3b/F3c/F3d): input sizes 1 MP, 4 MP, 12 MP and 24 MP (using the app's tiling or crop-and-composite, plan §2.1 item 2); upscaling ×2 and ×4.
- Interpolation (RIFE): 720p and 1080p, ×2 frame rate, 10 s of video.
- Low-memory modes, each recorded separately with its quality impact: FP16/BF16; FP8 or INT8 quantisation (from the official publisher or made locally); NF4 only if a licence-clean path exists; model CPU offload; sequential CPU offload; VAE tiling and slicing; attention slicing; text encoder on the CPU. Each mode's VRAM, RAM, time and quality are compared with the full-precision result.

### 4.5 Memory-limit and out-of-memory behaviour (contained; revised in revision 3)

**Purpose.** To show that a model which needs more memory than it is given fails cleanly, inside its own process, and leaves the machine usable. It is **not** a test of how the GPU, the driver or Windows behave when the whole GPU runs out of memory. No test deliberately exhausts the GPU's total memory, deliberately pushes allocations into shared system memory, or deliberately provokes a driver timeout, a GPU reset or a system-wide failure.

**What the available limits are, and what they are not** (verified, official documentation, read 2026-12-16):
- PyTorch `torch.cuda.memory.set_per_process_memory_fraction`: "The fraction is used to limit an caching allocator to allocated memory on a CUDA device"; beyond it the allocator raises "an out of memory error in allocator" (PyTorch 2.15 documentation). It limits **PyTorch's CUDA caching allocator**, not the process's total GPU memory.
- ONNX Runtime CUDA execution provider `gpu_mem_limit`: "This size limit is only for the execution provider's arena. The total device memory usage may be higher." It limits **that provider's arena**, not the process.
- Neither is a hard process-wide VRAM limit, and this document never calls them one. Neither protects against every CUDA allocation.

**CUDA memory that can lie outside the controlled allocator** (assessment; G0 measures what it can):
- the CUDA context and the loaded kernel modules, which grow as new kernels load;
- libraries that call the CUDA allocation functions directly: custom CUDA extensions, some attention or quantisation kernels, TensorRT, or a second GPU runtime in the same process;
- PyTorch with the `cudaMallocAsync` backend selected (whether the fraction applies to it is not confirmed, so the test requires the native allocator);
- in ONNX Runtime, everything outside the arena. The documentation confirms the total "may be higher". It also says `cudnn_conv_use_max_workspace` can raise peak memory "by a factor (sometimes a few GBs)". Where CUDA-graph capture memory is allocated is not confirmed;
- driver and Windows display-model allocations.

(PyTorch's cuBLAS workspaces come from the caching allocator by default, according to the same documentation.)

**Containment must be demonstrated before a deliberate capped OOM test.** For each model, mode and execution path:
1. **Allocation path fixed and recorded.**
   - PyTorch: the native caching allocator only (no `cudaMallocAsync` backend), with the imported modules listed, no custom CUDA extension on the model's path, and no second GPU runtime in the process.
   - ONNX Runtime CUDA: `cudnn_conv_use_max_workspace` = 0, CUDA graphs off and `arena_extend_strategy` = `kSameAsRequested`. G0 must also find a way to measure the arena separately from the rest; until it does, ONNX Runtime capped OOM tests are **not attempted**.
   - DirectML and Windows ML providers have no documented equivalent and are **not OOM-tested**.
2. **A per-process measurement that works.** The process's own dedicated GPU memory is read from the Windows counter `\GPU Process Memory(pid_<pid>*)\Dedicated Usage`. `nvidia-smi` per-process figures can be unavailable under the Windows display driver model (reported). Before use, the counter is checked against a known allocation of 1 GiB well inside the budget. If it does not track that allocation within 128 MiB, containment cannot be shown.
3. **Overhead outside the allocator measured.** At every successful ladder step, overhead = process dedicated usage − allocator-reserved memory (`torch.cuda.memory_reserved()`). O_max is the largest value. The overhead must be stable: its range across the steps is at most 256 MiB. If not, containment is not shown.
4. **The budget must hold with the overhead included.** cap = B − O_max − 512 MiB, where B and the margin M come from §5.1. If the cap is not larger than the allocator-reserved memory of the largest successful step, the over-budget step would not be over budget, and the test is pointless.

If any item cannot be established, the result is **"not attempted: no adequate containment"**. For gating that is treated like inconclusive, so the model's OOM behaviour stays unproven. **A failed containment precondition is never worked around by lowering the margin M, the budget B or the 512 MiB headroom.**

**Further containment for the capped test:**
- **Allocator limit** set before the model loads: `set_per_process_memory_fraction(cap / total)`. It is recorded as an allocator limit, with its value.
- **System memory: a Job Object commit limit.**
  - Limit type: `JOB_OBJECT_LIMIT_PROCESS_MEMORY` in `JOBOBJECT_EXTENDED_LIMIT_INFORMATION`, whose `ProcessMemoryLimit` is "the limit for the virtual memory that can be committed by a process" (verified, official page). It limits **committed virtual memory**, not physical RAM.
  - The value:
    - H = system commit headroom at idle = commit limit − committed bytes (`\Memory\Commit Limit`, `\Memory\Committed Bytes`);
    - P = the test process's peak committed memory at the largest successful ladder step (the process's peak private commit, cross-checked with the job's `PeakProcessMemoryUsed`);
    - limit L = min(1.5 × P, H − 4 GiB).
    If L is less than P + 1 GiB, there is not enough headroom, and the test is **not attempted**. If the commit limit changes during the test (a system-managed page file can grow), the change is recorded.
  - Proof the limit applies to the intended process:
    - the process is created suspended, assigned to the job, and only then resumed;
    - `QueryInformationJobObject(JobObjectExtendedLimitInformation)` is read back, showing `LimitFlags` with `JOB_OBJECT_LIMIT_PROCESS_MEMORY` and `ProcessMemoryLimit` = L;
    - `IsProcessInJob` for that process and job is true, and `JobObjectBasicProcessIdList` contains its process ID;
    - after the run, `PeakProcessMemoryUsed` is recorded.
    With the plan's nested jobs, every job's limits in the chain are recorded; the strictest one applies.
  - **Available physical RAM** is a separate metric, monitored throughout, with its own abort threshold (below).
- **The sysmem-fallback setting is read, never changed.** The NVIDIA driver's "CUDA - Sysmem Fallback Policy" is reported to be a driver setting that can let CUDA allocations use system memory instead of failing. It is recorded, and changed only with its own owner approval.
- **Timeout** per run: 3 × the duration of the last successful ladder step, and at least 120 s.

**Procedure.**
- The over-budget configuration is the next ladder step after the largest one that succeeded, run **under the allocator limit and the job limit**. The expected result is a clean allocator out-of-memory error inside the process.
- One attempt per model, mode and path. A failed or inconclusive OOM test is never repeated the same day.

**Stopping conditions.** The runner kills the test process (only that process, by its id) as soon as any of these occurs:
- free VRAM falls below the margin M;
- the process's dedicated GPU usage exceeds cap + O_max + 256 MiB (growth outside the allocator);
- shared GPU memory usage of the process rises more than 256 MiB above idle. This is a conservative threshold; the rise is not assumed to prove paging or spill unless G0 validates that meaning on the reference machine;
- available physical RAM falls below 4 GiB, or system commit charge exceeds 90 % of the commit limit;
- the timeout;
- GPU temperature above 85 °C;
- a new Display or `nvlddmkm` event in the System log;
- display stutter or an unresponsive desktop reported by the owner.
A stop on any condition makes the result **inconclusive**.

**Restoring VRAM and RAM.**
1. The test process ends: normally after its error, or killed by the runner.
2. Within 10 s, VRAM must be back to the idle baseline within 256 MiB, and system RAM within 500 MB.
3. If not: wait 60 s, then list GPU processes. Only processes the test started may be ended.
4. If memory is still not back, no further GPU test runs until a reboot. The reboot and its result are recorded.

**Pass** (unchanged, not weakened):
- the process reports a clear out-of-memory error, with no hang beyond the timeout, no blue screen and no driver reset;
- VRAM returns to the idle baseline within 10 s, and system RAM to within 500 MB;
- a following normal run succeeds without a reboot;
- the error maps to the plan's "unavailable / failed" states (plan §4.5) with a clear reason.

**If Windows reports a driver timeout (TDR), a GPU reset, a freeze or a hang:**
1. The configuration is a **fail**, and the model is marked "not safe at this tier". Higher configurations of that model are "not attempted".
2. All G0 GPU testing stops for the day.
3. Evidence is collected without retrying:
   - the System log entries (for example Display event 4101 and `nvlddmkm` events), exported;
   - the list of any new live kernel reports under `C:\Windows\LiveKernelReports`;
   - for a hard freeze, a note of the forced restart.
4. The machine is rebooted, and the idle snapshot of §4.1 is retaken before any further work.
5. No OOM test on that model resumes until the event has been independently reviewed.

**An OOM test is not attempted when:**
- containment is not demonstrated (above);
- the margin M is not available at idle;
- the job limit would leave less than P + 1 GiB;
- another GPU user is running (a game, a video call, a browser playing video), or unsaved work is open;
- a TDR or GPU reset occurred earlier that day;
- the machine is not on AC power, or the GPU is above 60 °C at idle;
- the driver or Windows build changed since the day's snapshot.
"Not attempted" is recorded with its reason. For gating it is treated like "inconclusive" (fail).

### 4.6 Fixed test set (version TS-1, draft)

**Status.** TS-1 is a **draft**. The owner approves the final test-set version before G0 starts. Every G0 result names the version it used, and any later change makes a new version (TS-2, and so on) with the owner's approval. Values marked ‡ are filled in from the pinned model card or pipeline before approval. A version cannot be approved while any ‡ is empty, and no G0 run uses an unfilled value.

**Common rules for every generative run.**
- Seeds 1, 2, 3, 4 and 5, one output per seed (batch size 1), using a CPU random generator (`torch.Generator("cpu").manual_seed(seed)`). The CPU generator keeps the initial noise the same across devices and runs. The same seed in two different models does **not** give comparable noise; seeds are for reproducibility within a model.
- Precision: BF16 for FLUX and Wan, FP16 for SDXL, CogVideoX and LTX, unless the pinned card says otherwise (‡). VAEs are run as the pinned pipeline runs them, with no replacement VAE (a replacement would need its own record).
- Scheduler: the pinned pipeline's default, recorded by class name and configuration.
- Negative prompt: empty, for models that accept one.
- Text-encoder maximum length: the pipeline default (‡ recorded).
- Output files: images as PNG with no text chunks; video as a PNG frame sequence plus an H.264 MP4 encoded by the fixed command `ffmpeg -framerate <fps> -i %05d.png -c:v libx264 -crf 16 -preset slow -pix_fmt yuv420p -map_metadata -1 out.mp4`. The `ffmpeg` version is recorded.
- Every output, every input and every mask is recorded with its SHA-256 in the run manifest (§4.7).

**Two kinds of comparison.**
- **Common settings.** All models run the same prompt, size, frame count and seeds, so that speed and quality can be compared directly. Step count and guidance stay model-native, because distilled models do not work at other step counts. A model that cannot run a common setting is left out of that comparison and marked "not comparable". The setting is never changed to fit it.
- **Native settings.** Each model runs at the size, length, steps and guidance its publisher recommends. This measures each model at its best and is the basis for the per-model performance figures.

#### 4.6.1 Text to image: prompts P01-P12

| Id | Prompt (exact string) |
|---|---|
| P01 | A photograph of a smiling middle-aged woman holding a ceramic coffee mug with both hands, sitting by a window in soft morning light, shallow depth of field, natural skin texture. |
| P02 | A photograph of three friends standing side by side on a park path in autumn, all three looking at the camera and laughing, full bodies visible, golden afternoon light. |
| P03 | A studio product photograph of matte black over-ear headphones on a plain light grey background, soft shadow underneath, centred, sharp focus. |
| P04 | A wide landscape photograph of a mountain lake at sunset, orange and purple sky reflected in calm water, pine trees along the shore. |
| P05 | A city street at night after rain, neon shop signs reflected on the wet pavement, a few pedestrians with umbrellas, cinematic photograph. |
| P06 | A bright Scandinavian living room with a grey sofa, a wooden coffee table, a large window and a potted plant, architectural photograph with straight vertical lines. |
| P07 | A cheerful cartoon fox wearing a red scarf, sitting on a tree stump in a forest, flat colours, clean outlines, children's book illustration. |
| P08 | A watercolour painting of a small fishing harbour with colourful boats and houses, loose brush strokes, white paper visible at the edges. |
| P09 | A minimalist poster with the exact text "AI KINZ" in large bold white capital letters centred on a deep blue background, no other text. |
| P10 | An overhead photograph of a wooden table with a bowl of ramen, chopsticks, a small plate of dumplings and a glass of tea, natural daylight. |
| P11 | A macro photograph of a red rose petal covered in water droplets, each droplet catching the light, dark blurred background. |
| P12 | An abstract geometric pattern of interlocking hexagons in teal, orange and cream, flat vector style, symmetrical. |

| Setting | Common | Native |
|---|---|---|
| Size | 1024×1024 for all; also 1024×576 and 576×1024 (ladder) | the publisher's recommended size (‡) |
| FLUX.1 [schnell] | 4 steps, guidance 0.0, max sequence length 256 (card example; ‡ confirm) | same |
| FLUX.2 [klein] 4B | steps and guidance from the pinned card (‡) | same |
| SDXL base 1.0 | 30 steps, guidance 7.0 (protocol choice) | the card's example values (‡) |

#### 4.6.2 Owner photos IMG01-IMG10 (inputs for F2, F3, F5b)

- Chosen by the owner at the start of G0, one per role: IMG01 portrait (one person, face and hands visible); IMG02 group (three or more people); IMG03 old or damaged photo; IMG04 low-resolution photo (long edge at most 800 px); IMG05 photo with one clearly unwanted object; IMG06 photo with visible text (a sign or label); IMG07 landscape; IMG08 interior; IMG09 product shot; IMG10 pet.
- `Testing123.mp4`, and any frame from it, are never used.
- **Preparation**, by a fixed script whose SHA-256 is recorded:
  - convert to 8-bit sRGB PNG;
  - remove all metadata, including EXIF location data;
  - for F2 and F5b, resize so that the long edge is 1024 px (Lanczos), then centre-crop each side down to a multiple of 64.
  The original and the prepared file are both hashed. The originals stay on the owner's machine; no photo is committed to the repository, only its hashes.

#### 4.6.3 Image to image: tasks E01-E05

| Id | Input | Instruction / prompt (exact string) |
|---|---|---|
| E01 | IMG01 | Change the background to a sunny beach; keep the person, their face, clothes and pose unchanged. |
| E02 | IMG07 | Turn this into a winter scene with snow on the ground and on the trees; keep the composition unchanged. |
| E03 | IMG08 | Repaint the walls light green; keep all furniture and the room layout unchanged. |
| E04 | IMG09 | Render this product as a watercolour illustration on white paper, keeping its shape recognisable. |
| E05 | IMG10 | Make the photo look as if it was taken at golden hour, with warm low sunlight from the left. |

Settings:
- FLUX.1 [schnell] and SDXL base: their image-to-image pipelines with strength 0.6. FLUX uses 4 steps and guidance 0.0; SDXL uses 30 steps and guidance 7.0.
- FLUX.2 [klein] 4B: its reference-image editing mode, with steps and guidance from the pinned card (‡); strength does not apply.
- All models use the prepared 1024-px inputs and seeds 1-5. The instruction string is the prompt.

#### 4.6.4 Removal and fill: tasks R01-R05 and canvas extension X01

| Id | Input | Mask band (share of pixels) | Task | Fill prompt (diffusion models only; LaMa takes none) |
|---|---|---|---|---|
| R01 | IMG05 | small, 1-3 % | remove the unwanted object | "empty background matching the surroundings" |
| R02 | IMG02 | medium, 5-15 % | remove the person at one edge of the group | "empty background matching the surroundings" |
| R03 | IMG06 | small, 1-3 % | remove the visible text, keeping the surface it was on | "plain surface matching the surroundings, no text" |
| R04 | IMG07 | large, 20-35 % | remove a large object (a building, a vehicle or a tree) | "natural landscape matching the surroundings" |
| R05 | IMG08 | medium, 5-15 % | remove one piece of furniture | "empty floor and wall matching the room" |
| X01 | IMG07 | the new area only | extend the canvas by 25 % of its width on the right | "continue the landscape naturally" |

- **Masks:** drawn once by the owner in any free editor (tool and version recorded), as 8-bit greyscale PNG at the prepared image's size, 255 = replace and 0 = keep. They are dilated by 8 px with the fixed script. The mask's share of pixels must fall inside the band; if not, it is redrawn before approval. Each mask's SHA-256 is part of the test-set version.
- **LaMa:** the image and the mask at full input size, padded to a multiple of 8. Above 2 MP, a crop around the mask's bounding box plus a 25 % margin (at least 256 px), composited back (plan §2.1 item 2).
- **SDXL inpainting 0.1:** the same crop, resized to a long edge of 1024 px; 30 steps, guidance 8.0, strength 0.99 (protocol choice; ‡ compare with the card); seeds 1-5.
- **FLUX.2 [klein] 4B:** only if its pinned card shows a masked-editing or fill mode (‡; open per §3.4). Otherwise it is "not applicable" for R and X.
- X01 runs only on models with a fill mode (not LaMa).

#### 4.6.5 Restoration and upscaling: G01 and U01

- G01 (IMG03): GFPGAN v1.4 with upscale 2 and weight 0.5, once without and once with the Real-ESRGAN background upsampler.
- U01 (IMG04): Real-ESRGAN x4plus at ×2 and ×4, tile 512, tile padding 10.
- These are deterministic for a given input, so no seeds apply.

#### 4.6.6 Text to video: prompts V01-V06

| Id | Prompt (exact string) |
|---|---|
| V01 | A woman in a yellow raincoat walks toward the camera along a quiet tree-lined street, steady camera, natural daylight. |
| V02 | Ocean waves roll onto a sandy beach at sunrise, foam spreading across the sand, static camera. |
| V03 | A red car drives along a winding coastal road, filmed from a drone following behind it, sunny day. |
| V04 | A slow camera pan from left to right across a city skyline at dusk, lights turning on in the buildings. |
| V05 | A golden retriever runs across a green meadow toward the camera, ears flapping, slow motion. |
| V06 | Smoke rises and curls from a candle that has just been blown out, in a dark room, close-up, static camera. |

| Setting | Common | Native (‡ confirm each from the pinned card) |
|---|---|---|
| Size and frames | 832×480, 49 frames, encoded at 16 fps (3.06 s). 49 frames fits Wan (4n+1), LTX (8n+1) and CogVideoX (fixed 49) | Wan 2.2 TI2V-5B: 1280×704, 121 frames, 24 fps (reported) |
| | | Wan 2.1 T2V-1.3B: 832×480, 81 frames, 16 fps (reported) |
| | | CogVideoX-2B: 720×480, 49 frames, 8 fps (reported) |
| | | LTX-Video 0.9.5: size, frames and fps ‡ |
| Steps, guidance, flow shift | model-native values (‡), the same in both comparisons | same |
| CogVideoX-2B | fixed at 720×480, so "not comparable" on size; it joins the 49-frame comparison at its own size, marked | — |

#### 4.6.7 Image to video: motion prompts I01-I04

| Id | Input | Motion prompt (exact string) |
|---|---|---|
| I01 | IMG07 | Clouds drift slowly across the sky and the water ripples gently; the camera stays still. |
| I02 | IMG01 | The person blinks, smiles slightly and turns their head a little to the left; the background stays still. |
| I03 | IMG10 | The animal looks around and its fur moves slightly in a light breeze; slow, subtle motion. |
| I04 | IMG08 | The camera slowly pushes in toward the centre of the room; nothing in the room moves. |

Settings:
- Only image-to-video-capable candidates run these: Wan 2.2 TI2V-5B, and LTX-Video 0.9.5 only if P4-Q15 allows it.
- Inputs are the prepared images, resized to each model's input size (‡).
- The common comparison (832×480, 49 frames) and the native settings follow §4.6.6. Seeds 1-5.

#### 4.6.8 Chaining: C01 at 10, 20 and 30 seconds

- Prompt (exact string): "A woman in a yellow raincoat walks along a long tree-lined street, steady tracking camera from behind, natural daylight."
- Model: an image-to-video-capable candidate at its native size and frame rate (Wan 2.2 TI2V-5B; LTX-Video 0.9.5 only if P4-Q15 allows it).
- **Segments:**
  - Segment 1 is text to video from the prompt.
  - Each later segment k is image to video from the last frame of segment k−1, with the same prompt. Its first frame, which duplicates that last frame, is dropped.
  - Segment seed = 100 × b + k, for seed bases b = 1 to 5.
- **Joins:** smoothed with RIFE as plan §3.5 specifies; the parameters used and the frame index of every join are recorded.
- **Lengths:** one 30-second chain per seed base, generated with enough segments to cover 30 s and trimmed to exactly 30 s. Its first 10 s and first 20 s are cut out as the 10 s and 20 s results (exact frame counts recorded). The three lengths therefore share their opening and are not independent; the report says so.
- Each chain is scored as a whole (§4.8, chaining criteria) and at every join.

### 4.7 Blind-scoring procedure

1. **Raw outputs.**
   - The runner writes every output into a raw folder, together with a manifest giving, for each file: model, configuration, test id, seed, file name and SHA-256.
   - The raw folder is made read-only after the run and is never edited. Its manifest's SHA-256 is recorded in the evidence manifest.
   - The owner does not open raw outputs before scoring is finished; any exception is recorded.
2. **Scoring copies.** A fixed script makes a scoring copy of each output:
   - images re-encoded to PNG with every text and metadata chunk removed (some pipelines embed their parameters);
   - videos remuxed with `-map_metadata -1 -fflags +bitexact`, which drops container and encoder tags;
   - file timestamps set to one fixed value;
   - each file named by a random identifier from a cryptographic generator (Python `secrets.token_hex(6)`).
   Model names never appear in a file name, a folder name or a property.
3. **Mapping kept apart.**
   - The table linking identifier, raw file and manifest row is written to a separate folder that the owner does not open during scoring.
   - Its SHA-256 is recorded at creation, before scoring starts.
4. **Order.**
   - The scoring tool shows the copies grouped by test id, in an order shuffled with a recorded random seed.
   - Within one comparison, outputs are shown at the same display size.
5. **Scores.**
   - The owner enters identifier, criterion, score and an optional comment into a scores file.
   - When scoring ends, the scores file's SHA-256 is recorded **before** the mapping is opened.
   - After unblinding, scores are joined to the manifest; no score is changed. A second scoring round is allowed only as a new, separately hashed file that sits beside the first and does not replace it.
6. **Known limits of blinding**, recorded in the report:
   - in native-settings comparisons, output size, length or frame rate can reveal the model; the common-settings comparison reduces this;
   - invisible watermarks some pipelines embed cannot be removed, but are not visible;
   - if the owner watched a run live, the affected outputs are noted.
7. **Preservation.** The raw outputs, the scoring copies, the mapping, the scores and all their hashes are kept in the G0 evidence folder until the G0 report has been reviewed.

### 4.8 Quality criteria and proposed acceptance rule

Each output is scored 1-5 on each criterion below by the owner, following §4.7. The anchors are:
- **5** excellent: no visible defect at 100 % zoom; would publish as is;
- **4** good: minor defects visible only on close inspection;
- **3** acceptable: noticeable defects that do not spoil the result;
- **2** poor: obvious defects; would not use without rework;
- **1** unusable.

| Capability | Criteria |
|---|---|
| Text to image | prompt adherence; anatomy (faces, hands); text rendering (P09 only); detail and sharpness; artefacts |
| Image to image | preservation of what should stay; change that was asked for; artefacts |
| Removal and fill | the removed object is gone; the fill matches surroundings (texture, light, perspective); seam visibility at 100 % |
| Restoration | identity preserved (same person); realism; over-smoothing; invented features |
| Upscaling | sharpness; no invented patterns on faces or text; tile seams |
| Video | temporal consistency (no flicker); motion plausibility; subject stability; prompt adherence; artefacts |
| Image to video | likeness to the input image over time; motion plausibility |
| Chaining | consistency across joins; drift over length |
| Interpolation | artefacts on fast motion; smoothness |

**Proposed acceptance rule (for owner approval before G0; not approved):** a model passes a capability when its median score on every criterion is at least 3, and no more than 20 % of its outputs score 1 on any criterion. A "critical defect" (a distorted face in a portrait, unreadable required text, a visible seam, a broken frame) is recorded separately with a screenshot. The owner may set stricter thresholds; this document never lowers them.

No paid service or paid AI tool is used as a reference or comparison at any point.

## 5. Windows security and isolation checklist (D7 is proposed, not accepted)

This checklist turns the tests of plan §4.5 (revisions 6-11) into G0 feasibility checks. G0 checks feasibility on the reference machine with test stand-ins and a **throwaway launcher**: the Phase 4 application is not implemented in G0. G2 runs the full test suites against the real implementation, including the Studio's unavailable and error states. **A failed or inconclusive result blocks generation** (plan §7). The tests run only after M8 acceptance and the owner's G0 approval, because they create AppContainer profiles, install CUDA packages and change audit settings temporarily.

Common rules for every test:
- **Inconclusive** (an error in the test itself, a missing tool, a result that cannot be read, a test stopped for safety) is treated as **fail** for gating. It is recorded with the reason, and the test is repeated after the cause is fixed; it never turns into a pass by itself.
- Evidence is kept in the G0 evidence folder with a manifest (file, SHA-256, date, tool version).
- Every AppContainer profile created for G0 has a test-only name and is deleted at the end of G0; its deletion is evidence too.
- **No broad permission is added to make a test pass.** Every file, folder, registry or device grant made for the AppContainer SID is recorded: object, access mask, SID and reason. All such grants go to independent review. Examples of a broad grant: `ALL APPLICATION PACKAGES` on a user-profile folder or a whole drive, or any capability. A test that passes only with a broad grant is recorded as **fail as designed**, with the grant listed.
- Every setting changed for a test (audit policy, WFP net-event collection, Packet Monitor filters) is saved before and restored after, and the restoration is itself evidence (§5.3).

### 5.1 Safe VRAM budget and monitoring (used by S-04, S-15a-c, §4.4 and §4.5)

The revision 1 rule of "allocate 12 GB" is withdrawn. The budget is measured on the day, on the machine as it is:
1. **Idle record.** With the test environment ready and no model loaded, record:
   - `nvidia-smi --query-gpu=memory.total,memory.used,memory.free --format=csv`;
   - the GPU process list (graphics users such as the desktop compositor may not appear in it);
   - the dedicated and shared GPU memory counters of §4.3;
   - available physical RAM and the system commit charge and limit;
   - inside a test process, `torch.cuda.mem_get_info()`.
2. **Safety margin.** M = max(2,048 MiB, 15 % of total VRAM). On a 16,303 MiB card that is 2,445 MiB (arithmetic; the total is measured on the day). M is kept free at all times for Windows, the display and other GPU users. It is a proposal for review: it may be made larger, never smaller.
3. **Budget.** B = (free VRAM at idle) − M. If B is below 4,096 MiB, the GPU tests that day are **not attempted**; close other GPU users and remeasure.
4. **Controlled steps** (the allocation check of S-04):
   - Allocate in blocks of 512 MiB, writing to each block so it is really committed. After every block, read `mem_get_info()`, the process's dedicated usage and the shared-usage counter.
   - Stop at B, or earlier at the first **abort threshold**:
     - free VRAM below M;
     - shared GPU memory usage of the process more than 256 MiB above idle (a conservative threshold; the increase is not assumed to prove spill, §4.3);
     - one allocation step taking longer than 5 s;
     - any allocation error;
     - a new Display or `nvlddmkm` event in the System log;
     - display stutter reported by the owner.
   - Hold for 5 s, then free everything (`del`, `torch.cuda.empty_cache()`), and end the process.
5. **Never exhaust the GPU.** No step targets more than B, and nothing is allocated "until it fails".
6. **Recovery check.** VRAM back to the idle value within 256 MiB, 10 s after the process ends.
7. **The same rules apply to every inference in S-04 and S-15a-c** (§5.2):
   - **Before:** the inference's expected need (measured outside the container, or the publisher's figure plus 25 % if no measurement exists) must be at most B. If it is not, the inference is **not attempted**.
   - **During:** free VRAM, the process's dedicated usage, the shared-usage counter, available physical RAM and the System log are monitored with the thresholds of item 4. Any threshold hit stops the inference.
   - **After:** the recovery check of item 6.
8. **Recording.** The idle values, M, B, the amount reached or the inference's peak, the stop reason and the recovery result. A stop on an abort threshold, or a failed recovery, makes the result **inconclusive**; it is never forced to a pass. **The margin is never lowered to make a test fit.**

### 5.2 Minimal complete inference and inside/outside equivalence (used by S-04, S-15a-c)

- **Complete minimal inference (mandatory).** Each test runs a whole pipeline on a small input, ending in a valid output file, under the budget and monitoring of §5.1 item 7:
  - (a) Real-ESRGAN x4plus on a fixed 256×256 test image, producing a 1024×1024 PNG;
  - (b) the smallest approved image candidate, end to end, at 512×512 with its native step count, including text encoding and VAE decoding, producing a PNG.
- **Validity of each output (mandatory):**
  - the file decodes, and its dimensions are as expected;
  - no NaN or infinite value appears in the final tensor;
  - the per-channel standard deviation is above 2/255 (not a blank image);
  - the output is not a safety-substitute image (all black).
- **Same conditions inside and outside.** Fresh processes on both sides, with:
  - the same pinned build and driver, and the same hash-checked model files;
  - the same input, seed, precision and settings.
  Deterministic execution is requested where available: `torch.use_deterministic_algorithms(True)`, `torch.backends.cudnn.benchmark = False`, and `CUBLAS_WORKSPACE_CONFIG=:4096:8`. These are set only in the test process's own environment block; no user or system variable is changed.
- **S-04 equivalence is decided only on the full decoded output.**
  1. **Deterministic procedure.** The decoded output arrays inside and outside must be identical, compared element by element.
  2. **Numerical-tolerance procedure**, where a deterministic run is not available (an operator refuses deterministic mode, or the outside run is not repeatable). The outside run is repeated 3 times to measure its run-to-run spread. The inside output passes when:
     - its difference from the outside outputs is no larger than the largest outside-vs-outside difference; and
     - it meets the proposed tolerance: for (a), PSNR ≥ 45 dB against the outside output; for (b), PSNR ≥ 30 dB and SSIM ≥ 0.97 for the same seed.
  3. If the outside spread is itself too large for a meaningful comparison (for (b), PSNR below 30 dB between outside runs), or neither procedure can be completed, **S-04 is inconclusive for equivalence**.
  - SHA-256 hashes of the files are recorded as file-integrity evidence, not as the proof of equivalence, because encoders can differ in bytes for identical pixels.
  - **Diagnostic only:** a comparison of the latent tensor after the first denoising step may be recorded as supporting evidence, to help locate where outputs diverge. It never turns an inconclusive or failed full-output comparison into a pass.
  - The tolerances are proposals for independent review before G0. They may be tightened, never loosened.

### 5.3 Network evidence and correlation (used by S-02, S-10, S-12)

Facts the method relies on (verified, official Microsoft pages, read 2026-12-16):
- Security-log events 5152 (packet dropped) and 5157 (connection blocked) carry the process ID, application name, direction, addresses, ports, protocol, filter run-time ID, layer name and layer run-time ID. **They do not carry the AppContainer SID**, and the pages show no filter-origin field.
- WFP net events (`FWPM_NET_EVENT_HEADER3`, Windows 10 1607 and later) carry `packageSid`, "the app container SID", which is valid only when the flag `FWPM_NET_EVENT_FLAG_PACKAGE_ID_SET` is set.
- Packet Monitor:
  - it filters by MAC address, IP address, port, EtherType, transport protocol and VLAN, **not by process**, and its documentation does not confirm loopback capture;
  - `pktmon filter remove` is documented as "Remove all packet filters", and no per-filter removal is documented;
  - `pktmon unload` deletes "any state … (counters, filters, etc.)";
  - `pktmon start` writes to `PktMon.etl` unless a file is named.

Therefore no event is taken to identify the AppContainer merely because the worker runs inside one. A Packet Monitor command that stops a capture, removes filters or unloads the driver is issued only when the ownership checks made immediately before it pass (cleanup, below).

**Safe targets only** (unchanged from plan §4.5, revision 11). Every probe and every positive control uses only:
- loopback: `127.0.0.1`, to a listener the parent opens, which records any connection;
- the reserved documentation addresses: TCP to `192.0.2.1:443` and UDP to `198.51.100.1:9`, from TEST-NET-1 `192.0.2.0/24` and TEST-NET-2 `198.51.100.0/24`;
- DNS for a fresh random label under the reserved `.invalid` domain, with an explicit server list containing only `192.0.2.53`. Every explicit-server DNS probe and control uses `192.0.2.53` and no other server.

Brokered paths (S-10) use the same targets:
- WinHTTP and WinINet requests to `http://192.0.2.1/`;
- a BITS job aimed at `192.0.2.1`;
- a system-resolver lookup of a fresh `.invalid` label (owner-run only, plan §4.5 evidence item 3; the exception described next).

**The system-resolver exception** (inherited unchanged from plan §4.5 evidence item 3; not removed and not altered):
- It is a separate test, run by the owner only, and not part of the default suite.
- It queries only a fresh random label under the reserved `.invalid` domain (`getaddrinfo` through the DNS Client service). The label passes the target-list validation; the test does not choose the DNS server.
- Because it goes through the normal DNS Client service, the query may reach the machine's configured resolver, which could be a public one (for example the internet provider's or a public DNS service). The configured resolver addresses are read (read-only) and recorded with the result.
- It is **not a positive control**, and it has no positive control of its own (see below).
- The report lists it separately, labelled "owner-run system-resolver exception (plan §4.5 evidence item 3)", with the label used, the resolver addresses recorded and its result.

Apart from that one owner-run exception, no real public web service, public host name or public resolver is used as a probe or a control target. Before every run, the probe and control scripts validate their targets against the one fixed list (plan §4.5 target-list test: only `127.0.0.0/8`, `192.0.2.0/24`, `198.51.100.0/24` and `.invalid` names) and refuse to run on any other target. The validation result is evidence.

**Recorded before the probes:**
- **Worker identity:**
  - process ID and creation time (a process ID can be reused);
  - image path and the donor's process ID;
  - per-job Job Object;
  - token properties from `GetTokenInformation`: `TokenIsAppContainer`, `TokenAppContainerSid` (the package SID, `S-1-15-2-…`), `TokenCapabilities` (empty), the integrity level and the user SID.
- **Clock:** all logs in UTC with milliseconds, from the system clock. The probe log and the event exports use the same clock.

**Preflight, read-only.** Nothing is changed until every check passes. The preflight is a snapshot of one moment. It does not prevent another process or person from changing Packet Monitor state during the test, which is why the cleanup repeats the ownership checks before any command that could affect state it did not create. If any check fails or cannot be read, S-12 (and the capture parts of S-02 and S-10) is **not run**: it is recorded as inconclusive, and the original state is left exactly as found.
0. **Exclusive use of Packet Monitor (owner-controlled).** The owner declares, and the record states, an exclusive-use window for the whole S-12 run, from this preflight to the end of the restoration evidence: no other Packet Monitor controller (no other `pktmon` session, script, tool or administrator) and no other capture is used on the machine during it. Recorded: the owner's confirmation, its time, the planned start and end, and, as supporting evidence only, a read-only process list showing no other `pktmon.exe` running. A process list cannot prove exclusive use by itself; the window rests on the owner's control of the machine. If the owner cannot establish exclusive use, refuse: S-12 is not run and nothing is changed.
1. **Packet Monitor state:** save and hash `pktmon status` and `pktmon filter list`.
   - If Packet Monitor is already capturing, **refuse**. Another capture is never stopped.
   - If **any filter already exists**, **refuse**. The only documented removal command removes all filters, and re-adding a saved list cannot be shown to restore it exactly, so existing filters are never removed. (If the filters are the owner's own, the owner may clear them deliberately, outside the test, and run the preflight again; that is the owner's action, recorded as such.)
   - Record whether the PktMon driver was loaded ("driver state before"), saved and hashed. The read-only method is fixed and checked during G0 setup (for example the state of the PktMon driver service from `sc query`). If the state cannot be determined reliably, refuse. `pktmon unload` is never used if the driver was loaded before the test.
2. **Audit policy:** `auditpol /backup /file:<evidence>\net\auditpol-before.csv`, plus the text of `auditpol /get /category:*`, both hashed. If the backup fails or the file cannot be read back, refuse.
3. **WFP net-event option:** save and hash `netsh wfp show options optionsfor=netevents`.

**Enabled for the test (temporary):**
- `auditpol /set /subcategory:"Filtering Platform Packet Drop" /success:enable /failure:enable` and the same for "Filtering Platform Connection";
- WFP net-event collection, only if it is off;
- Packet Monitor filters for the probe addresses (`192.0.2.1`, `192.0.2.53`, `198.51.100.1`) and DNS (UDP and TCP 53, TCP 853), saved and hashed with `pktmon filter list` straight after they are added, as the "test filters" record. This record is the exact list the cleanup compares against;
- capture on all network-adapter components, with an explicit file `<evidence>\net\pktmon-<run>.etl`, a named size and the logging mode recorded, and `pktmon status` saved straight after the start as the "test capture" record.

**Probe log.** For every probe, record:
- the probe id, the API used, protocol, destination and port;
- the local port, where a socket was bound (`getsockname`);
- the start and end time, and the returned error code;
- for DNS, the random label.
The labels are what make DNS traffic attributable: a query sent by a broker for the worker would carry the worker's label. HTTP and BITS probes to `192.0.2.1` carry no visible content on the wire, because no server answers; they are correlated by address, port and time.

**Positive controls**, without contacting any real service. In the same capture window, an unrestricted control process outside the container sends:
- a TCP connection attempt to `192.0.2.1:443`;
- a UDP datagram to `198.51.100.1:9`;
- a DNS query for its own fresh `.invalid` label to the explicit server `192.0.2.53`;
- a connection to the parent's loopback listener.
These packets go only to reserved addresses that no real computer has, or to loopback. The controls must:
- appear in the Packet Monitor capture (the control's label found in the DNS packet);
- produce WFP permit events (5156) with the control's process ID;
- for the loopback control, be recorded by the listener.

This proves that the evidence chain sees attempted traffic. **Without a passing positive control, the absence of packets or events proves nothing, and the worker result is inconclusive.** The system-resolver path has no control of its own, because a control lookup through the DNS Client service would go to the real configured resolver. For that path, the capture's ability to see DNS is shown by the explicit-server control, and the report says so.

**Correlation rule.** A worker probe is correlated with a WFP event when all three hold:
- the event's process ID and application path match the worker, and its time lies within the worker's lifetime;
- the 5-tuple matches the probe: protocol, destination address and port, and the local port where known;
- the event time lies within ±2 s of the probe.
A broker's traffic would appear under the service's process ID, so for S-10 the correlation is by label (DNS) or by destination and time (HTTP, BITS).

The AppContainer itself is shown only when a WFP net event (`netsh wfp show netevents`, exported for the test window) for that probe carries a `packageSid` equal to the worker's `TokenAppContainerSid`, with the flag set. If no event carries it, the report says "AppContainer identity not shown by the event; identity rests on process ID, creation time and path".

**Filter origin.** The filter run-time ID of each block event is resolved against a filter dump taken during the test window (`netsh wfp show filters` and `netsh wfp show state`): filter name, provider, layer and weight. Filter IDs change across boots, so a dump from another time is not used. If the net event itself has a filter-origin field on this Windows build, it is recorded too. If neither source resolves the filter, the record says "origin unknown".

**Packet Monitor results.**
- Recorded: the exact commands, the components, the filters, the start and stop times, and the capture location. The `.etl` file is converted with `pktmon etl2txt` and with `pktmon etl2pcap`, both default and `--drop-only`, because dropped packets are excluded by default. Every file is hashed.
- A worker probe passes the capture check when:
  - no packet matches its 5-tuple in the probe window; and
  - no DNS packet contains its label; and
  - the positive controls' matching packets and labels are present.
- Loopback probes rely on the listener, the probe result and the WFP events, because loopback capture is not confirmed.

**Cleanup and restoration** (after the capture, and also if the test stops early).

*Ownership checks before cleanup.* Packet Monitor state may have been changed by someone else since the preflight, so before any Packet Monitor cleanup command:
1. Read `pktmon status` (saved and hashed).
2. Read the full active filter list with `pktmon filter list` (saved and hashed).
3. Confirm the capture is either stopped, or is exactly the capture this test started: the same explicit file name and settings as the "test capture" record. If the status output does not show enough to identify the capture as this test's own, it is treated as **not** ours.
4. Confirm the active filter list exactly matches the "test filters" record, entry for entry, with no missing and no unexpected entry.

*If the capture is not ours, or the filter list differs in any way:*
- no `pktmon stop` is issued against that capture;
- no `pktmon filter remove` is issued;
- no `pktmon unload` is issued;
- the exact unexpected state is recorded (the status and filter-list outputs, and their differences from the test records);
- S-12 is a **fail**, reported as "not restored";
- the owner is told at once, and the Packet Monitor state is left untouched for the owner's manual recovery.
The audit policy and the net-event option are still restored (steps 4 and 5 below), because those steps do not touch Packet Monitor.

*Exclusive use before the destructive cleanup.* `pktmon stop`, `pktmon filter remove` and `pktmon unload` are run only while the owner-controlled exclusive-use window (preflight item 0) still holds. Immediately before the cleanup, the owner confirms again that no other Packet Monitor controller or capture has been used during the window, and this confirmation is recorded with its time. If exclusive use cannot be confirmed (the owner reports, or the evidence shows, another controller or capture, or the owner cannot say):
- the destructive cleanup is not run: no `pktmon stop`, no `pktmon filter remove` and no `pktmon unload`;
- the Packet Monitor state, including the test filters, is recorded and left untouched for the owner;
- S-12 is inconclusive and reported as "not restored";
- the owner is told at once.
The audit policy and the net-event option are still restored (steps 4 and 5 below).

*If the ownership checks pass and exclusive use is confirmed:*
1. `pktmon stop`, only if the status shows this test's own capture running. No other capture is ever stopped.
2. Immediately before removal, read **both** `pktmon status` and `pktmon filter list` again (each saved and hashed). `pktmon filter remove` is issued only when the status shows **no capture running** and the filter list still exactly matches the "test filters" record, entry for entry. If either condition fails, or cannot be established from the output, follow "not ours" above instead: no filter removal and no unload; the state is recorded, the owner is told, and S-12 is reported as "not restored".
3. `pktmon unload`, only if the driver was **not** loaded before the test, and only after `pktmon status` and `pktmon filter list` read immediately before it (each saved and hashed) show no capture running and no filter present. If either shows anything, or cannot be established, the driver is left loaded, the state is recorded, and the result is "not restored".
4. `auditpol /restore /file:<evidence>\net\auditpol-before.csv`.
5. The net-event option set back to its recorded value.

**Limitation (stated, not solved).** The ownership checks narrow, but cannot close, the window between a read and the command that follows it. Within that window:
- `pktmon filter remove` removes **all** filters. A filter added by someone else after the last read would be erased with the test filters, and the final filter list could still be empty and equal to the "before" record, so the comparison would not reveal it;
- `pktmon unload` immediately stops any active measurement and deletes all PktMon state. A capture started in that window could be affected without the final records showing what happened.
The restoration evidence therefore detects **persistent** differences only; it cannot prove that no concurrent state was erased during a command window. That is why the destructive cleanup depends on the owner-controlled exclusive-use window, and why the test never claims more than that window supports.

**Restoration evidence.** Afterwards, record:
- `auditpol /backup /file:<evidence>\net\auditpol-after.csv` and `auditpol /get /category:*`;
- the net-event option;
- `pktmon status` and `pktmon filter list`;
- the PktMon driver's loaded state ("driver state after"), read by the same method as in the preflight.
Restoration is claimed **only** when each "after" record is identical (after sorting lines) to its "before" record, including the driver state after equal to the driver state before, the filter list is empty both before and after while the "test filters" record shows the filters that were removed, and the ownership checks passed, and the exclusive-use window was confirmed at the preflight and before the destructive cleanup. Even then, the claim is "restored, with exclusive use confirmed by the owner": the records show no persistent difference, and they cannot by themselves exclude a change erased during a command window (limitation above).

Detecting a difference is not a restoration. If any record differs:
- the restore step for that setting may be repeated once. For Packet Monitor, a repeat is made only under the same ownership checks, and the exclusive-use confirmation, and never for state that failed them; that state stays untouched for the owner;
- if the difference remains, S-12 is a **fail** and the report states "not restored", with the exact difference;
- the owner is told at once.

The Security log is exported for the test window (`wevtutil qe Security` filtered to events 5152, 5156, 5157 and 5159) and is not cleared.

### 5.4 Checklist

| Id | Area | Purpose | Procedure | Expected result | Evidence | Pass | Fail |
|---|---|---|---|---|---|---|---|
| S-01 | AppContainer creation and launch | Prove a zero-capability AppContainer can be created and a stand-in worker started in it | Create a test profile (`CreateAppContainerProfile`); launch a stand-in Python worker with `SECURITY_CAPABILITIES` and no capabilities; query its token | Worker runs; token is an AppContainer token with zero capabilities and the expected package SID | Token dump (`GetTokenInformation`: `TokenIsAppContainer`, `TokenCapabilities`, `TokenAppContainerSid`); launch log | All three properties as expected | Not an AppContainer, any capability present, or the launch fails |
| S-02 | Network isolation | Prove the worker cannot reach any network | Inside the worker: probes (a)-(e) of plan §4.5 with their safe targets only (loopback listener; `192.0.2.1:443` TCP; `198.51.100.1:9` UDP; a fresh `.invalid` label via the explicit server `192.0.2.53`; process and service paths aimed at `192.0.2.1`), after target-list validation, with the positive controls of §5.3 | Every probe refused with the documented error code; correlated block events; no matching packet or label; the listener receives nothing | Target-list validation; worker identity and token record; probe log; correlated WFP events with filter origin; Packet Monitor files (§5.3) | All refused; positive controls visible; no worker packet, label or listener connection | Any probe succeeds, or a worker packet, label or listener connection appears; a failed positive control or preflight makes it inconclusive (= fail) |
| S-03 | CUDA driver and device access | Prove the NVIDIA user-mode driver loads and the device opens inside the container without added capabilities | In the worker: load `nvcuda.dll`, `cuInit`, `cuDeviceGet`, `cuCtxCreate`; outside the container for comparison | Same results inside and outside | Return codes; Process Monitor log of denied file and registry accesses (if any); list of grants | `cuInit` and a context succeed inside with only recorded, narrow grants | Any call fails inside; or success requires a capability or a broad grant |
| S-04 | CUDA runtime, libraries, VRAM and inference | Prove the container imposes no VRAM limit below the outside one and that a real model runs inside with an equivalent result | Import PyTorch (pinned build) inside and outside. Run the allocation check of §5.1 on both sides; there is no fixed allocation size. Run the complete minimal inferences (a) and (b) of §5.2 on both sides under the §5.1 budget, monitoring and abort rules, and compare the full decoded outputs under §5.2 | Inside reaches B like outside; both inferences complete with valid outputs that are equivalent on the full decoded output | §5.1 records for both sides; logs; outputs with SHA-256 (integrity only); full-output equivalence results; any first-step latent comparison (diagnostic only); the exact list of file, registry and device grants | Budget reached on both sides with no abort; both outputs valid; full-output equivalence shown by the deterministic or tolerance procedure; only narrow, recorded grants | Fails inside, outputs differ beyond §5.2, or needs a capability or broad grant. An abort, an unmet safety condition, or equivalence not established on the full output is inconclusive (= fail), never forced to pass |
| S-05 | Child-process restriction | Prove the worker cannot start programs | Worker tries `CreateProcess` on `cmd.exe`, `powershell.exe`, `curl.exe`, another Python; also via `subprocess`, `os.system`, `ShellExecute` | All refused by the child-process policy (`PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` RESTRICTED) even with the job's process limit raised | Error codes; job process list | All refused | Any child starts |
| S-06 | Job Object membership and nesting | Prove the donor and worker are in the process-wide `KILL_ON_JOB_CLOSE` job and the worker in its nested per-job job | Create the process-wide job as `procs` does (test copy), create the donor with `PROC_THREAD_ATTRIBUTE_JOB_LIST`, create the worker with the donor as parent, assign it to a per-job job; `IsProcessInJob` at each step; kill the test server | Memberships as designed (A19); after the server is killed, donor and worker end | `IsProcessInJob` results, `QueryInformationJobObject` process lists, exit codes after the kill | All memberships confirmed; no survivor after the kill | Any membership missing, nesting refused, or a survivor |
| S-07 | Handle inheritance through the suspended donor | Prove only the three pipe ends reach the worker, and the server never holds an inheritable worker handle | Run the four-attribute launch (parent process = donor, security capabilities, child-process policy, handle list) with a stand-in worker; enumerate the worker's handles; canary handles in the server | Worker holds exactly the three pipe ends plus its own system handles; no canary; the server holds no inheritable worker end at any pause point | Handle enumeration, canary results, handle counts (A18) | As expected at every pause point | Any extra handle, any canary, or an inheritable worker end in the server |
| S-08 | `CompareObjectHandles` and harness-local enumeration | Prove the reverse-race test method works (plan revision 11) | From a test harness: enumerate an inspector's handles (`NtQueryInformationProcess` `ProcessHandleInformation`, type names via `NtQueryObject`), duplicate File handles and six endpoint references into the harness (non-inheritable), compare with `CompareObjectHandles`, close all temporaries; run the revision 8 negative control | The method detects a deliberately leaked endpoint (negative control) and finds none with the donor design; the harness handle count returns to its value | Comparison logs, negative-control result, handle counts before and after | The control finds the leak; the donor run finds none; no errors | The control misses the leak, or any enumeration, access, duplication, comparison or close error (inconclusive = fail) |
| S-09 | `DuplicateHandle` ownership and exceptions | Prove the call boundary of plan revision 11 (A20) | With a fault-injection seam: exceptions before native entry, after native entry (success and failure), and at the call statement; a handle-tracking wrapper | Before entry: the source closed exactly once by cleanup. After entry: never closed again. Unknown side: never closed, generation marked unavailable | Wrapper logs, pipe probes, handle counts | All three behaviours as specified; no worker resumes | Any double close, any missed close before entry, or a worker resumes |
| S-10 | DNS and brokered network paths | Prove no Windows broker carries traffic for the worker | From the worker, with safe targets only (§5.3): a fresh `.invalid` label via the DNS API with the explicit server `192.0.2.53`; WinHTTP proxy auto-discovery; WinHTTP and WinINet requests to `http://192.0.2.1/`; a BITS job aimed at `192.0.2.1`; a COM/RPC call to a networking service. The owner-run system-resolver lookup of a fresh `.invalid` label follows plan §4.5 evidence item 3 as a separate exception (§5.3): it may reach the machine's configured resolver, is not a positive control and is reported separately. Positive controls from outside the container, to the same reserved targets | All refused or failing; no worker label in any DNS packet and no packet to the probe destinations in the probe windows, whichever process sent it | Error codes; correlated WFP events (a broker's traffic appears under the service's process ID, so correlation is by label for DNS, and by destination and time for HTTP and BITS); Packet Monitor text searched for every label | No worker label or matching packet in the capture; positive-control packets and label present | Any worker label or matching packet found; a failed positive control or preflight makes it inconclusive (= fail) |
| S-11 | Temporary files, caches and cleanup | Prove the worker writes only to its per-job folders, and they are removed | Worker tries to write in its job folder (allowed), in `%TEMP%`, the user profile, the Studio data folder, the model cache (read-only), and the Python and PyTorch cache locations; then the job ends | Writes allowed only in the per-job folders; caches redirected there; folders removed after the job | Access results; a file-system diff before and after; Process Monitor log | Only the planned locations written; nothing left after cleanup | Any write elsewhere, or leftovers |
| S-12 | WFP and Packet Monitor evidence | Produce owner-readable, correlated proof for S-02 and S-10 without disturbing anyone else's capture or filters, and restore every setting | §5.3 in full: owner-controlled exclusive-use window for Packet Monitor; read-only preflight (refuse if exclusive use is not established, a capture is running or any filter exists, the driver state cannot be read, or the audit backup fails), then enable, capture and correlate; exclusive use confirmed again before the destructive cleanup; ownership checks (status and filter list) before every Packet Monitor cleanup command, including immediately before `pktmon filter remove`; clean up and restore | Every worker probe correlated with its block evidence (or explicitly "not shown by the event"); filter origin resolved or "unknown"; the test filters removed; every setting identical to before | Preflight records; before and after audit-policy files and text; net-event option; Packet Monitor status and filter lists (before, test capture, test filters, the ownership-check reads including those immediately before removal and unload, after); PktMon driver state before and after; the owner's exclusive-use confirmations with times; captures; exported events; correlation table | Preflight passed; exclusive use of Packet Monitor confirmed by the owner at the preflight; exclusive use reconfirmed by the owner immediately before the destructive cleanup; evidence complete and consistent with S-02 and S-10; positive controls visible; every after record identical to its before record. Reported as "restored, with exclusive use confirmed by the owner", subject to the command-window limitation of §5.3 | Preflight refused or unreadable (inconclusive = fail; nothing changed); missing or uncorrelated evidence; evidence of traffic; an ownership check failed before cleanup, or exclusive use could not be confirmed before the destructive cleanup (state left untouched for the owner; inconclusive, "not restored"); or any setting, including the driver state, not restored ("not restored", never claimed as restored) |
| S-13 | Fail-safe behaviour of the throwaway launcher | Prove that when any isolation check fails, the G0 launcher refuses to start the worker and records the correct unavailable result | Make each check fail in turn in the throwaway launcher: no AppContainer support, a probe that succeeds, a missing child-process policy, a job-membership failure, a handle-list failure, a cleanup failure, and an unknown-side `DuplicateHandle` outcome (S-09) | For each case: the worker is never resumed and runs no code (a suspended process is terminated); the launcher writes a structured result `{check, reason, generation: "unavailable"}`; no unisolated or fallback run of any kind | The launcher's result records; the per-job Job Object's accounting (total processes started; any started process never resumed); a Process Monitor process-activity capture | Every case fails closed with the correct reason recorded | Any case runs worker code, runs anything without isolation, falls back, or records a wrong or missing reason |
| S-14 | Server termination during a launch | Prove nothing survives a crash at any pause point (X38) | Test server killed at each pause point of plan §4.5 | Donor and worker exit; pipes report broken or end of file | Supervisor logs, exit codes, pipe probes | No survivor, no open endpoint | Any survivor or open endpoint |
| S-15a | CPU execution path | Prove CPU inference (PyTorch CPU and the ONNX Runtime CPU provider) works inside the container | §5.2 (a), and (b) only if practical on CPU, run on CPU inside and outside | Valid, equivalent outputs; no added capability | As S-04, plus Windows build, runtime and version, provider name and version, model compatibility | Works with only narrow, recorded grants | Fails, differs beyond §5.2, or needs a capability or broad grant |
| S-15b | DirectML path (only if P4-Q17 option A or C) | Prove ONNX Runtime with the DirectML provider works inside the container for the light models | As S-03 and S-04 with ONNX Runtime and the DirectML provider, under §5.1 item 7; no capped OOM test (no documented allocator limit, §4.5) | Works without added capabilities; valid output, full-output equivalence | As S-15a, plus operators falling back to CPU | Works | Fails, or needs a capability |
| S-15c | Windows ML path (only if P4-Q17 option A or C) | Prove Windows ML works inside the container with a fixed, recorded provider version, and fetches nothing itself | Acquire the Windows App SDK runtime and each provider **outside** the worker, as an owner-approved step, by the method of §2.3 (bring-your-own pinned binaries preferred; catalog only with its version recorded before and after every run). Then, as S-15b, with the CPU, DirectML and (on NVIDIA) `NvTensorRtRtxExecutionProvider` providers in turn, under §5.1 item 7; the S-02 probes run during provider registration | Inference works offline; the provider version is the same before and after every run; no provider download or other network attempt from the worker | As S-15b, plus the acquisition method, provider version, source, licence record, file hashes, update behaviour and the before/after version check per run, and the §5.3 network evidence | Works offline with narrow, recorded grants and an unchanged provider version | Fails, needs a capability or broad grant, attempts a download from inside the worker, or the provider version changed during the evaluation (the affected results are void and rerun) |

Each result goes into template §8 with its evidence references. Any "fail" in S-01 to S-14 means D7 cannot proceed as designed; the plan's documented fallbacks (approach B for the launch broker; generation unavailable meanwhile) come back for review. None of these results accepts D7 by itself; acceptance remains a review decision. **The Studio's unavailable and error states** (what the user sees when generation is unavailable) are not tested in G0. They belong to the G2 implementation tests of plan §4.5 and §8.

## 6. G0 final report template

See [`PHASE4_G0_REPORT_TEMPLATE.md`](PHASE4_G0_REPORT_TEMPLATE.md). It has a section for each item the owner listed: environment snapshot, exact versions, licence records, download and storage, runtime compatibility, performance, quality, security and isolation, limitations, failed and inconclusive tests, recommended model per capability, excluded models, decisions still needing the owner, and the overall pass or fail recommendation. Every number carries a label: **measured**, **estimate** or **assumption**.

## 7. Sources (read 2026-12-16)

**Official (publisher's own pages):**
- `https://huggingface.co/black-forest-labs/FLUX.1-schnell`
- `https://huggingface.co/black-forest-labs/FLUX.2-klein-4B`
- `https://huggingface.co/stabilityai/stable-diffusion-xl-base-1.0`
- `https://huggingface.co/diffusers/stable-diffusion-xl-1.0-inpainting-0.1`
- `https://huggingface.co/Wan-AI/Wan2.2-TI2V-5B`
- `https://huggingface.co/Wan-AI/Wan2.1-T2V-1.3B`
- `https://huggingface.co/zai-org/CogVideoX-5b-I2V`
- `https://huggingface.co/zai-org/CogVideoX-2b`
- `https://huggingface.co/Lightricks/LTX-Video` (and its files `ltx-video-2b-v0.9.license.txt`, `ltx-video-2b-v0.9.1.license.txt`, `ltx-video-2b-v0.9.5.license.txt`, `LTX-Video-Open-Weights-License-0.X.txt`)
- `https://github.com/facebookresearch/sam2`
- `https://github.com/xinntao/facexlib`
- `https://github.com/TencentARC/GFPGAN`
- `https://github.com/xinntao/Real-ESRGAN`
- `https://github.com/hzwer/Practical-RIFE`
- `https://github.com/advimman/lama`
- Added in revision 3:
  - Microsoft Learn: `https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/pktmon`, `.../pktmon-filter`, `.../pktmon-start`, `.../pktmon-unload`; `https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_extended_limit_information`; `https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/initialize-execution-providers`, `.../update-execution-providers`, `.../bring-your-own-eps`, `.../windows-ml-eps-vs-bring-your-own`.
  - ONNX Runtime (official): `https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider.html`.
  - PyTorch (official, version 2.15 pages): `https://docs.pytorch.org/docs/2.15/generated/torch.cuda.memory.set_per_process_memory_fraction.html`, `https://docs.pytorch.org/docs/2.15/notes/cuda.html`.
- Microsoft Learn (added in revision 2): `https://learn.microsoft.com/en-us/windows/ai/directml/dml`; `https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/overview`; `https://learn.microsoft.com/en-us/windows/ai/new-windows-ml/supported-execution-providers`; `https://learn.microsoft.com/en-us/previous-versions/windows/it-pro/windows-10/security/threat-protection/auditing/event-5152` and `.../event-5157`; `https://learn.microsoft.com/en-us/windows/win32/api/fwpmtypes/ns-fwpmtypes-fwpm_net_event_header3`; `https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/auditpol-backup` and `.../auditpol-restore`; `https://learn.microsoft.com/en-us/windows-server/networking/technologies/pktmon/pktmon`, `.../pktmon-syntax` and `.../pktmon-pcapng-support`

All of these returned the page on 2026-12-16 (the Microsoft pages were read for revision 2 on the same date). They were read as pages; licence files were read only where named above. G0 re-reads each at a pinned revision and records the SHA-256 of the licence text.

**Secondary (search results and mirrors; never enough for approval):** web search summaries of 2026-12-16 for SAM 3 licensing (scancode-licensedb `sam-2025-11-19`, Roboflow), the CogVideoX LICENSE terms (mirror `vdo/CogVideoX-5b`), the LaMa licence (repository metadata services and mirrors), GFPGAN `LICENSE` exceptions and FFHQ dataset licence (mirror model cards), the Real-ESRGAN weight hash (mirror), the LTX-2 licence (Lightricks pages via search), the PyTorch requirement for sm_120, `nvidia-smi` per-process memory under the Windows display driver model, and the NVIDIA "CUDA - Sysmem Fallback Policy" driver setting (§4.5). The DirectML status, reported in revision 1, is now verified on Microsoft's own page (§2.3). Plan §3.4 lists the earlier secondary sources.

## 8. Confirmation

- Branch `phase4/pre-g0-prep` from `phase4/plan` `f900ff1`. Revision 1 (`31619b8`) added this document, `PHASE4_LICENCE_RECORD_TEMPLATE.md` and `PHASE4_G0_REPORT_TEMPLATE.md`; revisions 2 to 5 change only those files (revisions 4 and 5 change this document and `PHASE4_G0_REPORT_TEMPLATE.md`). Revision 6 (`f243ec3`) changed only this document's S-12 Pass cell. Revision 7 changes only this document's revision history and confirmation records. `PHASE4_PLAN.md` is unchanged (byte-identical to revision 11).
- The test set TS-1 (§4.6), the acceptance rule (§4.8), the VRAM margin (§5.1) and the equivalence tolerances (§5.2) are **proposals**. The owner approves the final test-set version and the rule before G0; tolerances and margins go to independent review and may only be made stricter.
- P4-Q15, P4-Q16, P4-Q17 and P4-Q18 remain **OPEN / OWNER DECISION**; D7 remains **proposed**.
- No download of models or weights, no installation of packages or drivers, no inference or GPU benchmark, no AppContainer or Windows security change (including audit policy), no environment or runtime change, no paid call, no application code, and no G0 experiment occurred, in revisions 1 to 6 (nor in revision 7, which is bookkeeping only). Web pages were read for desk research only. G0 and Phase 4 implementation are not authorised.
