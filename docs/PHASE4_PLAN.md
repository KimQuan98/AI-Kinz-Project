# Phase 4: AI Generator, preparation plan

Revision 2, 2026-12-16. Branch `phase4/plan`. Revision 1 is `282ede6`, created from `m8/impl` `1b09627`. This is a planning document only.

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
  - There is no owner-paid generation and no payment infrastructure (P4-Q2).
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
| F3a | **Basic enhancement** | Not generative: deterministic processing, or upscaling that adds no new content. Output is labelled "enhanced", not "AI-generated" | Real-ESRGAN ×4 (exists as `upscale`); existing Image Studio operations | — |
| F3b | **Restoration** | Model-based reconstruction of damaged detail (old photos, faces). Labelled "AI-restored", because a model invents plausible detail | One face or photo restoration model with commercial-use rights (G0; CodeFormer is reported non-commercial and is excluded) | — |
| F3c | **Generative editing** | New content inside a picture: remove an object or text, generative fill, extend the canvas. Labelled "AI-generated"; the content policy applies | LaMa for removal; the local image model's inpainting for fill | OpenAI edit, Stability inpaint/outpaint |
| F4 | Text to video | Generative | Wan 2.2 TI2V-5B, if G0 shows it is practical on 16 GB (P4-Q10) | Kling, Google Veo, Runway (G0 picks) |
| F5a | **Motion effects** (Ken Burns, slideshow) | **Not AI.** FFmpeg pans, zooms and transitions over the user's own pictures. Never called "AI video" and never labelled AI-generated | FFmpeg (exists; CPU) | — |
| F5b | **AI image to video** | Generative: a model invents motion and new frames | Wan 2.2 TI2V-5B image mode; CogVideoX only if Wan fails G0 | Kling |
| F6 | Workflows and integration | Open in Image Studio, add to timeline, use as background, variations, regenerate, history | — | — |
| F7 | Extensibility | A new provider is one adapter plus one registry entry, plus a feature component if it adds a new kind of control | — | — |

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
3. **Outputs, validated by the parent:**
   - the worker may write only into its tmp folder, and only the files named in its result message are read;
   - each output is checked with Pillow or FFmpeg (the existing `is_valid_output`), and must match the requested kind, dimensions (allowing the model's documented rounding), frame count and duration;
   - each output is under a size cap;
   - anything else in the folder is discarded.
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
   - **Neither, or the provider gives no definite answer:** the row moves to **`uncertain`**. The job becomes `interrupted`, using the existing status (no change to the `jobs` CHECK), with the reason "The request may have reached <provider> and may have been charged. AI Kinz did not resend it." The UI shows an **Uncertain submissions** notice with the time, provider, prompt and estimated cost, and offers *Check your provider account* and *Generate again* (a new request with a new key, after a confirmation that names the possible double charge). **Nothing is ever resubmitted automatically.**
5. **Recovery for `submitted` rows:** polling and fetching resume using the stored remote id. Nothing is re-sent.
6. Cloud job types are `retry_safe=False`. A manual retry is a new journal row with a new key, after the same confirmation.

Which providers support idempotency keys or lookup by client id is a G0 item, checked in the official API documentation. Kling is reported to accept a client-supplied task id, and the OpenAI image API is synchronous. Until a provider's support is confirmed, its adapter is treated as supporting **neither**.

### 4.6 Data model (migration 0009 and a users-database change; at implementation only, each needs approval then)

- **`generations`:**
  - `id`, `owner_user_id`, `project_id`, `job_id`, `output_media_id`;
  - `feature` (F1 … F5b), `provider_id`, `model_id`, `model_revision`;
  - `prompt`, `negative_prompt`, `params_json`, `seed`;
  - `label` (`ai_generated` | `ai_restored` | `enhanced` | `motion_effect`);
  - `created_at`.
- **`generation_submissions`** (the journal):
  - `id`, `owner_user_id`, `job_id`, `provider_id`;
  - `idem_key`, `fingerprint`;
  - `state` (`prepared` | `sending` | `submitted` | `uncertain` | `completed` | `failed` | `cancelled`);
  - `remote_id`;
  - `estimated_cost`, `estimated_currency`, `actual_cost`, `actual_currency`, `actual_source` (`provider_response` | `none`);
  - `created_at`, `updated_at`.
- Both use per-owner composite keys like every table.
- **Users database** (`aikinz_users.db`, P4-Q4):
  - a `role` column (`owner` | `trusted` | `standard`, default `standard`);
  - a `local_generation` flag (default 0);
  - both added with `ALTER TABLE … ADD COLUMN`, without a table rebuild.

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
- **Cleanup** (F3a/F3b/F3c) lives inside the Image Studio as versions, with its own tool panel: a brush for removal and fill.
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
- `AIKINZ_REMOTE_MAX_RUNTIME_S`.

Keys are never read from environment variables (one storage path only).

### 5.3 Roles and permissions (P4-Q4)

**Roles** live in `aikinz_users.db`:
- **owner**: exactly one account;
- **trusted**: set by the owner;
- **standard**: the default for every account, including every self-registered account.

The first owner is set **outside the web app**, with a command-line tool run by the operator (`tools/set_role.py`). No web route can make anyone owner. Only the owner can change trusted and standard roles. A user can never change their own role.

| Action | Owner | Trusted | Standard |
|---|---|---|---|
| Use Phase 1–3 features (unchanged) | ✔ | ✔ | ✔ |
| F5a motion effects (FFmpeg, CPU) | ✔ | ✔ | ✔ (normal job limits) |
| F3a basic enhancement (existing Image Studio) | ✔ | ✔ | ✔ (unchanged) |
| Local generation F1, F2, F3b, F3c, F4, F5b (GPU) | ✔ | only with `local_generation=1`, set by the owner | ✘ |
| Cloud generation | ✔ | ✘ | ✘ |
| Save, test or remove API keys; set spending caps | ✔ | ✘ | ✘ |
| Install or remove **generation** models | ✔ | ✘ | ✘ |
| Change roles and permissions | ✔ | ✘ | ✘ |

**Enforcement:**
- on the server, in one `permissions.require(action)` check on every generation route and job creation, using the role read from the database for each request (never cached in the session);
- the browser only hides controls;
- tests cover every cell of the table, for every route, plus attempts to change one's own role.

**Existing model downloads.** Today any signed-in user can download the existing small models (YuNet, Silero, Whisper). Making *those* owner-only would change accepted Phase 3 behaviour, so it is asked separately (P4-Q13). Generation bundles are owner-only from the start.

### 5.4 Generation-specific limits and storage protection

- **Queue limits** (separate from, and inside, the existing 50 per owner):
  - per user: 1 running and 5 waiting GPU jobs;
  - owner only: 2 running and 10 waiting remote jobs;
  - the GPU lane takes jobs fairly between users, as `claim_next` already does.
- **Rate limits:**
  - per user: a maximum number of generation requests per minute and per day, set by role and configurable;
  - refused with 429 and a plain message.
- **Storage protection:**
  - before every job, and again before the output is moved, free space must be at least the expected output size plus `AIKINZ_GEN_DISK_RESERVE_GB`;
  - a per-user quota for generated media (configurable, owner unlimited by default);
  - output size caps per feature;
  - a model download needs the bundle size × 1.10 plus the reserve;
  - the Model Center shows disk use per bundle and offers Remove.
- **Abuse:** standard users have no GPU or cloud access at all (§5.3). Trusted users' GPU use is bounded by the limits above.

### 5.5 Estimated cost versus actual provider charges

- **Estimated cost:** from the registry's cost function, using the official price list recorded in G0 with its date.
  - It is always labelled **"estimated"** and stored as `estimated_cost`.
  - It is shown before submit and is used for the confirmation threshold and for checking spending caps *before* a request.
- **Actual charge:** recorded only when the provider's own response reports it (for example token usage that maps to a published price, or units deducted).
  - It is stored as `actual_cost` with `actual_source='provider_response'`.
  - When a provider reports nothing, `actual_cost` stays empty, and the UI says "actual charge: see your provider account". It never presents an estimate as a charge.
- **Spending caps** (owner, per provider and per month) count the actual charge where known and the estimate otherwise, and say which. An **uncertain submission** (§4.5) counts at its estimate until it is resolved.
- The provider's bill is always the real figure. The Settings page says so.

### 5.6 Protecting the existing backend

- Phase 3 job types, lanes, routes and schemas stay unchanged. The only shared-code changes are:
  - the lane table and claiming (§4.3), test-first, keeping today's query when no new types are registered;
  - the users-database columns (§4.6).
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
  - every output gets metadata (a PNG text chunk, or an MP4 tag) and a UI badge for its label: `AI-generated` (F1, F2, F3c, F4, F5b), `AI-restored` (F3b), `Enhanced` (F3a) or `Motion effect` (F5a, no AI label);
  - the label is also stored in `generations.label`;
  - C2PA is evaluated separately.

## 6. Risks (unresolved) and assumptions

| # | Risk | Status after revision 2 |
|---|---|---|
| X1 | PyTorch on Blackwell (sm_120) under Windows | Open: G0 |
| X2 | Video models may be too slow or too large for 16 GB | Open: G0, P4-Q10 |
| X3 | Licence misreading | Reduced by §3.3; open until G0 records exist |
| X4 | Provider model churn | Reduced: model ids in the registry; open |
| X5 | Double charges after a crash | Reduced by the journal (§4.5); **residual**: providers with neither idempotency nor lookup leave uncertain submissions the owner must check by hand |
| X6 | Key leakage | Reduced: redaction and the planted-key test; **residual**: any process running as the owner's Windows account can read the key (§5.1) |
| X7 | Strangers using GPU or cloud over the public link | Reduced: roles (§5.3), standard users have no access |
| X8 | Disk exhaustion by bundles or outputs | Reduced: §5.4 safeguards |
| X9 | torch stack advisories | Open: separate lock, 14-day rule, audits |
| X10 | Harmful content | Reduced: §5.7 policy; open until the policy is reviewed |
| X11 | Phase 3 regressions from the lane change | Reduced: §4.3 design and tests |
| X12 | Provider idempotency or lookup support differs from what is reported | Open: G0; treated as "neither" until confirmed |
| X13 | A safety classifier adds a model and false refusals | Open: G0 |
| X14 | Owner-only cloud may feel limiting if the app is shared | Accepted for now (P4-Q3) |

**Assumptions:**
- **A1.** The Studio stays a local Flask server with a browser UI during Phase 4.
- **A2.** The RTX 5070 Ti is the reference machine for local gates.
- **A3.** Cloud video APIs are asynchronous (submit, poll, fetch).
- **A4.** Public registration (Option B) stays on, so the role model is needed.
- **A5.** The server runs under the owner's own Windows account. A service account would change §5.1.
- **A6.** The only Phase 3 shared-code changes are those in §5.6.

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
- **Permissions:** every cell of the §5.3 table, for every route; self-promotion refused; the role is read fresh for every request.
- **Worker contract:** the §4.4 items, including original-media integrity (hash, size and modified time before and after, the forced-failure case, and an output path that points at an original).
- **Limits:** queue, rate, quota and disk-reserve refusals.
- **Costs:** estimate versus actual recording; caps using actual-else-estimate; uncertain submissions counted.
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
| **G4** Enhancement, restoration, generative editing | F3a in the existing tools; F3b restoration; F3c removal and fill as Image Studio versions | G3 | Labels correct per kind; versions and undo |
| **G5** Video | F4 and F5b local (if practical) and Kling | G3, P4-Q10 | Gates met, or honestly labelled unavailable |
| **G6** Workflows | Variations, regenerate, history, background, AI Assistant hooks | G2–G5 | Browser suites |
| **G7** Closeout | Checklist proven row by row, audits, full regression | All | Independent review and acceptance |

## 9. Decision record

| # | Decision | Status after review of 282ede6 |
|---|---|---|
| D1 | New module `studio_api/generation/`; `generator.py` reference only | **Approved** |
| D2 | Free local generation first; cloud only through the owner's own key at first | **Approved conditionally** (free local first; cloud via users' own keys, owner-only initially per P4-Q3) |
| D3 | Registry holds capabilities, availability, model choice and parameter validation; feature-specific UI components | **Approved with UI separation**; revised in §4.2 |
| D4 | Lane table with explicit per-lane claiming; GPU exactly 1; remote configurable; Phase 3 behaviour preserved; isolation tests | **Revision required → revised in §4.3**, awaiting review |
| D5 | Isolated, hash-locked local runtime; the core never imports torch | **Approved** |
| D6 | Owner-only cloud keys in Credential Manager via ctypes; Windows-account boundary documented; DPAPI evaluated | **Revision required → revised in §5.1**, awaiting review |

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
| **P4-Q13** (new) | Should the **existing** model downloads (YuNet, Silero, Whisper) also become owner-only? That changes accepted Phase 3 behaviour | Open; proposal: yes, as its own small approved change in G1 | §5.3 |
| **P4-Q14** (new) | Default remote concurrency (2) and per-user generation limits (§5.4): acceptable starting values? | Open | §4.3, §5.4 |

## 11. Confirmation

Revision 2 changes only this document on `phase4/plan`. No application code was changed. No package was installed, no model was downloaded and no G0 experiment was run. No Phase 3 or M8 branch was modified, merged or rebased.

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
