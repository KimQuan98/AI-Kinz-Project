# Phase 4: AI Generator, preparation plan

Revision 4, 2026-12-16. Branch `phase4/plan`. Revision 1 is `282ede6`, created from `m8/impl` `1b09627`; revision 2 is `a8c2641`; revision 3 is `41fe03b`. This is a planning document only.

## Changes in revision 4

This revision answers the independent review of revision 3 (`41fe03b`). It closes four races and ambiguities. Accepted decisions and the feature scope are unchanged. §12 maps each point to its section.

1. **Permission check-then-act race (§5.3, "Serialising permission changes"):**
   - one in-process **permission gate**, a readers-writer lock with writer preference: every protected action holds the read side from its permission check until its commit, and every live role change holds the write side from the users-database commit until its cancellation sweep has committed in the studio database;
   - the gate is the only coupling between the two separate databases;
   - `tools/set_role.py` now writes roles **only while the server is stopped**, so no role can change outside the gate (a necessary correction to revision 3, where the tool could also run against a live server);
   - a start-up sweep, run before the worker threads start, re-checks every queued and active generation job;
   - pause-point concurrency tests.
2. **Output-file TOCTOU race (§4.4 item 3, "Collecting outputs without a race"):**
   - the worker and every process it started are terminated (a per-job Job Object) **before** any output is opened;
   - every output is opened **by handle**, with no-follow semantics (`FILE_FLAG_OPEN_REPARSE_POINT`) and a share mode that denies write and delete; every check is made on that handle;
   - bytes are copied from that handle into a new parent-created file (`CREATE_NEW`); content validation runs on that copy, not on the worker's file; the copy is moved into the library without replacing anything;
   - job tmp folders get a restrictive ACL;
   - hostile tests try to swap the file during the copy.
3. **Rate limits count accepted requests (§5.4):**
   - a durable `generation_admissions` table, with one row per accepted request, written in the same transaction as the job;
   - an explicit policy: every accepted request counts whatever its outcome; refused requests do not;
   - checking and admission in one `BEGIN IMMEDIATE` transaction, so concurrent requests cannot share the same remaining allowance.
4. **Exposure and double counting (§5.5, §4.6):**
   - `exposure_bound` is renamed `exposure_max_estimate`, and is described as an **estimated maximum under recorded pricing and request assumptions, not a guaranteed maximum charge**;
   - provider-side retries, billing rules and pricing changes can exceed it;
   - each submission contributes exactly **one** counted amount to committed spend, chosen by a fixed rule; when a provider-reported charge and an owner-entered amount both exist, the larger one counts and the mismatch is shown.

## Changes in revision 3

This revision answers the independent review of revision 2 (`a8c2641`). It is a small revision, not a redesign. §12 maps each review item to the section that answers it.

1. **Cloud idempotency (§4.5):** G0 must verify six specific guarantees from the official documentation: key retention, key scope and account isolation, concurrent requests, payload matching, behaviour while the original task is still processing, and whether a replay returns the original task id. A provider whose guarantees cannot all be verified is treated as supporting **neither** idempotency nor lookup.
2. **Cost accounting (§5.5, §0):**
   - four separate figures: estimated cost, the actual charge the provider reports, a cost calculated from the usage the provider reports, and uncertain exposure;
   - an uncertain submission is never treated as a guaranteed estimate of the final charge;
   - new generation is blocked when unresolved submissions could exceed the remaining allowance;
   - the app never claims that its local cap guarantees what the provider will charge;
   - the plan states that AI Kinz funds no generation and has no payment infrastructure, but owner-supplied keys still incur direct provider charges to the owner.
3. **Permission revocation (§5.3):** authorisation is checked at submission, when the worker starts the job, and before output is committed. Queued and running jobs of a user whose permission is withdrawn are stopped. No queued job can bypass a permission change.
4. **Worker output security (§4.4 item 3):** the parent process resolves and checks every output path, and guards against path traversal, symlink and junction escapes, unexpected file types, attempts to overwrite originals, and oversized or malformed results. The parent stays authoritative.
5. **Exactly one owner (§5.3):**
   - the database enforces it: a partial unique index, plus a trigger that blocks deleting the owner;
   - `tools/set_role.py` has fixed rules: first-owner bootstrap only when no owner exists; ownership transfer only with the current owner's password; no self-promotion; no web assignment; no owner deletion or deactivation without a transfer first.
6. **Enhancement labels (§2.2, §5.7):**
   - F3a now covers traditional processing only ("Enhanced");
   - AI upscaling becomes its own feature, F3d, labelled "AI-enhanced" with a disclosure;
   - F3b stays "AI-restored" and F3c "AI-generated".
   - Correction: revision 2 said Real-ESRGAN "exists as `upscale`". At `1b09627` the Image Studio `upscale` operation is Lanczos resizing, labelled "not AI", and Real-ESRGAN is used by `ai_deblur`, which is marked as a neural-network operation. Phase 3 operations and their labels are not changed by this plan.
7. **Decisions recorded (§10):**
   - P4-Q13: **No**. Existing Phase 3 model downloads keep their current permissions.
   - P4-Q14: **Approved provisionally**.
   - Explicit, configurable rate-limit defaults are now proposed in §5.4.
8. **Decision record (§9):** D3, D4 and D6 are recorded as approved, following the review of `a8c2641`.

## Changes in revision 2

This revision answers the independent review of revision 1 (`282ede6`). §12 maps each review item to the section that answers it.

**Architectural changes:**
1. **Job lanes (D4, revised):**
   - every lane claims only its own job types (§4.3);
   - the heavy lane keeps today's "everything that is not light" behaviour, so unknown types still reach it and fail cleanly;
   - the GPU lane has exactly one thread;
   - the remote lane has its own configurable thread count;
   - each lane gets its own time limit and CPU budget;
   - isolation tests are listed.
2. **Cloud submission journal (§4.5):**
   - an intent row is written *before* any paid request, with a client idempotency key;
   - providers that support idempotency or lookup by client id are recovered automatically;
   - every other crash between sending and recording becomes an **uncertain submission**, which is never resubmitted automatically.
3. **API keys (D6, revised, §5.1):**
   - cloud keys belong to the **owner's account only** at first;
   - the Windows security boundary is stated plainly: Credential Manager and DPAPI protect secrets per *Windows account*, not per application user;
   - the server operator can read every credential the server handles.
4. **Provider registry (D3, revised, §4.2):**
   - the registry holds capabilities, availability, model choice and server-side parameter validation;
   - each feature keeps its own hand-built UI component, not one generated form.
5. **Roles and permissions (§5.3):**
   - owner, trusted user and standard user, with an enforcement matrix;
   - model installation is owner-only.
6. **Feature split (§2.2):**
   - F3 is split into F3a basic enhancement, F3b restoration and F3c generative editing;
   - F5 is split into F5a FFmpeg motion effects (not AI) and F5b AI image-to-video.
7. **Worker contract (§4.4):**
   - validation of inputs, outputs, run time and process termination;
   - preprocessing works only on copies, and tests prove originals are never overwritten.
8. **Generation-specific limits (§5.4):**
   - rate limits, queue limits and storage protection;
   - estimated cost and actual provider charges are kept apart (§5.5).
9. **Licence verification (§3.3):**
   - three separate checks per model: the code licence, the weight licence, and the commercial-use rights for outputs.
10. **"Test key" (§5.1):** it never assumes that a provider request is free.

## 0. Status and boundaries

- **What the owner authorised (2026-12-16):** preparing the Phase 4 plan while Phase 3 M8 is paused.
  - **Neither implementation nor G0 is authorised.** No application code changes; no package installs, model downloads or G0 experiments.
  - Phase 3 and M8 branches are not modified, merged or rebased.
  - Phase 4 implementation begins only after M8 is formally accepted **and** the owner explicitly authorises it.
- **What this document changes:** nothing in the application. Only this file, on `phase4/plan`.
- **Branches left as they are:** `m8/impl` `1b09627`, `m8/plan` `d785352`, `phase3/video-studio` `96352a0`.
- **Owner's cost rule:** the project avoids spending money.
  - Every Phase 4 default is free for the owner: open models on the user's own computer, the FFmpeg engine, and cloud providers **only with a key the owner supplies for their own account** (§5.1).
  - There is no owner-paid generation and no payment infrastructure (P4-Q2). **AI Kinz funds no generation for anyone and takes no payments.**
  - **Owner-supplied cloud keys still cost money.** A cloud request made with the owner's own API key is charged directly to the owner's provider account by the provider. AI Kinz only estimates and tracks; it cannot stop or reverse a provider charge (§5.5).
- **Facts versus assumptions:**
  - Facts about this repository were read from the code at `1b09627` (§1).
  - Prices, licences and model sizes come from a web search on 2026-12-16. Most of those sources are third-party summaries that disagree with each other, so every such figure is marked *to verify*. G0 replaces each one with the official source (§3.3).
  - Nothing here is a measurement on this computer.

## 1. What exists today (facts at 1b09627)

### 1.1 Studio surfaces

- **Generator page** (`frontend/src/pages/Generator/GeneratorPage.tsx`):
  - four mode buttons;
  - a disabled prompt box and a disabled "Generate · Phase 4" button;
  - a provider list per mode, read from the capability report.
  - It generates nothing.
- **Settings page:** an "API key storage arrives in Phase 4" notice.
- **Model Center:** any signed-in user can start an allow-listed model download with `POST /api/v2/models/<name>/download` (`studio_api/image_api.py:453`). There are no roles: `aikinz_users.db` holds `id`, `username`, `email`, `password_hash` and `created_at` (`auth.py`).
- **Capability report** (`studio_api/capabilities.py`):
  - these 7 ids carry `phase=4`: `sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image`;
  - `tests/test_scope_labels.py` (M8 K1, K6) and `tests/test_v2_api.py` test them;
  - `GeneratorPage.tsx` and `HomePage.tsx` read them.
  - The related `not_implemented` image ids are `object_removal`, `generative_fill`, `bg_generation` and `text_removal`.

### 1.2 The job engine as it is (`studio_api/jobs/runner.py`, `repository.py`)

- **Lanes:**
  - `LANES = ("heavy", "light")`;
  - `register_job_type` refuses any other lane;
  - `Worker.start` starts **one thread per lane**.
- **Claiming:**
  - `Worker.claim(lane)`: the light lane claims `include_types=light_types()`; **every other lane claims `exclude_types=light_types()`**, which means "anything that is not light", including types that are not registered.
  - `tests/test_runner_lanes.py:127-129` asserts exactly this: unknown types are heavy work, and they then fail with "Job type '…' is not available in this version".
  - Consequence: adding `"gpu"` or `"remote"` to `LANES` without changing `claim` would let every new lane claim heavy work and the heavy thread claim GPU and remote work. The review was right.
- **`repo.claim_next`:**
  - an atomic `UPDATE … WHERE id=(pick) AND status='queued' RETURNING *`, so several threads may claim safely;
  - fair between owners (the owner whose last job started longest ago goes first), then in creation order.
- **Budgets and limits:**
  - `config.LANE_THREADS[lane]` is the CPU budget and `config.LANE_MAX_RUNTIME_S[lane]` the time limit;
  - both are keyed by lane and would need entries for any new lane;
  - a watchdog `threading.Timer` calls `procs.kill_job`.
- **Child processes:** `procs` registers every child per job and puts it in one process-wide Windows Job Object with `KILL_ON_JOB_CLOSE` (M8 S8), so children die with the app. `procs.run_child` runs a Python child with stdin, a watchdog and peak-memory reading, and the ASR worker uses it.
- **Recovery** (`repo.recover_after_restart`): active jobs whose expected output exists and validates complete; **every other active job becomes `interrupted` and is never retried automatically**.
- **Limits:** `MAX_QUEUED_PER_OWNER = 50` counts every job type together.
- **Schema:**
  - the `jobs.status` CHECK allows `queued, validating, scheduled, processing, completed, failed, cancelled, interrupted`; adding a status would need a table rebuild;
  - `projects.kind` already allows `generation`; `media_assets.role` already allows `generated`.

### 1.3 Other reusable pieces

- **Model manager** (`studio_api/models.py`):
  - allow-listed single files and Hugging Face bundles, pinned to a 40-character revision, with SHA-256 per file;
  - HTTPS from listed hosts only, with redirects re-checked;
  - `BUNDLE_MAX_BYTES` = 2 GiB; a free-space factor of 1.10;
  - staging, then a single move; a lock file.
- **Security baseline** (`docs/SECURITY.md`, M8 S1):
  - sign-in, CSRF and the Origin check (`Origin: null` refused);
  - per-owner composite keys;
  - the route classification table in `tests/test_security_sweep.py`.
- **Dependency policy:**
  - pinned core;
  - the hash-locked ASR set with the 14-day rule (`tools/lock_asr.py`);
  - `tools/run_audits.py`.

### 1.4 Old code (`generator.py`), reference only (D1)

| # | Problem | Consequence |
|---|---|---|
| L1 | The Stable Diffusion loader sets `safety_checker = None` | Phase 4 needs its own content policy (§5.7) |
| L2 | Results fetched with `urlretrieve` from any URL: no host check, no size cap, no validation | Allow-listed hosts, caps, validation (§4.5) |
| L3 | `from_pretrained(model_id)`: no revision pin, no hash | Pinned, hashed bundles |
| L4 | The Kling token refresh (`attempt % 750 == 749`) can never run within its 180-attempt loop | The code was never tested |
| L5 | `dall-e-3` and `kling-v1` are hard-coded | Model ids live in the registry |
| L6 | No tests | — |

### 1.5 The owner's computer (read 2026-12-16; not a benchmark)

- AMD Ryzen 7 7800X3D, 8 cores;
- 31.1 GB RAM;
- **NVIDIA GeForce RTX 5070 Ti, 16,303 MiB VRAM, compute capability 12.0 (Blackwell), driver 610.88**;
- 704 GB free on C:.
- PyTorch, diffusers and keyring are not installed. ONNX Runtime 1.32 is installed, with the CPU provider only.

## 2. Requirements and feature scope

### 2.1 Product principles (owner's standing rules)

1. One click where possible: working defaults, and an Advanced section that is closed by default.
2. **Never make the user split, trim or shrink their media.** If a model needs a smaller input, the app prepares its own temporary copy for that request (§4.4) and says so. The original is never changed.
3. Free first (§0).
4. Honest labels: a provider shows as available only after a real check, and AI output is labelled as AI output (§5.7).
5. Generated media is ordinary project media: it opens in the Image Studio, goes on the timeline and exports.

### 2.2 Features

Engines: the free local engine first; cloud only with the owner's own key (§5.1). Every model is subject to G0 and the licence checks of §3.3.

| Id | Feature | Nature | Local (free) | Cloud (owner's key) |
|---|---|---|---|---|
| F1 | Text to image | Generative | FLUX.1 [schnell] or FLUX.2 [klein] 4B; SDXL as an alternative | OpenAI image API, Stability, Google (G0 picks) |
| F2 | Image to image | Generative | The same family, image-to-image mode | OpenAI image edit, Stability |
| F3a | **Basic enhancement** | Traditional processing only: brightness, contrast, levels, sharpening, and resizing by resampling. Nothing is invented. Labelled "Enhanced" | Existing Image Studio operations, e.g. `upscale` (Lanczos, already labelled "not AI") | — |
| F3d | **AI upscaling** | A neural network enlarges the picture and may reconstruct plausible detail that was not in the original. Labelled **"AI-enhanced"**, with the disclosure "AI upscaling can add detail that was not in the original" | Real-ESRGAN ×4 or another model that passes G0 and §3.3 | — |
| F3b | **Restoration** | Model-based reconstruction of damaged detail (old photos, faces). Labelled "AI-restored", because a model invents plausible detail | One face or photo restoration model with commercial-use rights (G0; CodeFormer is reported non-commercial and is excluded) | — |
| F3c | **Generative editing** | New content inside a picture: remove an object or text, generative fill, extend the canvas. Labelled "AI-generated"; the content policy applies | LaMa for removal; the local image model's inpainting for fill | OpenAI edit, Stability inpaint/outpaint |
| F4 | Text to video | Generative | Wan 2.2 TI2V-5B, if G0 shows it is practical on 16 GB (P4-Q10) | Kling, Google Veo, Runway (G0 picks) |
| F5a | **Motion effects** (Ken Burns, slideshow) | **Not AI.** FFmpeg pans, zooms and transitions over the user's own pictures. Never called "AI video" and never labelled AI-generated | FFmpeg (exists; CPU) | — |
| F5b | **AI image to video** | Generative: a model invents motion and new frames | Wan 2.2 TI2V-5B image mode; CogVideoX only if Wan fails G0 | Kling |
| F6 | Workflows and integration | Open in Image Studio, add to timeline, use as background, variations, regenerate, history | — | — |
| F7 | Extensibility | A new provider is one adapter plus one registry entry, plus a feature component if it adds a new kind of control | — | — |

**Label classification for F3** (revision 3). The label follows what the processing can do, not which tool was used:

| Processing | Feature | Label |
|---|---|---|
| Traditional brightness, contrast, levels, sharpening, resampling resize | F3a | Enhanced |
| AI upscaling (a model may reconstruct detail) | F3d | AI-enhanced, with disclosure |
| Photo and face restoration | F3b | AI-restored |
| Generative fill, object or text removal, canvas extension | F3c | AI-generated |

Phase 3 Image Studio operations keep their existing names and labels: `upscale` says "Lanczos, not AI", and `ai_deblur` (Real-ESRGAN) is marked as a neural-network operation. This plan does not change them. Adding Phase 4 metadata labels to Phase 3 operation outputs would be a separate, approved change.

F5a and F5b are separate items in the UI, the capability report, the metadata and the tests. A motion-effect file never carries an AI-generated label or badge, and an AI video always does (§5.7). The capability id `ken_burns` stays the F5a id.

### 2.3 Out of scope

- Owner-paid generation and payment infrastructure (P4-Q2).
- Training and fine-tuning.
- Text-to-speech and music generation.
- Likeness and face-swap features.
- Reels & Shorts (parked).
- Desktop packaging.

## 3. Provider and model evaluation

### 3.1 Criteria (scored in G0)

1. Licences (§3.3).
2. Quality, on a fixed prompt set reviewed by the owner.
3. Speed and peak VRAM and RAM on the RTX 5070 Ti.
4. Hardware floor.
5. Download and disk size.
6. Runtime dependencies and their advisories.
7. Cloud price from the official page, and how the provider reports actual usage (§5.5).
8. API stability and deprecation dates; support for idempotency keys or lookup by client id (§4.5).
9. Data retention and training on customer data.

### 3.2 Candidates from the 2026-12-16 desk research (all *to verify*)

**Local, images.**
- FLUX.1 [schnell]: reported Apache-2.0.
- FLUX.2 [klein] 4B: reported Apache-2.0. Its 9B variant and FLUX.1/FLUX.2 [dev] are reported non-commercial, so they are excluded.
- SDXL 1.0: CreativeML Open RAIL++-M; commercial use with use restrictions.
- SD 3.5: Community Licence, reported free only below US$1M revenue, so it is not a default.

**Local, video.**
- Wan 2.2 TI2V-5B: reported Apache-2.0. Reported VRAM needs range from 8 GB (quantised, offloaded) to 24 GB.
- LTX: licence differs by version, reported free below US$10M revenue.
- HunyuanVideo: territory exclusions reported, so it is excluded.
- CogVideoX-5B: to re-check.

**Local, cleanup.**
- LaMa: reported Apache-2.0, ONNX, works on CPU.
- GFPGAN: reported Apache-2.0.
- CodeFormer: reported non-commercial, so it is excluded.

**Cloud.**
- OpenAI image API:
  - billed per token; summaries suggest about US$0.005–0.21 per 1024² image;
  - model names and retirement dates are changing quickly, and the current status of DALL·E 3 was not found.
- Kling:
  - prepaid units per second of output; summaries suggest about US$0.04–0.24 per second;
  - one summary says API packs start at US$700.

**D2 (approved conditionally):** free local generation first; cloud only through the owner's own key at first (§5.1).

### 3.3 Licence verification (required for every model, before the registry may list it)

Each model gets a licence record. A missing or unclear item blocks the model:

1. **Code licence:** the inference code we run or adapt (repository, licence file, commit).
2. **Weight licence:** the licence of the exact weight files at the pinned revision. It is often different from the code licence.
3. **Commercial-use rights for outputs:** whether the owner may sell or ship outputs, and any revenue threshold, territory exclusion, attribution duty or acceptable-use policy that is passed on to users.
4. **Provider terms (cloud):** output ownership, data retention and use for training.

The record keeps the official URL, the date read, the SHA-256 of the licence text as read, and a reviewer sign-off. A test makes sure every registry entry has a complete record.

### 3.4 Sources consulted (third-party; G0 replaces each with the official page)

pricepertoken.com/gpt-image-pricing; costgoat.com/pricing/openai-images; aitokenprice.com/image-generation-pricing; developersdigest.tech (image and video pricing, Oct 2026); costgoat.com/pricing/kling; costperclip.com/tools/klingapi; renderful.ai/blog/kling-api-pricing; eesel.ai/blog/kling-ai-pricing; ltx.io/compare/open-weights-video-models (published by Lightricks); spheron.network/blog/ai-video-generation-gpu-guide; thecascadehub.com; techiehub.blog; localaimaster.com; en.wikipedia.org/wiki/Flux_(text-to-image_model); artificialguy.com/blog/flux-licensing-commercial-use; valuestreamai.com/free-models/flux-2-dev; topuseai.com.

## 4. Architecture and technical design

### 4.1 Overview

```text
Feature components (React)               Flask Studio API                    Worker lanes (one process)
TextToImagePanel, ImageToImagePanel,     generation_api.py                    heavy  (1 thread)  FFmpeg, Phase 3 work, F5a
CleanupTools (in Image Studio),   ──►    permission check (§5.3),     ──►     light  (1 thread)  Phase 3 light work
VideoGenPanel, MotionEffectsPanel        registry validation (§4.2),          gpu    (exactly 1) local worker process
  read options from the registry         limits and cost check (§5.4-5.5)     remote (N threads) cloud adapters
  ◄── Socket.IO job progress (existing)  journal + generations rows (§4.6)    output validated, moved, recorded
```

New code lives in `studio_api/generation/`:
- `registry.py`;
- `jobs.py`;
- `local_worker.py` (the child process);
- `adapters/` (one per cloud provider);
- `journal.py` (§4.5);
- `keys.py`;
- `costs.py`;
- `permissions.py`;
- `generation_api.py`.

The frontend gets `features/generation/`, with one component per feature.

### 4.2 Provider registry, and the UI kept separate (D3, revised)

**The registry (server-side, authoritative) holds:**
- provider `id`, `kind` (`local` | `cloud` | `ffmpeg`) and supported features (F1 … F5b);
- **availability**, from real checks (runtime installed, bundle installed and verified, key present, permission granted);
- **model selection**: the allowed model ids and revisions, and the default per feature. They are chosen by the owner in configuration, never by the browser;
- **parameter validation**: for each feature, the allowed sizes, durations, counts, strength, steps and seed range, per provider and model. Every request is validated here before a job is created (422 with a code). The browser's options are only a convenience.
- licence record (§3.3), cost function (§5.5), API and result host allow-lists, and idempotency support (§4.5).

The registry exposes `GET /api/v2/generation/providers`: for each feature, the available providers with their allowed parameter ranges.

**The UI does not generate itself from the registry.** Each feature has its own component, designed for its workflow:
- the text-to-image panel;
- the image-to-image panel with its source picker and strength slider;
- the cleanup brush inside the Image Studio;
- the video panel;
- the motion-effects panel.

Components read option lists and ranges from the endpoint, so a new provider for an existing feature needs no page change. A new feature, or a control that doesn't exist yet, gets a component of its own.

The adapter interface:
- `check()`;
- `validate(params)`;
- `estimate(params)`;
- `submit(params, inputs, idem_key)`;
- `lookup(idem_key)` (optional);
- `poll(remote_id)`;
- `fetch(remote_id, dest)`;
- `cancel(remote_id)`;
- `usage(response)`, which reports actual usage when the provider gives it.

### 4.3 Job lanes and lane-specific claiming (D4, revised)

**Lane table** (replaces `LANES`). A job type declares its lane, which is one of these four:

| Lane | Threads | CPU budget | Time limit | Claims |
|---|---|---|---|---|
| `heavy` | 1 (unchanged) | `HEAVY_THREADS` (unchanged) | `AIKINZ_HEAVY_MAX_RUNTIME_S` (unchanged) | every queued type **not registered to light, gpu or remote**, including unregistered types (unchanged meaning) |
| `light` | 1 (unchanged) | `LIGHT_THREADS` (unchanged) | unchanged | only light types (unchanged) |
| `gpu` | **exactly 1, not configurable** | small (the worker mostly waits on the GPU; G0 sets it) | `AIKINZ_GPU_MAX_RUNTIME_S` | only gpu types |
| `remote` | `AIKINZ_REMOTE_CONCURRENCY`, default 2, range 1–8 | 1 | `AIKINZ_REMOTE_MAX_RUNTIME_S` | only remote types |

**Claiming:**
- `Worker.claim(lane)` becomes explicit per lane:
  - `light`, `gpu` and `remote` call `claim_next(include_types=types_of(lane))`; an empty list claims nothing;
  - `heavy` calls `claim_next(exclude_types=types_of("light") ∪ types_of("gpu") ∪ types_of("remote"))`.
- With no gpu or remote types registered, this is **exactly today's query**, so Phase 3 behaviour is unchanged by construction.
- Unknown types keep going to the heavy lane and failing cleanly, as `test_runner_lanes.py` expects.
- `claim_next` itself, its fairness order and its atomic `UPDATE … RETURNING` are not changed. Several remote threads may claim at once safely, because the update only succeeds on a row still `queued`.

**Threads:**
- `Worker.start` starts the heavy, light and gpu threads once each, and the remote lane's N threads;
- all share the one instance lock, stop signal and wake signal;
- a wake signal goes to every lane, as now.

**Termination per lane:**
- The watchdog uses the lane's own time limit.
- `procs.kill_job` already works per job, so cancelling a GPU job kills only its worker process.
- The GPU lane's single thread guarantees that at most one model process holds VRAM.

**Tests (G1, written first):**
1. Every Phase 3 test in `test_runner_lanes.py` passes unchanged.
2. With heavy, light, gpu, remote and unknown types all queued, each lane claims only its own; heavy claims heavy and unknown.
3. With 3 gpu jobs queued, at most one is ever in `validating`/`scheduled`/`processing` (a concurrent claim test using threads and a barrier).
4. With `AIKINZ_REMOTE_CONCURRENCY=3`, exactly 3 remote jobs run at once and a 4th waits; the setting is clamped to 1–8.
5. A long gpu job and a long remote job never delay a heavy or light job (starvation test with blocking fake handlers).
6. Each lane's time limit and CPU budget apply to its own jobs.
7. Owner fairness is preserved within each lane.
8. `register_job_type` refuses unknown lanes.

### 4.4 Local models and the worker contract

**Isolated runtime (D5, approved).**
- PyTorch with CUDA, diffusers and their dependencies go into a separate hash-locked `requirements-gen.lock.txt` (14-day rule), installed into its own environment.
- The core never imports torch.
- When the runtime is missing, the local providers show "missing" with the reason, and nothing else is affected.
- G0 also evaluates ONNX Runtime with CUDA or DirectML for the models that have ONNX exports.

**Worker contract**, enforced by the parent and tested:

1. **Inputs, validated before the worker starts:**
   - each input media belongs to the caller and is not deleted (the existing `_check_inputs_in_tx`);
   - its type is allowed for the feature;
   - its pixels and duration are within the existing caps;
   - the request JSON goes through the registry's parameter validation.
   The worker receives only a JSON request on stdin, plus **copies or derived files inside the job's own tmp folder**. It never receives the path of a stored original.
2. **Preprocessing:**
   - any resize, crop-to-model-size, format conversion or frame extraction is written to the job tmp folder;
   - originals are opened read-only, and the output path can never be an existing media path (the existing `storage.unique_path`).
   - Tests: before and after every feature, each input's SHA-256, size and modified time are unchanged; a test where preprocessing is forced to fail leaves the original unchanged; a test that tries to point the output at an original's path is refused.
3. **Outputs, validated by the parent (revision 3: the parent is authoritative).** The worker's result message is a claim, not a fact. The parent trusts nothing in it until these checks pass, and any failure fails the job with nothing committed:
   - **Result message:** read from the worker's stdout with a byte cap (64 KiB). It must be one JSON object matching a fixed schema: a known version, the job id, and at most N outputs (N from the registry per feature), each with a relative file name and a declared kind. Oversized, truncated, non-JSON, extra-field or wrong-job messages are rejected.
   - **Names:** each name must be a plain relative file name. Absolute paths, drive letters, UNC paths, `..`, path separators, alternate data streams (`:`), reserved Windows device names, and trailing dots or spaces are refused.
   - **Containment:** the parent joins the name to the job tmp folder, resolves it with `os.path.realpath`, and requires the result to be strictly inside the job tmp folder's resolved path (`os.path.commonpath`).
   - **Symlinks and junctions:** the file must be a regular file. Symbolic links, junctions and other reparse points are refused (`os.lstat` and the reparse-point attribute), and so is a job tmp folder that itself became a link. A file with more than one hard link is refused.
   - **Originals:** a resolved output that equals or lies inside any stored media path or the media library folder is refused. Outputs are never written in place: the parent copies the validated file to a fresh path from `storage.unique_path`, then records it.
   - **Type:** the file is identified by its content (magic bytes, then Pillow or FFmpeg), never by its extension. It must be one of the types allowed for the feature (e.g. PNG or WebP for images, MP4/H.264 for video), and it must match the declared kind.
   - **Content checks:** the existing `is_valid_output`, plus the requested dimensions (allowing the model's documented rounding), frame count and duration.
   - **Size:** each file is under the per-feature size cap, and the total of all outputs is under the per-job cap. Sizes are checked with `os.lstat` before the file is opened, and again while it is copied.
   - **Leftovers:** anything in the folder that is not named, or that fails a check, is discarded with the folder.
   - **Tests:** a fake worker that claims `..\..\x.png`, an absolute path, a path to an original, a symlink and a junction pointing outside, a hard link to an original, a `.png` that is really an executable or text, a file over the cap, too many outputs, a 10 MiB result message, malformed JSON, and a result for another job id. Each is refused, and the original's hash, size and modified time stay unchanged.
   - **Collecting outputs without a race (revision 4).** Path checks alone leave a gap: between a check and the copy, a hostile worker could swap a validated file, or the folder itself, for a symlink, junction or hard link. The parent closes the gap in four layers. Each layer would be enough against the swap on its own; together they also cover a worker that left helper processes behind. The name and path checks above remain a first filter only. The handle-based checks below are authoritative, and the content checks above run on the staging copy.
     1. **Nothing hostile is still running.** Each worker runs in its own **per-job Job Object**, nested inside the process-wide one (Windows 8+), without `JOB_OBJECT_LIMIT_BREAKAWAY_OK`, so every process it starts stays in that job. When the worker's result message arrives, or the worker exits, the parent calls `TerminateJobObject` on the per-job object and waits until its active process count is 0. Only then does it open any output. G1 verifies the nesting on the owner's Windows build. If nesting is unavailable, the parent kills the worker's registered process tree and refuses to collect while any process of that job is still alive.
     2. **Handle-based opening, no-follow.** Each output is opened once, with `CreateFileW(GENERIC_READ, FILE_SHARE_READ only, OPEN_EXISTING, FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_SEQUENTIAL_SCAN)` through `ctypes`:
        - `FILE_FLAG_OPEN_REPARSE_POINT` opens a link itself, never its target;
        - the share mode refuses `FILE_SHARE_WRITE` and `FILE_SHARE_DELETE`, so while the handle is open the file cannot be written, renamed, deleted or replaced by anyone.
        Every check is made **on that handle**, never on the path again:
        - `GetFileInformationByHandleEx`: no reparse point (`FileAttributeTagInfo`), not a directory, exactly one link (`FileStandardInfo.NumberOfLinks == 1`);
        - `GetFinalPathNameByHandleW`: the final path must lie inside the job tmp folder's final path, recorded when the parent created that folder.
        The job tmp folder itself is opened the same way when it is created, and held open with delete sharing denied until collection ends, so it cannot be renamed or swapped for a junction.
     3. **Copy, then validate the copy.**
        - The parent creates a new staging file with `CREATE_NEW` (it fails if anything already exists there), under a random name in a parent-only staging folder on the library volume that is never passed to the worker.
        - It copies bytes **from the open handle** into it, counting bytes against the size cap as it goes, and stops when the cap is exceeded.
        - Every content check (magic bytes, Pillow or FFmpeg, dimensions, frames, duration) runs on the **staging copy**. The worker's file is never read again after the copy.
        - The copy is then moved to its final `storage.unique_path` with `MoveFileExW` **without** `MOVEFILE_REPLACE_EXISTING` (§5.3 output commit), so it can never replace an existing file, and stored originals in particular.
        - The worker's files are never opened for writing, so nothing is ever written through a link.
     4. **Restrictive folder permissions.** The job tmp folder is created fresh by the parent, with a random name. Its ACL has inheritance switched off and grants access only to the server's Windows account and SYSTEM, so other local accounts cannot plant links in it.
        - The worker runs as the same account, so the ACL does not restrict the worker. Layers 1–3 do that.
        - G0 also evaluates running the worker with a restricted token (low integrity level, or an AppContainer) that can write only to its tmp folder. This is a possible extra layer, not relied on.
     - **Hostile tests (G3, Windows):**
       - a test-only hook pauses the parent **during the copy**, after it has opened the handle, while a separate attacker thread (same account) tries to replace the output with a junction, a symlink (where the test account may create one; otherwise skipped and counted) or a hard link to an original, to rename it, to delete it, and to replace the tmp folder with a junction. Every attempt fails with a sharing violation, and the copy contains only the original bytes;
       - the same swap made **before** the handle is opened: the handle sees a reparse point or a link count of 2, and the output is refused;
       - a worker that starts a grandchild which keeps rewriting the output: the grandchild is gone before collection begins;
       - a staging name that already exists: `CREATE_NEW` fails, and nothing is overwritten;
       - in every case, each original's SHA-256, size and modified time are unchanged, and no file outside the job tmp folder and the staging folder was read or written.
4. **Execution time:**
   - the lane time limit plus a per-feature limit from the registry;
   - a heartbeat at least every 30 s (the worker reports diffusion steps); no heartbeat for 120 s is treated as a hang.
5. **Termination:**
   - the worker runs through `procs.run_child`, so it is in the Job Object and dies with the app;
   - cancel, timeout and hang kill the whole worker process, which frees its VRAM;
   - tests prove that the child process is gone after cancel, timeout, hang and app stop, and that the next GPU job then starts.
6. **Failures:**
   - running out of memory becomes a plain message with a suggestion, such as a smaller size;
   - any crash becomes `failed` with the worker's last log lines in the job log, never in the browser.

**Downloads:**
- generation bundles join the model manager (pinned revision, SHA-256 per file);
- they are **owner-only** (§5.3);
- each bundle records its own size cap, under a global evaluation ceiling of 40 GB (P4-Q8);
- disk safeguards are in §5.4.

### 4.5 Cloud submissions: the journal and uncertain submissions

**The crash window.** After the request is sent, there is a moment when the provider may have accepted it and started charging while the app has not yet recorded the remote id. A crash there loses the remote id. The journal closes that window where possible and makes the rest visible.

**The journal** (new table, §4.6). One row per paid request, with these states:

```text
prepared ──(send)──► sending ──(response with remote id)──► submitted ──► completed | failed | cancelled
                        │
                        └─(crash, timeout or connection lost with no response)──► uncertain
```

1. **Before any network call**, in one transaction:
   - a `prepared` row is written, with a fresh random **idempotency key** (128 bits) and the request fingerprint (provider, model, a hash of the validated parameters and inputs);
   - its state then moves to `sending`.
2. The request is sent **with the idempotency key**:
   - in the provider's idempotency header or field where the provider supports one;
   - otherwise in a client task-id field where the provider supports lookup by it.
3. When the response arrives, the row moves to `submitted` with the remote id (asynchronous providers), or straight to `completed` with the result (synchronous image APIs).
4. **Recovery at start-up, for rows in `sending`:**
   - **The provider supports idempotency keys:** the same request is re-sent with the **same key**. The provider guarantees that this returns the original task and does not create or charge a second one. This is the only case where anything is re-sent, and it is never a new charge.
   - **The provider supports lookup by client id:** the provider is asked for the task with that id. If it is found, the row moves to `submitted` and normal polling continues. If the provider definitely reports that no such task exists, the row moves to `failed` ("not accepted by the provider").
   - **Neither, or the provider gives no definite answer:** the row moves to **`uncertain`**. The job becomes `interrupted`, using the existing status (no change to the `jobs` CHECK), with the reason "The request may have reached <provider> and may have been charged. AI Kinz did not resend it." The UI shows an **Uncertain submissions** notice with the time, provider, prompt, the estimate and the estimated maximum exposure (or "amount unknown"; never called a guaranteed maximum, §5.5), and offers *Check your provider account* and *Generate again* (a new request with a new key, after a confirmation that names the possible double charge). **Nothing is ever resubmitted automatically.**
5. **Recovery for `submitted` rows:** polling and fetching resume using the stored remote id. Nothing is re-sent.
6. Cloud job types are `retry_safe=False`. A manual retry is a new journal row with a new key, after the same confirmation.

**G0 verification of idempotency and lookup (revision 3).** For each provider, G0 checks the official API documentation, and where it is silent asks the provider in writing. These items are recorded with source URL and date:

1. **Retention:** how long the provider remembers an idempotency key or client task id. The recovery window must be longer than the app's realistic downtime; otherwise rows older than the retention period become `uncertain`.
2. **Scope and account isolation:** whether keys are scoped to the API key, the account, the organisation or the project, and that another account's key can neither collide with ours nor reveal our task.
3. **Concurrency:** what happens when two requests with the same key arrive at the same time. Exactly one task must be created and charged.
4. **Payload matching:** whether a replay with the same key but a different body is rejected, ignored or treated as a new request. The adapter always replays the byte-identical stored request.
5. **Original still processing:** what a replay or lookup returns while the first task is still running, and that it does not start a second task.
6. **Original task id:** whether a replay returns the original task id, so polling and fetching continue on the original task.

A provider counts as supporting **idempotency** only if items 1–6 are all confirmed. It counts as supporting **lookup by client id** only if retention, scope and the still-processing behaviour are confirmed, and if a lookup can tell "not found" apart from "not yet visible". **If any required guarantee cannot be verified, the provider is treated as supporting neither**, and every crash in `sending` becomes `uncertain`. Kling is reported to accept a client-supplied task id, and the OpenAI image API is synchronous. Both are unverified, so both are "neither" until G0. The fake-provider suite (§7) covers each of the six behaviours, including the bad answers.

### 4.6 Data model (migration 0009 and a users-database change; at implementation only, each needs approval then)

- **`generations`:**
  - `id`, `owner_user_id`, `project_id`, `job_id`, `output_media_id`;
  - `feature` (F1 … F5b), `provider_id`, `model_id`, `model_revision`;
  - `prompt`, `negative_prompt`, `params_json`, `seed`;
  - `label` (`ai_generated` | `ai_restored` | `ai_enhanced` | `enhanced` | `motion_effect`);
  - `created_at`.
- **`generation_submissions`** (the journal):
  - `id`, `owner_user_id`, `job_id`, `provider_id`;
  - `idem_key`, `fingerprint`;
  - `state` (`prepared` | `sending` | `submitted` | `uncertain` | `completed` | `failed` | `cancelled`);
  - `remote_id`;
  - `estimated_cost`, `estimated_currency`;
  - `exposure_max_estimate` (an estimated maximum under the recorded prices and request assumptions, not a guaranteed maximum charge; empty when it cannot be estimated, §5.5);
  - `counted_cost` and `counted_basis` (the one amount this submission contributes to committed spend, and which rule chose it, §5.5);
  - `reported_cost` (a charge the provider states directly), `usage_json` and `calculated_cost` (provider-reported usage × the recorded price list), `cost_currency`;
  - `resolution` (`open` | `provider_confirmed` | `owner_confirmed_charged` | `owner_confirmed_not_charged`), and the owner-entered charge if one was given;
  - `created_at`, `updated_at`.
- **`generation_admissions`** (revision 4, the durable rate-limit record, §5.4):
  - `id`, `owner_user_id`, `rate_class` (`local` | `cloud` | `motion`), `feature`, `job_id`, `admitted_at`;
  - written in the same transaction as the job; never updated or deleted when the job fails or is cancelled;
  - pruned only once older than 48 hours, after the longest window has passed.
- All three use per-owner composite keys like every table.
- **Users database** (`aikinz_users.db`, P4-Q4):
  - a `role` column (`owner` | `trusted` | `standard`, default `standard`);
  - a `local_generation` flag (default 0);
  - a `perm_version` counter (default 0), incremented on every role or flag change (§5.3, revision 4);
  - all three added with `ALTER TABLE … ADD COLUMN`, without a table rebuild;
  - a partial unique index `one_owner ON users(role) WHERE role = 'owner'`, and a `BEFORE DELETE` trigger that aborts deleting the owner row (§5.3);
  - a `role_changes` audit table: who, whom, old role, new role, how (tool or web), and when.

### 4.7 Frontend and workflow

- The **Generator page** keeps its mode tabs. Each tab shows its feature component:
  - the prompt;
  - a source picker where needed;
  - size or shape;
  - the provider (defaulting to the best available free one);
  - one **Generate** button;
  - the time estimate, and for cloud the *estimated* cost.
  Advanced settings are closed by default.
- **Motion effects** (F5a) have their own panel, outside the AI tabs, worded "Motion effect from your pictures (not AI-generated)".
- **Running:** the existing progress events, Cancel, and the Queue page.
- **Results:** Open in Image Studio, Add to timeline, Use as background, Variations, Regenerate, Download, Delete; the label badge (§5.7).
- **History** tab.
- **Cleanup** (F3a/F3b/F3c/F3d) lives inside the Image Studio as versions, with its own tool panel: a brush for removal and fill.
- **Settings:**
  - API keys (owner only, §5.1);
  - Users and permissions (owner only, §5.3);
  - spending caps (§5.5).
- **Model Center:** generation bundles show size, licence record, minimum VRAM and disk check. Install and Remove are owner-only.
- The Phase 3 quality bar applies: keyboard, axe, and large files.

## 5. Security and configuration

### 5.1 API keys (D6, revised)

- **Owner only, at first (P4-Q3).** Cloud keys may be saved, replaced, tested and removed only by the user with `role=owner`. Cloud generation is available only to that account. Trusted and standard users never use cloud providers. Extending cloud use to other users is a later, separate decision.
- **Storage:**
  - a Windows Credential Manager **generic credential**, written and read with `CredWriteW`, `CredReadW` and `CredDeleteW` through `ctypes` (no new package, P4-Q5);
  - persistence `CRED_PERSIST_LOCAL_MACHINE`;
  - target name `AIKinz/provider/<provider_id>`.
- **The real security boundary, stated plainly:**
  - Credential Manager encrypts stored credentials with **DPAPI under the Windows account that runs the server**. Any process running as that Windows account can read every one of them with `CredReadW`. That includes the AI Kinz server itself, any other program the operator runs, and malware running as that user.
  - **Application user ids give no isolation inside Credential Manager.** Putting an app user id in the target name would only be a naming convention. Revision 1's per-user target names are withdrawn.
  - An administrator of the computer can also get at them, with more effort.
  - **The server operator can read every credential the server handles.** For the owner's own key on the owner's own computer, this is acceptable and expected.
  - This model must never be described as protecting one app user's key from another, or from the operator.
- **DPAPI evaluated as the alternative:**
  - `CryptProtectData` with user scope gives the same boundary (the Windows account) and would store the encrypted blob in our own file instead of the vault;
  - optional entropy adds no real protection if the entropy is stored next to the blob;
  - machine scope is weaker (any account on the computer).
  - Credential Manager is chosen because the owner can see and remove the entry in Windows' own Credential Manager window.
  - G1 verifies both calls on the owner's Windows build (P4-Q5: "subject to security verification").
- **Where keys never appear:**
  - the studio database, `config_json`, job events, logs, error messages, Socket.IO payloads and API responses;
  - the browser, which sends a key once over `PUT /api/v2/generation/keys/<provider>` and afterwards sees only "saved, ending …abcd";
  - a redaction layer covers logs and errors;
  - a test plants a known key and searches every log, database row, job event and response for it.
- **"Test key" does not assume a request is free:**
  - the registry records, per provider and from the official documentation (G0), whether a free validation call exists, for example listing models or reading the account balance;
  - if one exists, *Test* uses it and says "no charge expected";
  - if none is documented, *Test* only checks the key's format and the TLS connection to the provider host, and says "the key will be checked on your first generation";
  - a paid test generation is offered only as an explicit choice, with its estimated cost shown and a confirmation;
  - the adapter test asserts that *Test* never calls a generation endpoint unless that choice is confirmed.

### 5.2 Environment configuration

New `AIKINZ_*` variables in `studio_api/config.py`, with safe defaults:
- `AIKINZ_GEN_ENABLED` = 0;
- `AIKINZ_GEN_CLOUD` = 0;
- `AIKINZ_GEN_RUNTIME` (path of the generation environment);
- `AIKINZ_GEN_MAX_BUNDLE_GB` = 40 (a provisional evaluation ceiling);
- `AIKINZ_GEN_DISK_RESERVE_GB` = 20;
- `AIKINZ_GPU_MAX_RUNTIME_S`;
- `AIKINZ_REMOTE_CONCURRENCY` = 2;
- `AIKINZ_REMOTE_MAX_RUNTIME_S`;
- the queue and rate-limit variables listed in §5.4.

Keys are never read from environment variables (one storage path only).

### 5.3 Roles and permissions (P4-Q4)

**Roles** live in `aikinz_users.db`:
- **owner**: exactly one account;
- **trusted**: set by the owner;
- **standard**: the default for every account, including every self-registered account.

The first owner is set **outside the web app**, with a command-line tool run by the operator (`tools/set_role.py`). No web route can make anyone owner. Only the owner can change trusted and standard roles. A user can never change their own role.

**Exactly one owner (revision 3).**
- **In the database:**
  - the partial unique index `one_owner` makes a second owner row impossible, whatever code path tries;
  - the `BEFORE DELETE` trigger refuses deleting the owner row;
  - every role write runs in one `BEGIN IMMEDIATE` transaction, so two tool runs cannot interleave.
- **`tools/set_role.py`, the only way to assign or move ownership:**
  - **Server stopped (revision 4):** every role write in the tool runs only while the AI Kinz server is stopped. The tool takes the server's instance lock itself, and refuses with "Stop AI Kinz first" if it cannot. G1 verifies that the existing instance lock can be tested from another process; if it cannot, a lock file in the data folder is added for both. So every live role change goes through the web app and the permission gate below.
  - **Bootstrap:** `--bootstrap-owner <username>` works only while no owner exists. Once one exists it refuses, so it cannot create a second owner or replace the current one.
  - **Transfer:** `--transfer-owner <username>` needs the **current owner's username and password**, typed at the prompt and checked against the stored hash. In one transaction the old owner becomes `trusted` and the target becomes `owner`. The target must be an existing account.
  - **Transfer is refused while the current owner has unresolved cloud submissions** (`sending`, `submitted` or `uncertain`, §4.5), or running cloud jobs, so paid work never changes hands half-way. Cloud keys stay with the Windows account, and the tool reminds the operator to replace or remove them.
  - **No self-promotion:** the tool and the web app never let an account raise its own role. A transfer always names a different target account.
  - Trusted and standard changes are also possible in the tool, but only with the current owner's password and with the server stopped.
  - Every change is written to `role_changes`.
- **In the web app:**
  - no route sets or clears `owner`;
  - the owner's Users page changes only `trusted` ↔ `standard` and the `local_generation` flag;
  - the owner cannot demote themselves on the web.
- **Owner deletion and deactivation.** At `1b09627` there is no account deletion or deactivation feature (`auth.py` has login, register, logout and forgot password only). If one is added later:
  - the owner account can be neither deleted nor deactivated until ownership has been transferred (the trigger and the feature's own check);
  - a deactivated trusted user is treated as a revoked user (below).
- **Lost owner password:** the existing forgot-password flow applies. If the owner account cannot be recovered that way, `--recover-owner <username>` runs only with the server stopped (the instance lock is free) and an explicit `--i-am-the-operator` confirmation. It does a transfer in one transaction and records it as `how = recovery`.
- **The honest limit:** anyone who can write `aikinz_users.db` as the owner's Windows account can change roles directly, just as they can read keys (§5.1, A5). The database constraints stop mistakes and application bugs; they do not stop the operator.
- **Tests:** a second-owner insert is refused by the index; owner delete is refused by the trigger; bootstrap is refused once an owner exists; transfer with a wrong password is refused; transfer with unresolved cloud submissions is refused; self-promotion through the tool and every web route is refused; concurrent tool runs cannot produce two owners or none.

**Permission checks at three points (revision 3).** Permission is never taken from the job row or the session. It is read fresh from `aikinz_users.db` at each point:
1. **At submission:** by the route, before the job and the journal row are created (403).
2. **When the worker starts the job:** after `claim_next` and before any preprocessing, model load, GPU work or network call. If permission is gone, the job ends as `cancelled` with the reason "Permission for this feature was withdrawn before it started". No paid request is sent and no GPU work is done.
3. **Before output is committed:** after validation and before the media row, the `generations` row and the move into the library. If permission is gone, the output is discarded and the job ends as `cancelled` with the same kind of reason. For a cloud job whose request was already sent, the journal row keeps its cost record, so any charge stays visible to the owner.

**When the owner withdraws permission** (a trusted user loses `local_generation`, or is set to `standard`):
- in the same request, every **queued** generation job of that user is cancelled;
- every **running** GPU job of that user is cancelled through the existing cancel path (`procs.kill_job`), which frees the GPU;
- check 2 catches any job claimed between the change and the sweep, and check 3 catches any job that finishes in that moment, so no queued or running job can complete under the old permission;
- the user sees a plain reason on each job.

Cloud is owner-only, so no other user ever has a cloud job to revoke. An ownership transfer is refused while cloud work is unresolved (above).

**Tests:** permission withdrawn while queued (cancelled at the sweep, or at check 2 if the sweep is bypassed); withdrawn while running (process killed, no output committed); withdrawn between the end of the worker and the commit (output discarded); role restored before the job starts (the job runs normally).

**Serialising permission changes (revision 4).** A fresh check alone still leaves a window: a role could change just after the check and before the protected action commits. And `aikinz_users.db` and the studio (job and media) database are separate files, so no single database transaction can cover both. The race is closed in the one place both are used: the server process.

- **One process writes roles while the server runs.** The server is a single process (instance lock). The role tool works only while the server is stopped (above). So while the server runs, every role or `local_generation` change goes through the owner's web route, inside that process.
- **The permission gate:** a process-wide readers-writer lock, `permissions.gate`, with writer preference so that a role change cannot be starved. It is a small class on `threading.Condition`, with no new package.
  - **Read side (protected actions).** Each of these holds the read side **from its permission check until its studio-database commit**:
    1. **Submission:** check → (in one `BEGIN IMMEDIATE` studio transaction) rate and queue admission (§5.4), job row, journal row → commit → release.
    2. **Worker start:** check → move the job from claimed to `processing` and record the `perm_version` that was checked → commit → release. Preprocessing and GPU work happen after release, and they are covered by the sweep below.
    3. **Output commit:** the output is first copied and validated into a staging file in the library volume (§4.4) **without** the gate. Then: check → atomic rename of the staged file to its final unique path → media row and `generations` row → commit → release. If the check fails, the staged file is deleted and nothing becomes visible. The gate is held only for a rename and a small transaction, never for a large copy.
  - **Write side (role changes).** The owner's role route holds the write side **from before its users-database transaction until its studio-database sweep has committed**:
    1. users database: update `role` / `local_generation`, increment that user's `perm_version`, add a `role_changes` row → commit;
    2. studio database: cancel the user's queued generation jobs, mark their running ones for cancellation → commit;
    3. release, then kill the marked jobs' processes through `procs.kill_job`. A killed job can no longer reach check 3, because check 3 needs the read side and re-reads the role.
  - **The result:** every protected action is ordered either wholly before a role change (it was authorised when it committed, and the sweep then cancels or kills whatever it started) or wholly after it (its check sees the new role and refuses). No action can commit under authorisation that has already been withdrawn.
- **Crash between the two commits.** If the server stops after the users-database commit and before the sweep commits, the **start-up sweep** fixes it. It runs in `recover_after_restart`, **before any worker thread starts**: every queued or active generation job is re-checked against the current role, and jobs that are no longer permitted are cancelled with the same reason.
- **Cloud sends.** Cloud is owner-only, and the owner role can change only through the tool with the server stopped. So no role change can happen while a paid request is in flight, and the gate is never held across a network call.
- **Deadlock avoidance:** fixed lock order (gate, then the studio-database transaction, never the reverse); no gate holder waits on a worker thread; the gate is not re-entrant, and nested acquisition is asserted against in tests.
- **Concurrency tests** (test-only pause hooks, `threading.Event`, no sleeps):
  1. Submission paused after its check; revocation started in another thread. The revocation waits for the submission's commit, and its sweep then cancels the new job. The new job never reaches `processing`.
  2. Revocation holding the write side, paused between its two commits; a submission started. The submission waits, then is refused with 403; no job or journal row exists.
  3. Worker start paused after its check; revocation. Ordered as in test 1, and the job is killed before it commits output.
  4. Output commit paused after its check, before the rename; revocation. The revocation waits; the commit completes, because it was authorised when it committed. Reversed order: the commit's check refuses, the staged file is deleted, and no media row exists.
  5. Server killed between the two revocation commits; restart. The start-up sweep cancels the job before any worker thread claims it.
  6. The tool refuses to write a role while the server holds its instance lock.
  7. A writer is not starved by a steady stream of readers.
  8. 50 random interleavings of submissions, worker starts, commits and role changes. Invariant: no job is admitted, started or committed after a revocation of the same user has committed.

| Action | Owner | Trusted | Standard |
|---|---|---|---|
| Use Phase 1–3 features (unchanged) | ✔ | ✔ | ✔ |
| F5a motion effects (FFmpeg, CPU) | ✔ | ✔ | ✔ (normal job limits) |
| F3a basic enhancement (existing Image Studio) | ✔ | ✔ | ✔ (unchanged) |
| Local generation F1, F2, F3b, F3c, F3d, F4, F5b (GPU) | ✔ | only with `local_generation=1`, set by the owner | ✘ |
| Cloud generation | ✔ | ✘ | ✘ |
| Save, test or remove API keys; set spending caps | ✔ | ✘ | ✘ |
| Install or remove **generation** models | ✔ | ✘ | ✘ |
| Change roles and permissions | ✔ | ✘ | ✘ |

**Enforcement:**
- on the server, in one `permissions.require(action)` check on every generation route and job creation, using the role read from the database for each request (never cached in the session);
- the browser only hides controls;
- tests cover every cell of the table, for every route, plus attempts to change one's own role.

**Existing model downloads (P4-Q13: decided No).** Today any signed-in user can download the existing small models (YuNet, Silero, Whisper). **That stays exactly as it is.** Phase 3 permissions and behaviour are not changed. Only the new Phase 4 generation model installations are owner-only. A test asserts that a standard user can still start an allow-listed Phase 3 download, and cannot install a generation bundle.

### 5.4 Generation-specific limits and storage protection

- **Queue limits** (separate from, and inside, the existing 50 per owner):
  - per user: 1 running and 5 waiting GPU jobs;
  - owner only: 2 running and 10 waiting remote jobs;
  - the GPU lane takes jobs fairly between users, as `claim_next` already does.
  - These are the **provisionally approved starting defaults** (P4-Q14), not permanent limits: one global GPU worker; per user, at most 1 running and 5 waiting GPU jobs; remote concurrency 2, configurable from 1 to 8; for the owner, at most 2 running and 10 waiting remote jobs. All are configurable (`AIKINZ_GEN_GPU_WAITING_PER_USER` = 5, `AIKINZ_GEN_REMOTE_WAITING` = 10; the running limits follow the lane thread counts).
- **Rate limits (revision 3: explicit, configurable defaults, proposed for review before implementation):**

  | Variable | Default | Applies to |
  |---|---|---|
  | `AIKINZ_GEN_RATE_LOCAL_PER_MIN_TRUSTED` | 4 | trusted users, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_DAY_TRUSTED` | 100 | trusted users, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_MIN_OWNER` | 10 | owner, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_DAY_OWNER` | 500 | owner, local generation requests |
  | `AIKINZ_GEN_RATE_CLOUD_PER_MIN_OWNER` | 4 | owner, cloud submissions |
  | `AIKINZ_GEN_RATE_CLOUD_PER_DAY_OWNER` | 50 | owner, cloud submissions (spending caps apply as well, §5.5) |
  | `AIKINZ_GEN_RATE_MOTION_PER_MIN` | 6 | every user, F5a motion effects (CPU) |

  - Standard users have no generation access, so they have no generation rate.
  - Windows are sliding (per minute: the last 60 s; per day: the last 24 h).
  - **What is counted (revision 4).** Rev 3 counted `generations` and journal rows. That would have missed local requests that are queued, running, failed or cancelled, because a `generations` row exists only after a success. The source of truth is now the `generation_admissions` table (§4.6):
    - **Policy: every accepted request counts, whatever happens to it afterwards.** That covers queued, running, completed, failed, cancelled by the user, cancelled by a permission withdrawal, timed out, and interrupted by a restart. A request counts from the moment it is admitted.
    - **Not counted:** requests refused before admission (401/403/422/429, a queue limit, the disk reserve, or a spending refusal), because no admission row is ever written for them.
    - Each "Generate" press that creates N jobs (e.g. variations) counts as N.
    - A manual retry or "Generate again" is a new admission.
  - **Atomic check and admit.** The rate and queue check and the admission happen in **one studio-database `BEGIN IMMEDIATE` transaction**: count the user's admissions in each window and their queued and running jobs; refuse with 429 if any limit is reached; otherwise insert the admission row, the job row and (for cloud) the journal row; commit. `BEGIN IMMEDIATE` takes SQLite's write lock at the start, so two concurrent requests cannot both read the same remaining allowance. The whole transaction runs inside the permission gate's read side (§5.3). G1 checks that the existing job-creation code can join this transaction; if it cannot, the admission code calls a repository function that takes a connection already in a transaction.
  - **Durability:** the rows live in the studio database, so restarts, crashes and job deletion do not reset the count.
  - **Tests:**
    - 20 concurrent submissions against a per-minute limit of 4: exactly 4 are admitted and 16 refused with 429;
    - failed, cancelled, queued, running and interrupted requests each still count;
    - refused requests do not count;
    - a restart does not reset the count;
    - the sliding-window boundaries, tested with a controllable clock;
    - deleting a job or its media does not remove its admission.
  - A request over a limit is refused with 429, a plain message and the time until the next allowed request.
  - Values are clamped to 0 (off) … 1000, and a value outside the range falls back to the default with a log line.
  - The numbers are starting proposals for review. G0 measurements may change the GPU ones.
- **Storage protection:**
  - before every job, and again before the output is moved, free space must be at least the expected output size plus `AIKINZ_GEN_DISK_RESERVE_GB`;
  - a per-user quota for generated media (configurable, owner unlimited by default);
  - output size caps per feature;
  - a model download needs the bundle size × 1.10 plus the reserve;
  - the Model Center shows disk use per bundle and offers Remove.
- **Abuse:** standard users have no GPU or cloud access at all (§5.3). Trusted users' GPU use is bounded by the limits above.

### 5.5 Cost accounting and spending protection (revised in revision 3)

**Who pays.** AI Kinz funds no generation and has no payment or billing infrastructure (P4-Q2). A cloud request made with the owner's own API key is charged **by the provider, directly to the owner's provider account**. AI Kinz can estimate, record and refuse to send. It cannot cap, stop or reverse what the provider charges.

**Four different figures, never merged:**

| Figure | Where it comes from | Stored as | Shown as |
|---|---|---|---|
| **Estimated cost** | The registry's cost function × the official price list recorded in G0 (with its date), for the validated parameters | `estimated_cost` | "Estimated: about …" |
| **Provider-reported charge** | A charge amount the provider states directly in its response or billing API | `reported_cost` | "Charged (reported by <provider>): …" |
| **Calculated cost** | Usage the provider reports (tokens, seconds, units deducted) × the recorded price list | `usage_json`, `calculated_cost` | "Calculated from reported usage: … (your provider's bill may differ)" |
| **Uncertain exposure** | A submission whose outcome is unknown (`sending` after a crash, or `uncertain`, §4.5) | `exposure_max_estimate`, `resolution = open` | "Unknown: may have been charged. Estimated maximum under current prices: … (not a guaranteed limit) / amount unknown" |

- An estimate is never shown as a charge, and a calculated cost is never shown as the provider's bill.
- When the provider reports neither a charge nor usage, the UI says "Actual charge: see your provider account".

**Uncertain submissions are not estimates.** The final charge of an uncertain submission is unknown. It may be zero, the estimate, more than the estimate (for example retries on the provider's side, or a longer output), or more than one charge.
- **The app never treats the estimate as a guaranteed figure for it.** For spending protection it counts the **estimated maximum exposure** (`exposure_max_estimate`, revision 4 wording).
- **What the estimated maximum exposure is:** the largest charge the validated request could incur **under the recorded price list and the request assumptions** (for example, the requested maximum duration × the highest applicable per-second rate for that model and mode, × the number of outputs requested).
- **What it is not:** it is **an estimate, not a guaranteed maximum provider charge**. The real charge can exceed it because of:
  - retries on the provider's side;
  - billing rules the recorded price list does not capture (minimum charges, rounding, surcharges, failed-task charges);
  - price changes after the list was recorded;
  - currency conversion;
  - a provider producing more output than requested.
  The UI and this document always call it "estimated maximum", never "maximum" or "limit".
- If it cannot be estimated from the official pricing, the exposure is **unbounded**.

**Spending protection** (owner settings: a cap per provider per month, plus an optional overall cap):
- **One counted amount per submission (revision 4).** Each journal row contributes exactly **one** amount to committed spend, its `counted_cost`. One function computes it whenever the row changes, and records the rule it used in `counted_basis`. Figures are never added together within one submission. The rule, in order:
  1. **Unresolved** (`prepared` after send, `sending`, `submitted`, `uncertain` with `resolution = open`): the estimated maximum exposure. If that is unbounded, the provider is blocked (below).
  2. **The provider reported a charge and the owner entered an amount:** the **larger** of the two. Both are shown, with "These differ: please check your provider bill" when they differ by more than rounding.
  3. **Provider-reported charge only:** that charge.
  4. **Owner-entered amount only** (`owner_confirmed_charged` with an amount): that amount.
  5. **Calculated cost** from reported usage, when neither of the above exists.
  6. **`owner_confirmed_charged` without an amount:** the estimated maximum exposure. If it is unbounded, the owner must enter an amount to resolve the submission.
  7. **`owner_confirmed_not_charged`, or `failed` / `cancelled` before sending:** 0. But if the provider later reports a charge for the row, rule 2 or 3 applies, and the conflict is shown.
  8. **Completed with nothing reported:** the estimate.
- **Committed spend** = the sum of `counted_cost` over the provider's journal rows in the period. Each submission is counted once, so a provider charge and an owner amount for the same submission are never both added.
- **Before every cloud submission:** committed spend + this request's estimated maximum exposure must be within the remaining allowance. This check runs inside the same `BEGIN IMMEDIATE` admission transaction as §5.4, so two concurrent submissions cannot both use the same remaining allowance. Otherwise the request is refused with a plain message: "Unresolved requests could already use your remaining allowance. Check them in Uncertain submissions."
- **While any unresolved submission for a provider is unbounded,** no new submission to that provider is allowed until the owner resolves it.
- **Resolving:** the owner checks the provider account and marks each uncertain submission "charged" (optionally entering the amount) or "not charged". A row becomes `provider_confirmed` automatically when a later lookup or poll confirms it.
- A request whose estimate exceeds the confirmation threshold still needs an explicit confirmation, as before.

**What the app never claims.**
- The local cap is a **safeguard against starting new requests**. It does not guarantee that the provider will not charge more.
- Charges can exceed it because of uncertain submissions, provider-side pricing changes, rounding, retries on the provider's side, or use of the same key outside AI Kinz.
- The Settings page, the cap dialog and the confirmation say this in plain words: "AI Kinz stops sending requests at your cap. Your provider bills you directly and may charge more. Set a limit in your provider account as well."
- The provider's bill is always the real figure.

**Tests:**
- each figure is stored and shown separately;
- an uncertain submission counts at its estimated maximum exposure, not its estimate, and is never labelled a guaranteed maximum;
- every rule of the counted-amount order, including a provider charge and an owner amount on the same row (the larger counts once, never the sum) and a late provider charge on a row marked "not charged";
- two concurrent submissions against an allowance that fits only one: exactly one is admitted;
- an unbounded uncertain submission blocks the next submission to that provider;
- a refusal when the exposure would exceed the allowance;
- resolution updates committed spend;
- the "does not guarantee" text is present.

### 5.6 Protecting the existing backend

- Phase 3 job types, lanes, routes and schemas stay unchanged. The only shared-code changes are:
  - the lane table and claiming (§4.3), test-first, keeping today's query when no new types are registered;
  - the users-database columns (§4.6);
  - (revision 4) `procs`: an optional per-job nested Job Object, used only by generation workers. Phase 3 children keep today's path unchanged;
  - (revision 4) `recover_after_restart`: a call to the generation start-up sweep, which touches only generation job types and runs before the worker threads start.
- The core `requirements.txt` gains nothing for local generation.
- Every new route joins `tests/test_security_sweep.py` and `docs/SECURITY.md`.
- The full Phase 3 regression is a gate for every stage.
- **Capability id compatibility (P4-Q6):**
  - the 7 existing ids stay in the report, with the same ids and the same `phase=4` field, until a later approved change removes them, because tests and pages read them;
  - a new provider-level id (`openai_images`) is added, and `dalle3` becomes a compatibility entry that reports the same status with the detail "provided by openai_images";
  - `test_scope_labels.py` (K1, K6), `test_v2_api.py`, `GeneratorPage.tsx`, `HomePage.tsx` and `scopeLabels.test.ts` are updated only in the stage that changes the report, and each changed assertion is flagged for review.

### 5.7 Content policy and labels (P4-Q7, P4-Q11)

- **Standard content filtering**, written down as `docs/PHASE4_CONTENT_POLICY.md` in G1, for review:
  - the categories refused, such as sexual content involving minors, sexual content involving real people, and other categories that the review sets;
  - a prompt check before any job;
  - an output check on local results with a safety classifier (its licence goes through §3.3);
  - cloud providers' own refusals passed through unchanged;
  - not switchable by standard or trusted users.
  - Tests: a fixed prompt set that must be refused, one that must be allowed, and classifier checks on fixture images.
- **Labels:**
  - every output gets metadata (a PNG text chunk, or an MP4 tag) and a UI badge for its label: `AI-generated` (F1, F2, F3c, F4, F5b), `AI-restored` (F3b), `AI-enhanced` (F3d, with the disclosure that detail may have been added), `Enhanced` (F3a, traditional processing only) or `Motion effect` (F5a, no AI label);
  - the label is also stored in `generations.label`; the badge, the metadata and the stored label must always agree (a test checks all three for every feature);
  - no AI-model output is ever labelled `Enhanced` or `Motion effect`;
  - C2PA is evaluated separately.

## 6. Risks (unresolved) and assumptions

| # | Risk | Status after revision 3 |
|---|---|---|
| X1 | PyTorch on Blackwell (sm_120) under Windows | Open: G0 |
| X2 | Video models may be too slow or too large for 16 GB | Open: G0, P4-Q10 |
| X3 | Licence misreading | Reduced by §3.3; open until G0 records exist |
| X4 | Provider model churn | Reduced: model ids in the registry; open |
| X5 | Double charges after a crash | Reduced by the journal (§4.5) and the six-point G0 verification; **residual**: providers that are not fully verified leave uncertain submissions the owner must check by hand, and those block further spending (§5.5) |
| X6 | Key leakage | Reduced: redaction and the planted-key test; **residual**: any process running as the owner's Windows account can read the key (§5.1) |
| X7 | Strangers using GPU or cloud over the public link | Reduced: roles (§5.3), standard users have no access |
| X8 | Disk exhaustion by bundles or outputs | Reduced: §5.4 safeguards |
| X9 | torch stack advisories | Open: separate lock, 14-day rule, audits |
| X10 | Harmful content | Reduced: §5.7 policy; open until the policy is reviewed |
| X11 | Phase 3 regressions from the lane change | Reduced: §4.3 design and tests |
| X12 | Provider idempotency or lookup support differs from what is reported | Open: G0; treated as "neither" until confirmed |
| X13 | A safety classifier adds a model and false refusals | Open: G0 |
| X14 | Owner-only cloud may feel limiting if the app is shared | Accepted for now (P4-Q3) |
| X15 | Provider charges exceed the local cap (uncertain submissions, price changes, use of the key outside AI Kinz) | **Residual, by nature**: the cap only stops new requests (§5.5); the owner is told to set a limit in the provider account too |
| X16 | Estimated maximum exposure cannot be computed for some providers, so one uncertain submission blocks that provider until resolved | Accepted: safer than guessing; open until G0 shows each provider's pricing |
| X17 | Owner lockout (lost password and no recovery), or a mistaken transfer | Reduced: forgot-password flow, the offline recovery mode, the `role_changes` audit (§5.3); residual: needs the operator at the computer |
| X18 | Worker output escapes or a disguised file type | Reduced: parent-side containment, link, type and size checks with hostile-worker tests (§4.4 item 3) |
| X19 | Mislabelling AI upscaling as plain enhancement | Reduced: F3d is a separate feature labelled AI-enhanced (§2.2, §5.7); Phase 3 operations unchanged |
| X20 | Permission check-then-act race across two databases | Reduced (revision 4): the permission gate, server-stopped tool writes and the start-up sweep (§5.3). Residual: preprocessing and GPU work that started before a revocation run until the kill lands, a few seconds; nothing from them is committed |
| X21 | Output swapped for a link between check and copy | Reduced (revision 4): the per-job Job Object is terminated first; handle-based no-follow opening with write and delete sharing denied; copy-then-validate; `CREATE_NEW` and no-replace moves (§4.4). Open: G1 must verify nested Job Objects on the owner's Windows build |
| X22 | Rate limits bypassed by requests that never produce a `generations` row, or by concurrent requests | Reduced (revision 4): the durable `generation_admissions` table and atomic admission (§5.4) |
| X23 | The estimated maximum exposure is read as a guarantee, or a charge is counted twice | Reduced (revision 4): wording, one counted amount per submission (§5.5); residual by nature: see X15 |
| X24 | The gate serialises role changes against generation admissions and commits, which could add latency | Accepted: it is held only for small transactions and a rename, never for copies or network calls; measured in G1 |

**Assumptions:**
- **A1.** The Studio stays a local Flask server with a browser UI during Phase 4.
- **A2.** The RTX 5070 Ti is the reference machine for local gates.
- **A3.** Cloud video APIs are asynchronous (submit, poll, fetch).
- **A4.** Public registration (Option B) stays on, so the role model is needed.
- **A5.** The server runs under the owner's own Windows account. A service account would change §5.1.
- **A6.** The only Phase 3 shared-code changes are those in §5.6.
- **A7.** At `1b09627` there is no account deletion or deactivation feature. §5.3 covers how one must behave if it is ever added.
- **A8.** The owner is also the operator of the computer, so offline owner recovery (§5.3) is in the right hands.
- **A9.** Provider documentation can answer the six idempotency questions, or the provider will answer them in writing. Where neither happens, the provider is "neither" (§4.5).
- **A10.** The Studio server stays a single process, enforced by its instance lock, and the job workers are threads inside it. The permission gate (§5.3) relies on this. A multi-process server would need a cross-process lock instead, which would be a design change.
- **A11.** The Windows APIs named in §4.4 (nested Job Objects, `FILE_FLAG_OPEN_REPARSE_POINT`, `GetFileInformationByHandleEx`, `GetFinalPathNameByHandleW`, `MoveFileExW`) are reachable through `ctypes` with no new package. G1 verifies this.

## 7. Testing strategy and release gates

- **No paid calls and no model downloads in default runs:**
  - cloud adapters are tested against a local fake provider that replays recorded responses: accepted, running, succeeded, failed, refused, rate-limited, timeout, oversized result, redirect to a foreign host, duplicate idempotency key;
  - local generation is tested with a deterministic fake worker;
  - real-provider and real-model tests are opt-in (`AIKINZ_TEST_GEN_<PROVIDER>`, `AIKINZ_TEST_GEN_MODEL`), run by the owner, and counted apart.
- **Lanes:** the eight tests of §4.3.
- **Journal:** a crash injected at each journal transition:
  - before send: the row is `prepared` and nothing was sent;
  - during send, for each provider kind: idempotent replay, lookup, or `uncertain`;
  - after `submitted`: polling resumes;
  - proof that no code path re-sends without the same idempotency key;
  - the uncertain UI and the manual "generate again" confirmation.
- **Keys:** owner-only routes; the planted-key search; *Test* never calls a generation endpoint without confirmation; the Credential Manager round trip (Windows-only test).
- **Idempotency (revision 3):** the fake provider simulates each of the six §4.5 behaviours, both the good answer and the bad one: an expired key, a key seen from another account, concurrent duplicates, a replay with a changed body, a replay while the task is still processing, and a replay that returns a new task id. An adapter marked "neither" never replays.
- **Permissions:** every cell of the §5.3 table, for every route; self-promotion refused; the role is read fresh for every request; the three check points and the revocation cases of §5.3; the exactly-one-owner tests of §5.3; a standard user can still start a Phase 3 model download (P4-Q13).
- **Permission races (revision 4):** the eight pause-point concurrency tests of §5.3.
- **Worker contract:** the §4.4 items, including original-media integrity (hash, size and modified time before and after, the forced-failure case, and an output path that points at an original), the hostile-worker output tests of §4.4 item 3, and the swap-during-copy tests of revision 4.
- **Limits:** queue, rate (each §5.4 default, sliding windows, surviving a restart, the admission policy, and 20 concurrent submissions against a limit of 4), quota and disk-reserve refusals.
- **Costs:** the §5.5 tests: four separate figures; uncertain submissions at their estimated maximum exposure; one counted amount per submission (no double counting); unbounded exposure blocks; the allowance refusal, including two concurrent submissions; resolution; the "does not guarantee" wording.
- **Labels and policy:** metadata present per label; motion effects never AI-labelled; prompt and output policy fixtures.
- **Browser suites (new ports):** each feature component with the fake provider; into the Image Studio and the timeline; owner settings; keyboard and axe.
- **Release gate for every stage:**
  - full pytest, Vitest, tsc/oxlint/build and every browser suite, Phase 3 included;
  - audits clean or exceptions accepted;
  - report and evidence committed;
  - independent review and formal acceptance before the next stage.

## 8. Roadmap (nothing here is authorised)

| Stage | Content | Depends on | Acceptance (summary) |
|---|---|---|---|
| **G0** Evaluation | Outside the repo, in a throwaway environment: official licence records (§3.3), prices, idempotency and lookup support, free validation calls, one pinned torch+CUDA build proven on the RTX 5070 Ti, measurements of the §3.2 candidates, the ONNX alternative, the safety classifier, a fixed prompt set for owner review | **M8 formally accepted, plus separate owner approval for installs and downloads** (P4-Q1) | G0 report; this plan updated |
| **G1** Foundation | Lane table and claiming (test-first); registry and validation; journal and generations tables; users-database roles and the role tool; permissions; F5a motion effects in its own panel; capability ids per §5.6; content policy document; security sweep rows | G0, authorisation | §4.3 tests; Phase 3 regression green; F5a end to end; roles enforced |
| **G2** Owner cloud keys and cloud adapters | Credential Manager keys (owner only); Test key; OpenAI image adapter; Kling adapter; journal recovery; cost estimates versus actuals; caps | G1 | Fake-provider suite; journal crash tests; planted-key test; opt-in real calls under a cap |
| **G3** Local images | Generation runtime and lock; owner-only bundles; worker contract; F1, F2; content filter; labels | G0, G1 | G0 speed and VRAM gates; worker-contract tests; originals intact |
| **G4** Enhancement, restoration, generative editing | F3a in the existing tools; F3d AI upscaling; F3b restoration; F3c removal and fill as Image Studio versions | G3 | Labels correct per kind; versions and undo |
| **G5** Video | F4 and F5b local (if practical) and Kling | G3, P4-Q10 | Gates met, or honestly labelled unavailable |
| **G6** Workflows | Variations, regenerate, history, background, AI Assistant hooks | G2–G5 | Browser suites |
| **G7** Closeout | Checklist proven row by row, audits, full regression | All | Independent review and acceptance |

## 9. Decision record

| # | Decision | Status after review of a8c2641 |
|---|---|---|
| D1 | New module `studio_api/generation/`; `generator.py` reference only | **Approved** |
| D2 | Free local generation first; cloud only through the owner's own key at first. AI Kinz funds no generation; owner keys incur direct provider charges (§0, §5.5) | **Approved conditionally** (unchanged) |
| D3 | Registry holds capabilities, availability, model choice and parameter validation; feature-specific UI components | **Approved** (provider/UI separation accepted, §4.2) |
| D4 | Lane table with explicit per-lane claiming; GPU exactly 1; remote configurable 1–8; Phase 3 behaviour preserved; isolation tests | **Approved** (lane-specific claiming accepted, §4.3) |
| D5 | Isolated, hash-locked local runtime; the core never imports torch | **Approved** |
| D6 | Owner-only cloud keys in Credential Manager via ctypes; Windows-account boundary documented; DPAPI evaluated | **Approved** (owner-only credentials accepted, §5.1); ctypes still subject to G1 security verification (P4-Q5) |

Approval of a design decision does not authorise implementation or G0 (§0).

## 10. Questions: responses and status

| # | Question | Review response | Where it is reflected |
|---|---|---|---|
| P4-Q1 | When may G0 run? | Only after M8 acceptance, with separate approval for installs and downloads | §0, §8 |
| P4-Q2 | Owner-paid generation? | No owner-paid generation or payment infrastructure | §0, §2.3 |
| P4-Q3 | Who may use cloud and local generation? | Owner-only cloud keys at first; trusted users may get explicitly authorised local generation | §5.1, §5.3 |
| P4-Q4 | Roles in the users database? | Approved, with proper roles and enforcement | §4.6, §5.3 |
| P4-Q5 | Credential Manager via ctypes or keyring? | ctypes, owner-only, subject to security verification | §5.1 (verification in G1) |
| P4-Q6 | Rename `dalle3`? | Approved, with compatibility for existing ids | §5.6 |
| P4-Q7 | Content filter strictness? | Standard, with a documented and tested policy | §5.7 |
| P4-Q8 | Largest bundle? | 40 GB provisional evaluation ceiling, subject to owner approval and disk safeguards | §4.4, §5.2, §5.4 |
| P4-Q9 | Default local image model | After G0 | §3.2 |
| P4-Q10 | Local video wanted? | Investigate, subject to practical performance | §2.2, §8 G5 |
| P4-Q11 | AI metadata and badges; C2PA? | Approved; C2PA separately | §5.7 |
| P4-Q12 | Implementation branch | `phase4/impl` from the formally accepted M8 implementation head | §0 |
| P4-Q13 | Should the **existing** model downloads (YuNet, Silero, Whisper) also become owner-only? | **No (final).** Existing Phase 3 permissions are preserved. Only new Phase 4 generation model installations are owner-only. Accepted Phase 3 behaviour is not changed | §5.3, §7 |
| P4-Q14 | Starting limits | **Approved provisionally (final):** GPU one global running worker, per user at most 1 running and 5 waiting; remote concurrency 2, configurable 1–8; owner at most 2 running and 10 waiting remote jobs. Starting defaults, not permanent limits. Explicit configurable rate-limit defaults are to be defined before implementation: proposed in §5.4 for review | §4.3, §5.4 |

All fourteen questions now have a review response. The rate-limit defaults proposed in §5.4 still need review.

## 11. Confirmation

Revision 4 changes only this document on `phase4/plan`. No application code was changed. No package was installed, no model was downloaded and no G0 experiment was run. No Phase 3 or M8 branch was modified, merged or rebased. Neither implementation nor G0 is authorised.

## 12. Review item → section map

| Review item | Section |
|---|---|
| 1A lanes | §1.2, §4.3, D4 |
| 1B cloud recovery | §4.5, §4.6 |
| 1C API-key security | §5.1, D6, A5 |
| 1D registry and UI | §4.2, D3 |
| 2.1 F3 split | §2.2 |
| 2.2 roles | §5.3 |
| 2.3 owner-only installs | §4.4, §5.3, P4-Q13 |
| 2.4 limits and storage | §5.4 |
| 2.5 estimated versus actual | §5.5 |
| 2.6 licence verification | §3.3 |
| 2.7 originals never overwritten | §4.4 item 2, §7 |
| 2.8 worker validation and termination | §4.4 |
| 2.9 FFmpeg effects versus AI video | §2.2 (F5a/F5b), §5.7 |
| 2.10 Test key not assumed free | §5.1 |
| **Review of a8c2641** | |
| 1 Cloud idempotency guarantees | §4.5 (G0 verification), §7, X5, A9 |
| 2 Cost accounting and spending protection | §0, §5.5, §4.6, X15, X16 |
| 3 Permission revocation | §5.3 (three check points, revocation), §7 |
| 4 Worker output security | §4.4 item 3, §7, X18 |
| 5 Exactly one owner | §4.6, §5.3, §7, X17, A7, A8 |
| 6 F3a classification | §2.2 (F3a, F3d, classification table), §5.7, X19 |
| 7 P4-Q13, P4-Q14 | §10, §5.3, §5.4 |
| **Review of 41fe03b** | |
| 1 Permission check-then-act race | §5.3 "Serialising permission changes" (gate, server-stopped tool, start-up sweep, 8 concurrency tests), §4.6 `perm_version`, §7, X20, X24, A10 |
| 2 Worker output TOCTOU race | §4.4 item 3 "Collecting outputs without a race" (per-job Job Object, handle-based no-follow, copy-then-validate, restrictive ACL, swap tests), §7, X21, A11 |
| 3 Rate limits count accepted requests | §5.4 "What is counted" and "Atomic check and admit", §4.6 `generation_admissions`, §7, X22 |
| 4 Exposure wording and double counting | §5.5 (estimated maximum exposure; one counted amount per submission), §4.6 `exposure_max_estimate`, `counted_cost`, §4.5, §7, X23 |
