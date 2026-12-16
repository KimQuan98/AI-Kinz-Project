# Phase 4: AI Generator, preparation plan

Revision 1, 2026-12-16. Branch `phase4/plan`, created from `m8/impl` at `1b09627`. This is a planning document only.

## 0. Status and boundaries

- **What the owner authorised (2026-12-16):** preparing the Phase 4 plan while Phase 3 M8 is paused. **Implementation is not authorised.** Phase 4 implementation is authorised only after M8 is formally accepted, and then only stage by stage.
- **What this document changes:** nothing in the application. It adds this file, on its own branch. No code, test, dependency, model or configuration changed. Nothing was installed or downloaded.
- **Branches left as they are:** `m8/impl` `1b09627`, `m8/plan` `d785352`, `phase3/video-studio` `96352a0`. `phase4/plan` is never merged into them. Whether and how it joins the main line is decided at the start of implementation (§9, P4-Q12).
- **Phase 3 M8 stays the priority.** Its remaining work (the filelock re-lock, the judged audits and the final §13.2 regression on or after 2026-12-25, then the closeout) is not affected by this plan.
- **Owner's cost rule (2026-12-16):** the project avoids spending money. Every Phase 4 default is free for the owner: open models that run on the user's own computer, the free FFmpeg engine, and cloud providers **only with the user's own API key**. The owner pays for no provider account in Phase 4, and nothing in this plan needs paid hosting or paid tools. Paying for a provider from the owner's account (credits or a subscription) is **out of scope** (§2.3).
- **Facts versus assumptions.** Facts about this repository were read from the code at `1b09627` (§1). Provider prices, model licences and model sizes come from a web search on 2026-12-16. Many of those sources are third-party summaries that disagree with each other, so every such figure is marked *to verify*. Stage G0 (§8) confirms each one from the official source before it is used. No figure here is a measurement on this computer.

## 1. What exists today (facts at 1b09627)

### 1.1 The Studio surfaces

- **Generator page** (`frontend/src/pages/Generator/GeneratorPage.tsx`):
  - four modes: Text to Image, Image to Image, Text to Video, Image to Video;
  - a disabled prompt box and a disabled "Generate · Phase 4" button;
  - a provider list per mode, read from the capability report.
  - Its notice reads "Generating inside the Studio arrives in Phase 4". The page itself generates nothing.
- **Settings page:** an "API key storage arrives in Phase 4" notice. No key can be entered.
- **Model Center:** lists capabilities and the allow-listed models. A signed-in user can start a model download: `POST /api/v2/models/<name>/download` in `studio_api/image_api.py`.
- **Capability report** (`studio_api/capabilities.py`): these 7 ids carry `phase=4`:
  - `sd`, `cogvideox`, `ken_burns`, `dalle3`, `kling`, `text_to_video`, `image_to_image`;
  - M8 rows K1 and K6 test this.
  - These Image Studio ids are `not_implemented` and are related to Phase 4: `object_removal`, `generative_fill`, `bg_generation`, `text_removal`.

### 1.2 The engine pieces Phase 4 can reuse

- **Job engine** (`studio_api/jobs/runner.py`):
  - one worker per process, with two lanes (heavy and light), each with a CPU-thread budget and a maximum run time;
  - a watchdog; cancellation;
  - output validated with Pillow or FFmpeg, then an atomic move into the project folder; the media row and job completion are written in one transaction;
  - `on_commit` hooks; restart recovery; retry in place;
  - child processes tied to the job by a Windows Job Object (`KILL_ON_JOB_CLOSE`, M8 S8).
  - New job types register with `register_job_type`.
- **Child-process model worker pattern:** `studio_api/video/asr_worker.py` runs faster-whisper in its own process with `-I` and reports progress. A local generator would follow the same pattern.
- **Model manager** (`studio_api/models.py`):
  - an allow-list of single files and multi-file bundles;
  - Hugging Face downloads pinned to a 40-character revision, with SHA-256 per file;
  - HTTPS from listed hosts only, with redirects re-checked;
  - size cap `BUNDLE_MAX_BYTES` = 2 GiB; a free-space check;
  - staging, then one move into place; a lock file; superseded-version cleanup.
  - The browser sends a model name, never a URL.
- **Schema** (migration 0001):
  - `projects.kind` already allows `'generation'`;
  - `media_assets.role` already allows `'generated'`;
  - `jobs.config_json` stores parameters; `job_inputs` lists the input media; `versions` links outputs.
- **Security baseline** (`docs/SECURITY.md`, M8 S1):
  - sign-in for every `/api/*` route; CSRF on every write; the Host allow-list; the Origin check (`Origin: null` refused);
  - per-user ownership of every row;
  - the route classification table in `tests/test_security_sweep.py`, which every new route must join.
- **Dependency policy:**
  - core packages are pinned in `requirements.txt`;
  - the ASR stack is hash-locked (`requirements-asr.lock.txt`) under the 14-day rule (`tools/lock_asr.py`);
  - `tools/run_audits.py` checks for advisories.

### 1.3 Old code that Phase 4 must not reuse as it is

`generator.py` (975 lines, from the removed v1 app) still holds `generate_dalle3`, `generate_stable_diffusion`, `generate_cogvideox`, `generate_kling`, `ken_burns`, `create_slideshow` and `search_deezer_music`. Only `check_stable_diffusion` is still called, by the capability report. Problems found on reading it:

| # | Problem in `generator.py` | Consequence for Phase 4 |
|---|---|---|
| L1 | The Stable Diffusion loader sets `pipe.safety_checker = None` | There is no content filter. Phase 4 needs its own policy (§5.6). |
| L2 | It downloads results with `urllib.request.urlretrieve(url)` from any URL the provider returns: no host check, no size cap, no validation | Phase 4 downloads only from each provider's allow-listed hosts, with a size cap and output validation. |
| L3 | Models are fetched by `from_pretrained(model_id)` with no revision pin and no hash | Phase 4 uses the model manager's pinned, hashed bundles. |
| L4 | The Kling token refresh (`attempt % 750 == 749`) never runs inside its own 180-attempt loop | The bug does no harm there, but it shows the code was never tested. |
| L5 | `kling-v1` and `dall-e-3` are hard-coded | Provider models change often, so model ids come from the provider registry instead (§4.2). |
| L6 | No tests | — |

**Decision proposed (D1):** Phase 4 writes new modules under `studio_api/generation/`. `generator.py` stays untouched until a later clean-up removes it, and its functions are reference reading only. The FFmpeg Ken Burns and slideshow logic may be ported, with tests.

### 1.4 The owner's computer (read 2026-12-16, not a benchmark)

- AMD Ryzen 7 7800X3D (8 cores);
- 31.1 GB RAM;
- **NVIDIA GeForce RTX 5070 Ti, 16,303 MiB VRAM, compute capability 12.0 (Blackwell), driver 610.88**;
- 704 GB free on C:.
- PyTorch, diffusers and keyring are **not installed**. ONNX Runtime 1.32 is installed with the CPU (and Azure) providers only.
- Earlier notes said "CPU only". That describes the installed software, not the hardware.
- A Blackwell card needs a PyTorch build made for CUDA 12.8 or later. This is a G0 check.

## 2. Requirements and feature scope

### 2.1 Product principles (owner's standing rules)

1. **One click where possible.** Defaults that work, a short prompt box, and an "Advanced" section that is closed by default.
2. **Never make the user split, trim or shrink their media** to fit a limit. If an input is larger than a model accepts, the app resizes its own copy, for that request only, and says so. The user's original stays as it is.
3. **Free first**, as in §0.
4. **Honest labels.** A provider is shown as available only after a real check, as in the existing capability report. Nothing pretends to generate.
5. **Generated media is ordinary project media.** It opens in the Image Studio, goes onto the Video Studio timeline and exports like anything else.

### 2.2 Features

Each feature lists its proposed engines: the free local engine first, then the cloud option (user's key). §3 gives the evaluation behind these choices.

| Id | Feature | What the user does | Local (free) | Cloud (user's own key) |
|---|---|---|---|---|
| F1 | Text to image | Types a prompt and picks a size; gets 1–4 images | FLUX.1 [schnell] or FLUX.2 [klein] 4B (Apache-2.0, *to verify*); SDXL as an alternative | OpenAI GPT Image, Stability AI, Google Imagen (G0 picks) |
| F2 | Image to image | Picks an image and a prompt, sets the "how much to change" strength | The same model family, image-to-image mode | OpenAI image edit, Stability |
| F3 | Enhancement, cleanup and restoration | Upscale; remove an object or text with a brush; restore an old photo or a face; fill or extend (generative fill) | Real-ESRGAN (exists, `upscale`); LaMa inpainting (Apache-2.0, ONNX, CPU-capable, *to verify*); face restoration model with a commercial-use licence (G0: candidates checked one by one, because some popular ones are non-commercial); generative fill with the local image model's inpainting | OpenAI edit, Stability inpaint/outpaint |
| F4 | Text to video | Types a prompt and picks a length and shape; gets a short clip | Wan 2.2 TI2V-5B (Apache-2.0, *to verify*; G0 decides whether it is usable on 16 GB) | Kling, Google Veo, Runway (G0 picks) |
| F5 | Image to video | Picks an image and a motion prompt | Ken Burns and slideshow with FFmpeg (free, CPU, already proven in v1); Wan 2.2 TI2V-5B image mode; CogVideoX-5B-I2V only if G0 shows Wan is unusable | Kling image-to-video |
| F6 | Workflows and editing integration | Generate, then "Open in Image Studio", "Add to timeline", "Use as background"; make variations; regenerate with the same settings; see the generation history | — | — |
| F7 | Providers and extensibility | The owner adds a provider by adding one adapter and one registry entry, without changing the UI | — | — |

Two things to know about the video features:
- Generated video is short: a few seconds per clip with today's models, local or cloud.
- The Video Studio is where clips are joined. That is assembly of generated clips by the editor, not asking the user to split anything (rule 2).

### 2.3 Out of scope for Phase 4

- Owner-paid generation: credits, subscriptions or a payment server. This is a separate decision with costs (P4-Q2).
- Training or fine-tuning models, including LoRA training.
- Voice cloning, text-to-speech and music generation. These are separate features; propose them later if wanted.
- Generating with real people's likenesses on purpose (face swap). This is refused by policy (§5.6).
- The Reels & Shorts editor (parked on `reels/plan`).
- Desktop packaging and distribution. They are not part of this plan. The design works whether the Studio is opened in a browser on this computer or packaged later.

## 3. Provider and model evaluation

### 3.1 Criteria

Every candidate is scored on these criteria, in G0, from official sources and measurements on the owner's computer:

1. **Licence:**
   - commercial use of the weights and of the outputs;
   - revenue thresholds;
   - territory exclusions;
   - attribution duties.
   A model that the owner cannot ship in a product is out, whatever its quality.
2. **Quality:** prompt adherence, artefacts, text in images, motion coherence for video. Judged on a fixed prompt set (G0 deliverable).
3. **Performance on the owner's card** (RTX 5070 Ti, 16 GB): time per image or per second of video, peak VRAM, peak RAM.
4. **Hardware floor:** the smallest card it runs on, and whether there is a usable CPU fallback (usually none for generation).
5. **Download size and disk use.**
6. **Runtime dependencies:** PyTorch with CUDA, diffusers, ONNX, and their supply-chain and advisory record.
7. **Cost per output for cloud:** the official price page, checked on the day of G0.
8. **API stability:** model deprecation dates and long-running task support.
9. **Data handling:** what the provider keeps and trains on, and which region it uses.

### 3.2 Candidates from the 2026-12-16 desk research (all *to verify* in G0)

**Local, images.**
- FLUX.1 [schnell]: reported Apache-2.0; fast, few steps.
- FLUX.2 [klein] 4B: reported Apache-2.0. The 9B variant and FLUX.1/FLUX.2 [dev] are reported **non-commercial**, so they are excluded unless the owner buys a licence.
- SDXL 1.0: CreativeML Open RAIL++-M; commercial use allowed, with use restrictions.
- Stable Diffusion 3.5: Stability AI Community License, reported free below US$1M annual revenue. It is excluded as a default because the threshold would bind the owner later.

**Local, video.**
- Wan 2.2 TI2V-5B: reported Apache-2.0; text and image to video. Reported VRAM needs vary from 8 GB (quantised, offloaded) to 24 GB, so G0 must measure it.
- LTX-Video / LTX-2: reported free below US$10M revenue, licence varies by version.
- HunyuanVideo 1.5: reported licence excludes the EU, the UK and South Korea, so it is **excluded**, because users anywhere can download the app.
- CogVideoX-5B: the v1 choice. Licence and VRAM to re-check.

**Local, cleanup.**
- LaMa: reported Apache-2.0, available as ONNX, runs on CPU.
- Face restoration: GFPGAN is reported Apache-2.0. CodeFormer is reported non-commercial (S-Lab licence), so it is excluded.

**Cloud, images.**
- OpenAI GPT Image: billed per token, so cost depends on size and quality. Summaries suggest about US$0.005–0.21 per 1024² image, depending on model and quality.
- OpenAI image models are being replaced quickly. The summaries name gpt-image-1, 1.5, 1-mini, 2 and 2.5 with conflicting retirement dates, and I found no current status for DALL·E 3. So the adapter never hard-codes a model (L5), and the capability id `dalle3` is renamed in G1 (P4-Q6).
- Stability AI API and Google Imagen: G0 checks prices.

**Cloud, video.**
- Kling: prepaid units billed per second of output. Summaries suggest about US$0.04–0.24 per second depending on model and resolution, and one says the API packs start at US$700. That entry cost would fall on any user who brings a Kling key, so the UI must say so plainly.
- Google Veo and Runway: G0 checks prices.

**Proposal (D2):**
- Local defaults: FLUX schnell or FLUX.2 klein 4B for F1/F2; LaMa plus Real-ESRGAN plus one commercial-use face model for F3; FFmpeg Ken Burns and slideshow plus Wan 2.2 TI2V-5B for F4/F5. All of them are subject to G0.
- Cloud adapters for G2: OpenAI images and Kling, because the owner named them. Others follow through the same adapter interface (F7).

### 3.3 Sources consulted (third-party unless noted; G0 replaces each with the official page)

- Image prices: pricepertoken.com/gpt-image-pricing, costgoat.com/pricing/openai-images, aitokenprice.com/image-generation-pricing, developersdigest.tech (image and video pricing, Oct 2026).
- Kling prices: costgoat.com/pricing/kling, costperclip.com/tools/klingapi, renderful.ai/blog/kling-api-pricing, eesel.ai/blog/kling-ai-pricing.
- Video model licences and VRAM:
  - ltx.io/compare/open-weights-video-models (published by Lightricks);
  - spheron.network/blog/ai-video-generation-gpu-guide;
  - thecascadehub.com, techiehub.blog, localaimaster.com.
- FLUX and Stability licences: en.wikipedia.org/wiki/Flux_(text-to-image_model), artificialguy.com/blog/flux-licensing-commercial-use, valuestreamai.com/free-models/flux-2-dev, topuseai.com.

## 4. Architecture and technical design

### 4.1 Where it fits

```text
Browser (React)                        Flask Studio API                         Workers
Generator page  ── POST /generation ──► generation_api.py ── enqueue job ──►  Job runner (existing)
  prompt, mode,                          validate, ownership,                    lane "gpu"  ─► local worker process
  provider, params                       cost check, caps                        lane "remote" ─► cloud adapter (HTTPS)
  ◄── Socket.IO job progress ──────────  (existing job events)                   lane "heavy"  ─► FFmpeg Ken Burns
Result grid → Open in Image Studio /     generations table + media_assets        output validated, moved, media row,
  Add to timeline (existing APIs)        (role 'generated')                      generation row in one transaction
```

New code lives in `studio_api/generation/`:
- `registry.py`: providers and models;
- `jobs.py`: job types;
- `local_worker.py`: the child process;
- `adapters/`: one file per cloud provider;
- `keys.py`: key storage;
- `costs.py`: estimates and caps;
- `generation_api.py`: the routes.

The frontend gets `features/generation/`.

### 4.2 Provider registry and adapter interface (D3)

The registry is a single table, like `models.MODELS`. Each provider entry records:
- `id`, `title`, `kind` (`local` | `cloud` | `ffmpeg`);
- `modes` (t2i, i2i, inpaint, upscale, restore, t2v, i2v);
- the parameter schema: allowed sizes, durations, counts, strength range;
- `model_ids`: a list, chosen by the owner in config and never by the browser;
- `licence` and `licence_url`;
- for local entries, the needed bundles;
- for cloud entries: the API hosts allow-list, the result-download hosts allow-list, the key name and the cost function.

An adapter implements one interface:
- `check()` returns the availability for the capability report;
- `estimate(params)` returns the estimated cost and time;
- `submit(params, inputs, ctx)` returns a remote task id or a local run;
- `poll(task)` returns the status;
- `fetch(task, dest)` saves the result;
- `cancel(task)`.

The UI is built from the registry, so adding a provider changes no page code. This is the guard against lock-in to one provider.

### 4.3 Job types and lanes (D4)

- **Job types:** `generation.image`, `generation.video` and `generation.cleanup`. They use the existing JobType `media` output kind, with `role='generated'`, `storage_kind='generated'` and `link_parent` for image-to-image and cleanup. An `on_commit` hook writes the generation row (§4.6) in the same transaction as the output media.
- **Lane `gpu`** (new): runs local model jobs. It runs **one job at a time**, because a second model would not fit in VRAM. Its own maximum run time is configurable. Existing lanes are unchanged.
- **Lane `remote`** (new): runs cloud jobs. They wait on the network and use almost no CPU, so they do not take a heavy-lane slot. A per-user limit applies (§5.4).
- The Ken Burns and slideshow engine stays on the existing heavy lane (FFmpeg).
- Adding lanes changes `runner.LANES`, which affects Phase 3 code. G1 does it test-first, and every Phase 3 job type keeps its lane.

### 4.4 Local models

- **Isolated runtime (D5).** PyTorch with CUDA, diffusers and friends are large, several GB. They change often and have their own advisories. They are **not** added to the core `requirements.txt`. A separate, hash-locked `requirements-gen.lock.txt` follows the ASR lock's 14-day rule. It is installed into its own environment that the local worker runs in. The core app never imports torch; it talks to the worker process. If the runtime is missing, local providers show "missing" with the reason, and everything else keeps working.
  - Alternative to evaluate in G0: ONNX Runtime with the CUDA or DirectML providers for the models that have ONNX exports (LaMa certainly; FLUX and Wan partly). This would be lighter but less proven for diffusion models.
- **Downloads.** Generation models are bundles in the existing model manager, pinned by revision and SHA-256. They are downloaded only by an explicit action in the Model Center, with a free-space check and the size shown before the download starts.
  - `BUNDLE_MAX_BYTES` (2 GiB) is too small for these models, which run to several GB to tens of GB (*to measure in G0*). The cap becomes per bundle, recorded in the registry, with a global ceiling set by the owner (P4-Q8).
- **Worker process.**
  - Spawned per job, or kept warm per model for a short idle time (G0 measures load time).
  - It runs with `-I` and is tied to the job's Job Object, as the ASR worker is.
  - It reports progress per diffusion step, which also gives cancellation between steps.
  - Seeds are recorded, so a result can be reproduced.
  - An out-of-memory error becomes a clear message ("This needs more video memory than this computer has; try a smaller size"), never a crash of the app.
- **Hardware detection.** The capability report gains the GPU name, VRAM and CUDA availability through the worker, so the core app needs no torch. Each local provider states its minimum VRAM, and the UI hides sizes the card cannot do.

### 4.5 Cloud providers

- **Requests.** HTTPS only, to the provider's allow-listed API hosts, with timeouts.
- **Results.** Downloaded only from the provider's allow-listed result hosts, with redirects re-checked (as in the model manager). Each result has a size cap, is validated with Pillow or FFmpeg, and then goes through the normal output path. This fixes L2.
- **No double payment after a restart.** The remote task id is stored in the job's config as soon as the provider accepts the request. Recovery after a restart **polls and fetches the existing task and never resubmits it**. Cloud jobs are `retry_safe=False`, so a retry always asks the user first, because it costs them money again.
- **Cancellation.** Cancel calls the provider's cancel endpoint where one exists. The UI says when a provider charges even for a cancelled task.

### 4.6 Data model (migration 0009, at implementation only; needs approval then)

`generations`:
- `id`, `owner_user_id`, `project_id`, `job_id`, `output_media_id`;
- `mode`, `provider_id`, `model_id`, `model_revision`;
- `prompt`, `negative_prompt`, `params_json` (size, steps, strength, seed, duration);
- `input_media_ids` (via `job_inputs`);
- `estimated_cost`, `currency`, `remote_task_id`;
- `created_at`.

It uses the same composite owner keys as every other table. This table drives history, "regenerate with the same settings" and the provenance label (§5.6). M8 forbids schema changes now, so this is a proposal only.

### 4.7 Frontend and workflow

- **Generator page, simple view:**
  - mode tabs (existing);
  - the prompt box;
  - for image-to-image and cleanup, an input picker that uses project media;
  - a size or shape choice;
  - a provider choice that defaults to the best available free one;
  - one **Generate** button;
  - the estimated time, plus the cost for cloud.
- **Advanced section (closed by default):** count, seed, steps, strength, negative prompt, model.
- **Running:**
  - the progress bar and steps reuse the existing job events and Socket.IO;
  - Cancel;
  - the job also appears in the Queue page.
- **Results grid:** Open in Image Studio, Add to timeline (current sequence), Use as background, Make variations, Regenerate, Download, Delete (using the existing delete and restore rules).
- **History tab:** past generations with their prompts and settings, newest first.
- **Cleanup (F3) inside the Image Studio:** a brush for "remove object" and "fill", plus "Restore photo". These run the generation cleanup job and create a version, like any Image Studio edit. They do not leave the editor.
- **Settings → API keys:** one row per cloud provider, with Add, Replace, Test and Remove. Once saved, a key is never shown again, only its last four characters. A plain explanation says who pays.
- **Model Center:** the generation bundles, with size, licence and minimum VRAM, plus Download and Remove.
- **The existing quality bar applies:** keyboard use, the axe checks and the 4 h / large-file rules of Phase 3.

## 5. Security and configuration

### 5.1 API keys (D6)

- **Where keys are stored:**
  - in **Windows Credential Manager**, through the Win32 `CredWriteW`/`CredReadW`/`CredDeleteW` calls with `ctypes`, which the code already uses for Windows APIs. This adds no new package, so nothing is installed;
  - the alternative is the `keyring` package (a new dependency; P4-Q5).
- **Key target name:** `AIKinz/<owner_user_id>/<provider_id>`. Keys are per user and never shared between users.
- **What never holds a key:**
  - the database, `config_json`, logs, job events and error messages: keys are redacted in all of them, with a test that searches every log for a planted key;
  - the browser, which sends a key once to `PUT /api/v2/keys/<provider>` and never receives it back.
- **"Test key"** makes the provider's cheapest free call (a model list), never a paid generation.
- **Architectural concern (C1).** Credential Manager belongs to the Windows account that runs the server. On the owner's computer with public registration through the Cloudflare link, every registered user's key would be stored in the **owner's** Windows profile, and the owner could read it. That is fine for a single-user or desktop setting, but not for a shared server. Proposal: **cloud keys are allowed only for users the owner marks as trusted**, or only for the owner's own account, while public registration is on (P4-Q3).

### 5.2 Environment configuration

New variables follow the `AIKINZ_*` pattern in `studio_api/config.py`. Each has a safe default:

- `AIKINZ_GEN_ENABLED`: default off until G1 ships.
- `AIKINZ_GEN_CLOUD`: default off. Cloud providers need explicit enabling by the owner.
- `AIKINZ_GEN_RUNTIME`: the path of the local generation environment.
- `AIKINZ_GEN_MAX_BUNDLE_GB`.
- `AIKINZ_GPU_MAX_RUNTIME_S`.
- `AIKINZ_GEN_DAILY_LIMIT`.

Keys are never accepted from environment variables in the Studio, to keep one storage path.

### 5.3 Authentication and authorisation

- Every new route requires sign-in, CSRF and the Origin check. Each joins the classification table in `tests/test_security_sweep.py` and the route table in `docs/SECURITY.md`, as M8 S7-F3 showed is required.
- Every row is scoped by owner. Input media must belong to the caller.
- **Concern (C2).** Today any signed-in user can start an allow-listed model download, and public registration is on. Generation bundles are many GB and use the owner's GPU, so it should not be possible for a stranger to start them. Proposal:
  - an **owner/admin flag** for installing models and enabling providers;
  - a per-user switch "may use local generation", off by default for new accounts while public registration is on (P4-Q3).
  - This needs a small change to the users database (P4-Q4).

### 5.4 Usage limits and cost controls

- **Per-user limits:** queued and running generation jobs (default 1 running and 5 waiting per user, separate from the existing 50-job limit), and a daily count.
- **Cloud spending, with the user's key:**
  - an estimate is shown before every submit;
  - the user sets a monthly spending cap per provider;
  - a hard refusal when a request would pass the cap (estimated);
  - a confirmation dialog above a per-request amount;
  - **no automatic retries of paid calls**;
  - a running monthly estimate on the Settings page.
  - Estimates come from the registry's cost function and are labelled "estimated". The provider's bill is the real figure.
- **Local, protecting the owner's computer:** one GPU job at a time, a maximum run time, the largest size allowed per VRAM, and a disk check before every output.

### 5.5 Protecting the existing backend

- Phase 3 job types, lanes, routes and schemas are unchanged, except for the lane additions (§4.3), which are test-first and regression-gated.
- Core `requirements.txt` gains nothing for local generation (D5). Any core addition goes through the existing pin and audit route.
- The full Phase 3 regression (pytest, Vitest, every browser suite) is a gate for every Phase 4 stage.

### 5.6 Content and provenance

- **Content policy for local models:**
  - the v1 code turned the safety checker off (L1);
  - Phase 4 proposes a prompt filter plus an image safety classifier on local outputs, with a refusal message;
  - cloud providers apply their own moderation, and their refusals are shown as they are.
  - The owner decides how strict this is (P4-Q7). Public registration makes it important.
- **Provenance:** every generated file records its provider, model and date in the generations table. Proposed: write "AI-generated" metadata (PNG text chunk or MP4 tag) into the file and show a badge in the UI. C2PA content credentials are reviewed in G0 (a library would be a new dependency).
- **Likeness:** no feature to target real people. Provider terms also forbid it.

## 6. Risks and prerequisites

| # | Risk | Effect | Mitigation |
|---|---|---|---|
| X1 | PyTorch support for Blackwell (sm_120) on Windows | The local runtime may not run on the owner's card | G0 proves one pinned torch + CUDA build on this card before any stage depends on it |
| X2 | Video models may not fit 16 GB at a useful speed | F4 local may be slow or impossible | G0 measures; fall back to Ken Burns + cloud, and label it honestly |
| X3 | Licence misread | Shipping a non-commercial model | G0 records the official licence text, its date and its URL for each model; non-commercial models are excluded |
| X4 | Cloud model churn (deprecations within months) | Adapters break | Model ids in the registry; deprecation checked at each release; an adapter test against recorded responses |
| X5 | Double charging after a crash or restart | The user pays twice | The remote task id is stored at once, recovery polls instead of resubmitting, no automatic paid retries (§4.5) |
| X6 | Keys leaking into logs or errors | Account abuse | Redaction plus a planted-key test across logs, DB and responses |
| X7 | Strangers using the GPU or cloud features over the public link | Owner's machine overloaded; abuse | C2 gating, per-user limits, off by default |
| X8 | Disk use by multi-GB bundles | Disk full | Free-space check, sizes shown, Remove in the Model Center |
| X9 | Supply-chain and advisory load of the torch stack | Security debt | Separate lock, 14-day rule, `run_audits.py` covers the gen lock |
| X10 | Harmful content from local models | Legal and reputational harm | §5.6 policy and filter |
| X11 | Interference with Phase 3 | Regressions | Separate module, test-first lane change, full regression per stage |

**Prerequisites before any implementation:**
- M8 formally accepted;
- the owner's Phase 4 implementation authorisation;
- G0 results reviewed;
- answers to P4-Q1 … P4-Q12.

## 7. Testing strategy and release gates

- **No paid calls in automated tests.** Cloud adapters are tested against a local fake provider server (a Flask test app that replays recorded responses: accepted, running, succeeded, failed, refused, rate-limited, timed out, oversized, wrong host redirect). Real-provider tests are opt-in only (`AIKINZ_TEST_GEN_<PROVIDER>=1`, run by the owner with their own key and a budget cap) and are counted apart, like the ASR tests.
- **No model downloads in the default run.** Local generation logic is tested with a tiny fake worker that writes deterministic images and videos. Real-model tests are opt-in (`AIKINZ_TEST_GEN_MODEL=<bundle>`) and are run by the owner on the RTX 5070 Ti.
- **Security tests:**
  - the sweep classification for each new route;
  - the planted-key redaction test;
  - ownership of inputs;
  - CSRF and Origin;
  - the host allow-list for result downloads (redirects to another host refused);
  - size caps;
  - output validation (a corrupt result is refused).
- **Job tests:** cancellation mid-step; restart recovery of a remote task (polls, never resubmits); OOM becomes a clean failure; the GPU lane runs one job at a time; Phase 3 lanes are unchanged.
- **Browser suites (Playwright, new ports):** generate with the fake provider, then open in Image Studio, add to timeline, export; the API keys page; keyboard and axe checks; cost confirmation.
- **Quality gates for local models (G0 fixes the numbers, the owner approves them):**
  - time per 1024² image and per second of video on the owner's card;
  - peak VRAM;
  - a fixed prompt set reviewed by the owner;
  - no gate on artistic quality beyond the owner's review.
- **Release gate for each stage:**
  - full pytest, Vitest, tsc/oxlint/build and every browser suite green (Phase 3 included);
  - `run_audits.py` clean or the exceptions accepted;
  - the report and the evidence committed;
  - independent review and formal acceptance before the next stage.

## 8. Implementation roadmap (proposed; nothing here is authorised)

| Stage | Content | Depends on | Acceptance criteria (summary) |
|---|---|---|---|
| **G0** Evaluation | No repo code. In a throwaway environment outside the repo: confirm licences and prices from official pages; install one pinned torch+CUDA build and measure the candidates of §3.2 on the RTX 5070 Ti (time, VRAM, RAM, disk); test the ONNX alternative for LaMa; check whether DALL·E 3 is still offered; a fixed prompt set with outputs for the owner's review. **Needs separate owner approval for the installs and downloads** (the restriction of 2026-12-16 forbids them now). | Owner approval; may run before M8 acceptance only if the owner says so | A G0 report: one table per model with the official licence (URL, date), size, VRAM, time, quality notes; a recommendation per feature; updates to this plan |
| **G1** Foundation | `studio_api/generation/` registry and adapter interface; `generations` table (migration 0009); job types; `gpu` and `remote` lanes (test-first); fake local and cloud providers for tests; Generator page live with the **FFmpeg Ken Burns and slideshow** engine (F5, free, CPU, no new dependency); capability report updated (`dalle3` renamed per P4-Q6); security sweep rows | M8 accepted; authorisation | Image to video with Ken Burns works end to end from the Generator into the timeline; Phase 3 regression green; new routes classified |
| **G2** Keys and cloud | Credential Manager storage; Settings → API keys; OpenAI image adapter (t2i, i2i, edit); Kling adapter (i2v, t2v); cost estimates, caps and confirmation; remote-task recovery; C1/C2 gating | G1 | Fake-provider suite green; opt-in real calls pass with the owner's key under a cap; planted-key test; recovery never resubmits |
| **G3** Local images | Gen runtime lock and environment; bundles in the Model Center; local worker; F1 and F2 with the G0-chosen model; hardware detection; OOM handling; content filter | G0, G1 | The owner's card meets the G0 time and VRAM gates; cancel between steps; filter works; Phase 3 untouched |
| **G4** Cleanup and restoration | LaMa object or text removal brush; generative fill; restore photo/face; all as Image Studio versions; `object_removal`, `text_removal`, `generative_fill` capabilities become real | G3 (and G0 licences) | Brush edits create versions; undo and restore work; capability rows honest |
| **G5** Local video | Wan 2.2 TI2V-5B (or the G0 choice) for t2v and i2v; long-job progress and cancel; clips land in the project ready for the timeline | G3, X2 result | G0 gates met or the feature is labelled honestly unavailable |
| **G6** Workflows | Variations, regenerate, history, "Use as background", AI Assistant suggestions that call the generator | G2–G5 | Browser suites for each workflow; keyboard and axe |
| **G7** Closeout | Security sweep, audits, performance, full regression, report, screenshots | All | As the M8 closeout model: checklist proven row by row, independent review |

The stages follow M8's practice: each is separately reviewed and accepted, tests come first for fixes, there are no amends, rebases or force-pushes, and each stage commits its evidence.

## 9. Decisions proposed and questions for the owner

**Decisions proposed (for approval):**
- **D1.** New module `studio_api/generation/`; `generator.py` is reference only.
- **D2.** Free local defaults plus OpenAI and Kling adapters with the user's key (§3.2).
- **D3.** Provider registry and adapter interface; no lock-in.
- **D4.** New `gpu` (one at a time) and `remote` lanes; Ken Burns on heavy.
- **D5.** The local generation runtime is isolated in its own hash-locked environment; the core never imports torch.
- **D6.** Keys in Windows Credential Manager via `ctypes`, per user, never shown again.

**Questions:**

| # | Question | Proposal |
|---|---|---|
| P4-Q1 | May G0 (installs and downloads in a throwaway environment outside the repo) run during the M8 pause, or only after M8 acceptance? | Only after acceptance, unless you allow it earlier; it changes nothing in the repo |
| P4-Q2 | Owner-paid generation (credits or a subscription) is out of Phase 4. Agreed? | Yes, per the free rule |
| P4-Q3 | With public registration on, who may use cloud keys and local generation? | Owner plus users the owner marks as trusted; off for new accounts |
| P4-Q4 | May the users database gain a role flag (owner/admin, trusted) for P4-Q3? | Yes, as a small separate migration in G1 or G2 |
| P4-Q5 | Credential Manager through `ctypes` (no dependency) or the `keyring` package? | `ctypes` |
| P4-Q6 | Rename capability `dalle3` to a provider-level id (`openai_images`) and keep model choice in the registry? | Yes |
| P4-Q7 | How strict a content filter for local models (off / standard / strict)? | Standard, not switchable by ordinary users |
| P4-Q8 | Largest single model bundle allowed (the current cap is 2 GiB)? | Per-bundle sizes in the registry, global ceiling 40 GB, shown before download |
| P4-Q9 | Default local image model: FLUX.1 schnell, FLUX.2 klein 4B or SDXL? | Decide after G0 |
| P4-Q10 | Is local video (Wan 2.2) wanted if G0 shows it takes minutes per few seconds of clip? | Decide after G0 |
| P4-Q11 | "AI-generated" metadata and badge on every output: yes? C2PA later? | Yes; C2PA reviewed in G0 |
| P4-Q12 | How does Phase 4 branch from the main line once M8 is accepted (from the accepted M8 head, own branch `phase4/impl`)? | Yes; `phase4/plan` stays a planning branch |

## 10. Assumptions

- **A1.** The Studio stays a local Flask server with a browser UI for Phase 4, and may be packaged later without changing this design.
- **A2.** The owner's RTX 5070 Ti is the reference machine for local gates. Users without a suitable NVIDIA card get the free FFmpeg engine and cloud-with-own-key.
- **A3.** Provider APIs stay asynchronous for video (submit, poll, fetch), as today's Kling API is.
- **A4.** Public registration through the quick link remains as the owner approved it (Option B), so the multi-user concerns C1/C2 are real.
- **A5.** No Phase 3 behaviour changes are wanted except the lane addition, which is test-first.
