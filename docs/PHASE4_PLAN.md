# Phase 4: AI Generator, preparation plan

Revision 12, 2026-12-19. Branch `phase4/pre-g0-prep` (revisions 1 to 11 were made on `phase4/plan`). Revision 1 is `282ede6`, created from `m8/impl` `1b09627`; revision 2 is `a8c2641`; revision 3 is `41fe03b`; revision 4 is `4ff7ba8`; revision 5 is `9167e97`; revision 6 is `c18271f`; revision 7 is `adc40af`; revision 8 is `6d383c0`; revision 9 is `0cf14e0`; revision 10 is `1c46b5c`; revision 11 is `f900ff1`. This is a planning document only.

## Changes in revision 12

Records the owner's decisions of 2026-12-19. The architecture, stages, tests and gates are unchanged.

1. **P4-Q15 to Q18 are decided** (§9, §10). Each follows the recommendation given in revision 11 and in the preparation document §2:
   - P4-Q15: option B, permissive licences by default; OpenRAIL-family weights only with owner sign-off for the exact model and licence version;
   - P4-Q16: option A, correct the visible Studio and API wording in G1 and keep the `dalle3` and `kling` ids as `disabled`; the sign-in pages are not touched;
   - P4-Q17: option A, NVIDIA CUDA first; CPU, DirectML and Windows ML paths evaluated in G0 for the light, ONNX-capable models only;
   - P4-Q18: option A, gated models are excluded in Phase 4. FLUX.1 [schnell] is therefore excluded while its official download is gated.
2. **New owner decision P4-Q19: the content filter applies to every role, including the owner** (§5.7). Revision 11 only said that standard and trusted users cannot switch it off.
3. **Earlier text.** Where an older "Changes in revision" section, the §12 map or the preparation document still calls P4-Q15 to Q18 open, that was correct when written; this revision supersedes it.
4. **Carried forward, not decided here.** The review of the AI Generator proposal (2026-12-19) raised points to settle in a reviewed update of the preparation document, or of this plan, before the owner is asked to authorise G0: a larger test set, a stricter acceptance rule with stated sample counts, a separate safety test set, checkpoints inside G0, and how the Model Center describes model licences apart from rights in outputs. The §5.4 rate limits stay provisional until G0 has measured job times. The content policy categories are reviewed in G1.
5. **Preserved:** local, free generation only; all earlier decisions; D7 remains proposed. Neither G0 nor implementation is authorised.

## Changes in revision 11

The independent review of `1c46b5c` found the three revision 9 findings addressed at the design level and asked for two clarifications before accepting the complete preparation plan. Revision 11 makes them. It changes only the reverse-race test, the handle-ownership rules and the tests of §4.5, with the matching risk, assumption and map entries; every revision 5, 7, 8, 9 and 10 decision is preserved.

1. **Every handle compared in the reverse-race test is local to the test harness.** `CompareObjectHandles` needs two handles that are valid in the calling process, and a handle value from the server, the donor or the worker means nothing in the harness. The harness now duplicates each of the six endpoint references and each inspector File handle into its own process, with access it already holds through process handles it owns (never by opening a process id), compares only those local handles, and closes every temporary duplicate straight after. Any enumeration, access, duplication, comparison or close error makes the run inconclusive, and therefore failed. The object comparison, every pause point, the concurrent Phase 3 checks, the EOF check and the revision 8 negative control are unchanged.
2. **The native call boundary of each transfer is defined.** Revision 10 marked a pipe end consumed before the call; that was too early, because an exception in the Python wrapper or in argument conversion before `DuplicateHandle` is entered leaves the source open and owned by the server. Now: before native dispatch, the end is still owned and cleanup closes it exactly once; once native dispatch has begun, it is consumed whatever the result, and an exception after that never leads to a second close. If it cannot be shown which side of the boundary an exception came from, the end is treated as consumed (never closed) and generation is marked unavailable until restart: a possible leak of one non-inheritable handle is accepted, a possible double close is not. New fault-injection tests cover an exception before and after the native API is entered (X39, A20).
3. **Risks and assumptions:** X37 and X39 updated; A19 extended with the handle enumeration the harness uses; new A20 (the ctypes call boundary; to verify in G0).
4. **Preserved:** local, free generation only; all revision 5, 7, 8, 9 and 10 decisions; the existing transfer 1, 2 and 3 failure tests, partial-transfer tests and handle-count checks; no worker resumes after any failure; D7 remains proposed; P4-Q15 to Q18 remain open owner decisions.

## Changes in revision 10

The independent review of `0cf14e0` agreed with the handle-donor approach and asked for three corrections before accepting it. Revision 10 makes them. It changes only the launch details and tests of §4.5; every revision 5, 7, 8 and 9 decision is preserved.

1. **Job Object membership is established, not assumed (blocking item).** The Studio server is not itself a member of `procs`' process-wide Job Object (`KILL_ON_JOB_CLOSE`), so "the donor is in the same jobs as the server" did not put the donor in it. Now the donor is created inside the process-wide job, through `PROC_THREAD_ATTRIBUTE_JOB_LIST` at creation, and the server confirms it with `IsProcessInJob` before any pipe end is transferred. The worker inherits that membership from the donor, the server confirms it, and only then is the worker put in its per-job job, nested inside the process-wide one. The donor is then ended, the per-job checks run and the worker resumes. If the server dies at any point, Windows closes its handle to the process-wide job and `KILL_ON_JOB_CLOSE` ends the donor and the worker. Phase 3 process management is unchanged (X38).
2. **`DUPLICATE_CLOSE_SOURCE` ownership rules.** Windows closes the source handle whether the call succeeds or fails, so each transfer consumes the server's handle once attempted, and the launcher never closes that value again. A failed transfer, including one after earlier transfers succeeded, ends the donor and cleans up the rest; no worker resumes (X39).
3. **The reverse-race test identifies the actual pipe objects.** Its result no longer depends on numeric handle values, which only have meaning in one process. The harness compares every handle in the inspector with the six real pipe endpoints using `CompareObjectHandles`. The EOF check, the repetitions at every pause point, the concurrent Phase 3 launches and the revision 8 negative control all stay.
4. **New tests:** the server is killed at each launch pause point, with checks that no donor survives, that no pipe endpoint stays open and that no worker runs outside the job hierarchy. There are fault-injection tests for each transfer and for cleanup after a partial transfer, and Job Object configuration tests.
5. **Risks and assumptions:** new X38 (server death during a launch) and X39 (double close of a consumed handle); new A19 (the job-list attribute, job inheritance through the parent-process attribute, nesting and `CompareObjectHandles`; to verify in G0). X37 stays open.
6. **Preserved:** local, free generation only; all revision 5, 7, 8 and 9 decisions; D7 remains proposed; P4-Q15 to Q18 remain open owner decisions.

## Changes in revision 9

The independent review of `6d383c0` agreed with the revision 8 handle list and tests and found one remaining race in the opposite direction. In revision 8 the worker's three pipe ends were briefly inheritable inside the Studio server. During that moment, another thread calling `CreateProcessW` with `bInheritHandles` TRUE and no handle list of its own would give its new process those pipe ends. Microsoft's Raymond Chen describes this race and the helper-process remedy in The Old New Thing (2020-03-06 and 2026-05-11). Revision 9 removes the race instead of guarding it (§4.5 "Launching through a handle donor"). It is a small change to the launch step; every revision 5, 7 and 8 decision is preserved.

1. **The Studio server never holds an inheritable handle for the worker.** Before each launch the server starts a dedicated, minimal **handle-donor process**, suspended and never resumed, so none of its code ever runs. The server copies the worker's three pipe ends into the donor as inheritable handles and closes its own copies of them in the same call (`DuplicateHandle` with `DUPLICATE_CLOSE_SOURCE`). It then creates the worker itself, naming the donor as the worker's parent with `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS`, so the worker inherits from the donor, never from the server. The donor is terminated straight after the launch. This is the helper-process approach from Raymond Chen's articles, with the helper kept suspended and used for one launch only.
2. **Preserved:** the AppContainer with zero capabilities, the child-process policy, the per-job Job Object (the server still holds the worker's process handle, assigns it to the job and terminates it), exactly three inherited pipe handles, and no other parent or application handles. These still come from the server's own attribute list; the donor only supplies the three handles.
3. **Not relying on the static scan.** The scan for `os.system`, `os.popen`, `os.spawn*` and `close_fds=False` stays as hygiene, and §4.5 now lists every process launch in the server code at `1b09627`. Neither is relied on: native libraries or direct Win32 calls in the server could start processes that no source scan sees. With the donor, any such launch, however it is made, finds no inheritable worker handle in the server to pick up.
4. **A direct hostile test of the race:** the launcher is paused at each point of the launch, while another thread makes a raw `CreateProcessW` call with `bInheritHandles` TRUE and no handle list, starting a harmless inspector that looks for the worker's pipe handles. It is repeated under concurrent Phase 3 launches. A negative control, the revision 8 sequence run in the test only, must show the leak, proving that the test can fail.
5. **The revision 8 canary, handle-table and open-process tests stay** unchanged; the new test covers the opposite direction. The donor is added to the processes the worker must fail to open.
6. **New risk X37** (the reverse race), open until the donor design passes G0 and the new test in G2, and **new assumption A18** (the combined launch attributes and the suspended donor work as described; to verify in G0). If G0 shows they do not, a single-threaded launch broker is the fallback, and it comes back for review.
7. **Preserved:** local, free generation only; all revision 5, 7 and 8 decisions; D7 remains proposed; P4-Q15 to Q18 remain open owner decisions.

## Changes in revision 8

The independent review of `adc40af` agreed with the five revision 7 corrections and asked for one clarification: an explicit restriction of the Windows handles the worker inherits. Revision 8 adds it (§4.5 "Handle inheritance"). It is a clarification, not a redesign; every revision 5 and revision 7 decision is preserved.

1. **Only the three pipe handles are inherited.** The launch attribute list gains `PROC_THREAD_ATTRIBUTE_HANDLE_LIST`, holding only the worker's ends of the stdin, stdout and stderr pipes. `bInheritHandles` is TRUE only because Microsoft requires it for the list; the list is what limits inheritance.
2. **Nothing else can be inherited:** not the Studio server process, its threads, the Job Object, tokens, other processes, files or other IPC objects. The parent's own pipe ends are never inheritable, and every process launch in the app uses an explicit handle list or no inheritance at all, so a concurrent launch cannot pick up the worker's pipe ends (X36).
3. **The attribute list follows Microsoft's documented requirements** for `InitializeProcThreadAttributeList`, `UpdateProcThreadAttribute`, `STARTUPINFOEXW` and `CreateProcessW` (the steps are listed in §4.5).
4. **Hostile tests:** inheritable "canary" handles of every listed kind exist in the parent during the launch, and the worker cannot use any of them. The worker's attempts to open the parent, its threads and other processes with `PROCESS_CREATE_PROCESS`, `PROCESS_VM_WRITE`, `PROCESS_DUP_HANDLE` and related rights are all denied.
5. **No weakening:** the AppContainer and the child-process policy are unchanged. If inherited anonymous pipes did not work inside the container, the plan would not add capabilities or grant all application packages access; any alternative channel would come back for review.
6. **Preserved:** local, free generation only; all revision 5 and revision 7 decisions; D7 remains proposed; P4-Q15 to Q18 remain open owner decisions.

## Changes in revision 7

The independent review of `c18271f` agreed with moving network enforcement to the operating system (AppContainer) and asked for five technical corrections before D7 can be accepted. Revision 7 makes them; every revision 5 decision is preserved, D7 stays proposed, and P4-Q15 to Q18 stay open.

1. **Child-process restriction corrected** (§4.5 design point 3). Revision 6 wrongly said that a Job Object process limit of 1 stops the worker starting programs and could be raised "only for a named executable". A Job Object limit counts processes alive at once; it is not a list of allowed programs. The worker is now created with `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` and `PROCESS_CREATION_CHILD_PROCESS_RESTRICTED`, so Windows refuses every process it tries to create. The per-job Job Object stays for tracking, a count-only limit and termination. A helper program, if G0 proves one is needed, is started by the trusted parent itself, from a verified path, in the same AppContainer and Job Object. Process creation through Windows services (WMI, Task Scheduler, COM, the shell) is covered by the AppContainer's access checks and tested. Windows compatibility: Windows 10 version 1709 or later (A15).
2. **GPU access inside the AppContainer** (§4.5 "GPU access inside the AppContainer"). G0 checks driver loading, device access, the CUDA runtime and libraries, VRAM allocation and release, and a real inference on the RTX 5070 Ti, and records every permission the container is refused. No capability is added to make the GPU work, and never a network capability. If CUDA cannot work safely inside the container, generation stays unavailable until a separately reviewed design is approved (new availability row, X33).
3. **Firewall fallback described as a different, weaker mode** (§4.5 "Firewall mode is not network isolation"). It is never called network-isolated. Loopback and brokered operations, DNS resolution through the DNS Client service in particular, are evaluated and are expected not to be covered (X32, X34). It is not proposed for adoption: it could only follow a separate owner decision and independent review, and if its real restrictions cannot be verified, generation stays unavailable.
4. **Verification strengthened** (§4.5 "Checked before every job" and "Tests and evidence"). The primary owner-run evidence is now Windows Filtering Platform drop events (`netsh wfp`, optional audit events 5157 and 5152) with a `pktmon` packet capture; socket-table sampling is supplementary. DNS tests use a fresh random name under the reserved `.invalid` domain, so they can never be answered from a cache. Every default test aims only at loopback, reserved documentation addresses or `.invalid` names, and a test checks that list. The hostile tests cover Python sockets, raw `ctypes` connections, UDP, DNS, direct process creation and process creation through Windows services. Any failed or inconclusive result blocks generation.
5. **Writable locations defined** (§4.5 "Writable locations"). TEMP and TMP, Python bytecode, the Hugging Face, PyTorch, Triton and CUDA caches, and profile folders all point into per-job folders that are discarded after the job. The AppContainer's own storage folder is emptied before and after every job. The size is checked with every heartbeat against a new per-job disk limit (§5.4). A shared, read-only CUDA cache is considered only if G0 justifies it.
6. **Preserved:** local, free generation as the only direction; all revision 5 decisions; D7 remains proposed; P4-Q15 to Q18 remain open owner decisions, with recommendations only.

## Changes in revision 6

The independent review of `9167e97` accepted the revision 5 direction at planning level and raised one technical point: environment variables and a test-only socket guard do not stop worker code from opening network connections at run time. Revision 6 answers it; every other revision 5 decision is preserved.

1. **Runtime enforcement is defined** (§4.5 "Network isolation of the generation worker"). The worker is cut off from the network by the operating system, not by its own settings: it runs in a Windows **AppContainer with no network capabilities**, so the Windows Filtering Platform refuses every socket it or any of its child processes opens, loopback included. The per-job Job Object also allows the worker no child processes.
2. **Windows mechanisms evaluated** (§4.5 table): environment variables, an in-process socket guard, a low integrity level, AppContainer, a Windows Firewall outbound rule, a separate Windows account, Windows Sandbox or a Hyper-V VM, and WSL2. AppContainer is the proposed mechanism; a Windows Firewall block rule on the runtime's own interpreter is the fallback if G0 finds CUDA cannot run inside an AppContainer; the others are rejected with reasons.
3. **Downloads are separated from generation** (§4.5 "Downloads are a separate process"): model and runtime downloads run only in a download helper process, started by an owner click, outside every generation job, connecting only to allow-listed hosts. The worker never downloads; its model folders are read-only to it.
4. **Fail safe, and no unverified claim** (§4.5 "Checked before every job"): before every job the parent confirms the isolation on the actual process. If it cannot be confirmed, generation is unavailable with the reason; there is no unisolated mode in Phase 4. The UI and documents say "network-isolated (verified)" only when the checks pass, and never call the worker "offline" otherwise. Known limits are documented (X31, X32).
5. **Tests and verification evidence** (§4.5 "Tests and evidence", §7, §8 G0 and G2): hostile probes through the real launcher (Python sockets, a raw `ctypes` connect, DNS, and a child `curl.exe`), token checks, fail-safe tests, and owner-run evidence on the reference machine during a real CUDA generation. The socket guard remains only as a unit-test aid.
6. **Preserved:** all other revision 5 architecture and feature decisions.
7. **P4-Q15 to Q18 remain open owner decisions** (§10): the table now gives "Recommendation (not approved)" for each, and §9 states that they are not part of the decision record. New proposed decision D7 (network isolation), awaiting review.

## Changes in revision 5

**Owner decision (2026-12-16):** AI Kinz Studio is built **without depending on paid AI services**. Generation is local and free: free, locally run models and open-source software, used only where their licences permit our intended use. Kling, OpenAI, Stability AI, Google Veo, Runway and other paid cloud providers are neither required nor implemented. We build our own comparable workflows; we do not reproduce any proprietary model, and we do not claim the same quality. §12 maps each of the owner's ten points to its section.

1. **Local, free generation is the required and only architecture in scope** (§0, §2, D2 revised). Registry kinds are `local` and `ffmpeg` only, and the set is closed by a test (§4.2).
2. **Paid cloud integrations are out of the roadmap** (§8): the former G2 "owner cloud keys and cloud adapters" stage is removed. No paid provider is a dependency.
3. **Removed from the required scope:**
   - API-key storage (former §5.1), cloud spending caps and cost accounting (former §5.5), the cloud submission journal (former §4.5), paid-provider adapters and their tests;
   - the `remote` lane and its settings (§4.3, §5.2), and the cloud rate limits (§5.4);
   - the `generation_submissions` table (§4.6).
   The reviewed designs are **kept, unchanged, in Appendix A** for reference only. They are not implemented or activated.
4. **Extensibility without activation:** adding an external provider later would need a new registry kind, which needs a separate owner decision and a new review (§4.2, Appendix A).
5. **Model evaluation refocused on local models** (§3.1, §3.2): licences, Blackwell compatibility, VRAM and RAM, speed, quality, disk, offline operation and hardware tiers.
6. **New §3.5 "Building comparable functionality ourselves":** for each commercial capability, our local approach, its building blocks and its honest limits, including longer videos made by chaining clips.
7. **Preserved unchanged:** the security, roles, permission gate, worker isolation and race-free output collection, rate limits and admissions, original-media protection, labels and content policy of revisions 2–4 (§4.4, §5.3, §5.4, §5.7). Cloud-only references inside them are removed.
8. **Free software versus free weights** (§3.3): code, weights, component models (text encoders, VAEs, classifiers) and runtime libraries each get their own licence check, including commercial-use rights for outputs; "free of charge" is not treated as "free to use".
9. **No silent paid fallback** (new §4.5): when a local model is missing, does not fit the hardware, or fails, the feature shows as unavailable with the reason, or offers another *approved local* model as an explicit choice. There is no network provider to fall back to, and the worker runs offline.
10. **One click and never split, trim or shrink** (§2.1, §4.4): tiling, crop-and-composite and internal copies handle large media; "Best for this computer" picks the model.

Other consequences:
- D4 keeps lane-specific claiming, with the remote lane removed;
- D6 (keys) is withdrawn from scope;
- P4-Q3, Q5, Q6 and the remote part of Q14 are superseded;
- new questions P4-Q15 to Q18;
- the dalle3 and kling capability ids stay `disabled`, with new detail text that needs approval (§5.6).

**Deferred product direction (owner, 2026-12-16):** four advanced editing capabilities are recorded for a **future, dedicated Advanced Video Editing phase**, to be planned only after Phase 4 is completed and formally accepted (Appendix B). They are not in Phase 4 scope. They are not designed here, and they do not change any Phase 4 stage.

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
  - **Neither implementation nor G0 is authorised.** No application code changes; no package installs, model downloads, G0 experiments or paid API calls.
  - Phase 3 and M8 branches are not modified, merged or rebased.
  - Phase 4 implementation begins only after M8 is formally accepted **and** the owner explicitly authorises it.
- **What this document changes:** nothing in the application. Only this file, on `phase4/plan`.
- **Branches left as they are:** `m8/impl` `1b09627`, `m8/plan` `d785352`, `phase3/video-studio` `96352a0`.
- **Product direction (revision 5, owner decision):**
  - AI Kinz builds its own generation features on **free, locally run models and open-source software**.
  - No paid AI service is required, integrated or activated: not Kling, OpenAI, Stability AI, Google Veo, Runway or any other.
  - The cloud designs of revisions 2–4 are kept in Appendix A for reference only. Using any external provider in future needs a separate owner decision and review.
- **What "free" means in this plan:**
  - no fee for the software or the model weights;
  - **and** licences that permit the intended use, including commercial use of outputs where the owner intends it (§3.3).
  - Running costs on the user's own computer (electricity, disk space, GPU time) are the user's own, and they are shown honestly as time and size.
- **Comparable, not identical:** we build our own workflows around suitable local models. We do not reproduce proprietary models, and we never claim the same output quality as commercial tools (§3.5).
- **No spending, no payments:** AI Kinz has no payment or billing infrastructure and makes no paid calls (P4-Q2, §5.5).
- **Facts versus assumptions:**
  - Facts about this repository were read from the code at `1b09627` (§1).
  - Licences, VRAM figures and model sizes come from a web search on 2026-12-16. Most of those sources are third-party summaries that disagree with each other, so every such figure is marked *to verify*. G0 replaces each one with the official source (§3.3).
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
| L2 | Results fetched with `urlretrieve` from any URL: no host check, no size cap, no validation | Allow-listed hosts, caps, validation (§4.4) |
| L3 | `from_pretrained(model_id)`: no revision pin, no hash | Pinned, hashed bundles |
| L4 | The Kling token refresh (`attempt % 750 == 749`) can never run within its 180-attempt loop | The code was never tested |
| L5 | `dall-e-3` and `kling-v1` are hard-coded | Model ids live in the registry; paid providers are out of scope (revision 5) |
| L6 | No tests | — |

### 1.5 The owner's computer (read 2026-12-16; not a benchmark)

- AMD Ryzen 7 7800X3D, 8 cores;
- 31.1 GB RAM;
- **NVIDIA GeForce RTX 5070 Ti, 16,303 MiB VRAM, compute capability 12.0 (Blackwell), driver 610.88**;
- 704 GB free on C:.
- PyTorch, diffusers and keyring are not installed. ONNX Runtime 1.32 is installed, with the CPU provider only.

## 2. Requirements and feature scope

### 2.1 Product principles (owner's standing rules)

1. **One click where possible:** working defaults, "Best for this computer" model choice (§4.4), and an Advanced section that is closed by default.
2. **Never make the user split, trim or shrink their media.** If a model needs a smaller input, the app prepares its own temporary copy for that request, using tiling or crop-and-composite where that keeps full resolution (§4.4), and says so. The original is never changed.
3. **Local and free only (revision 5).** Every feature runs on the user's computer with free software and free weights whose licences allow our use (§0, §3.3). No paid service is required or used.
4. **No silent fallback (revision 5).** A missing, unsuitable or failed model never leads to a paid or network service. The feature shows as unavailable, or another approved local model is offered as an explicit choice (§4.5).
5. **Honest labels and claims:** a model shows as available only after a real check; AI output is labelled as AI output (§5.7); quality is never claimed to equal a commercial tool (§3.5).
6. **Generated media is ordinary project media:** it opens in the Image Studio, goes on the timeline and exports.
7. **Conventional editing stays conventional:** cutting, joining, transitions, titles, audio and colour use FFmpeg and the existing Phase 1–3 processing, not AI models.

### 2.2 Features

Engines: local models in the isolated generation runtime (§4.4), and FFmpeg. Every model is subject to G0 and the licence checks of §3.3. All candidates are *to verify*.

| Id | Feature | Nature | Local approach (candidates) |
|---|---|---|---|
| F1 | Text to image | Generative | FLUX.2 [klein] 4B; SDXL as an alternative, only with owner sign-off (P4-Q15). FLUX.1 [schnell] is excluded while gated (P4-Q18) |
| F2 | Image to image | Generative | The same family, image-to-image mode; optional structure guidance (edges or depth) where a licence-clean control model exists |
| F3a | **Basic enhancement** | Traditional processing only: brightness, contrast, levels, sharpening, and resizing by resampling. Nothing is invented. Labelled "Enhanced" | Existing Image Studio operations, e.g. `upscale` (Lanczos, already labelled "not AI") |
| F3d | **AI upscaling** | A neural network enlarges the picture and may reconstruct plausible detail that was not in the original. Labelled **"AI-enhanced"**, with the disclosure "AI upscaling can add detail that was not in the original" | Real-ESRGAN ×4 in tiles, or another model that passes G0 and §3.3 |
| F3b | **Restoration** | Model-based reconstruction of damaged detail (old photos, faces). Labelled "AI-restored", because a model invents plausible detail | One face or photo restoration model with commercial-use rights (G0; CodeFormer is reported non-commercial and is excluded) |
| F3c | **Generative editing** | New content inside a picture: remove an object or text, generative fill, extend the canvas. Labelled "AI-generated"; the content policy applies | LaMa for removal; the local image model's inpainting for fill and extension; click-to-select with a segmentation model (SAM family, licence to verify) |
| F4 | Text to video | Generative | Wan 2.2 TI2V-5B if G0 shows it is practical on 16 GB; a smaller approved model as the lighter option; longer results by chaining (§3.5) (P4-Q10) |
| F5a | **Motion effects** (Ken Burns, slideshow) | **Not AI.** FFmpeg pans, zooms and transitions over the user's own pictures. Never called "AI video" and never labelled AI-generated | FFmpeg (exists; CPU) |
| F5b | **AI image to video** | Generative: a model invents motion and new frames | Wan 2.2 TI2V-5B image mode; CogVideoX only if Wan fails G0 and its licence passes |
| F6 | Workflows and integration | Open in Image Studio, add to timeline, use as background, variations, regenerate, history | — |
| F7 | Extensibility | A new **local** model is one registry entry, one worker handler and its licence record, plus a feature component if it adds a new kind of control. External providers are not part of F7 (§4.2, Appendix A) | — |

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

- **Paid cloud AI providers, API keys, spending caps and billing** (revision 5). The earlier designs are kept in Appendix A for reference only.
- Owner-paid generation and payment infrastructure (P4-Q2).
- Reproducing or imitating any proprietary model, product or brand.
- Training and fine-tuning.
- Text-to-speech and music generation.
- Likeness and face-swap features.
- Reels & Shorts (parked).
- Desktop packaging.
- The four advanced video editing capabilities of Appendix B: an effects library, smart media search, keyframes and graphs, colour wheels and auto adjust. They are a deferred product direction for a future phase.

## 3. Local model evaluation

### 3.1 Criteria (scored in G0)

1. **Licences** (§3.3): code, weights, component models and runtime libraries, and commercial-use rights for outputs.
2. **Hardware compatibility:** a pinned PyTorch + CUDA build that supports the RTX 5070 Ti (Blackwell, sm_120) on Windows; or ONNX Runtime with CUDA, DirectML or Windows ML, for the light models only (P4-Q17); any custom CUDA kernels the model needs.
3. **Memory:** peak VRAM and RAM per resolution, length and setting tier, including low-memory modes (offload, quantised weights, tiling).
4. **Speed:** time per image, per second of video, and per upscale, on the reference machine.
5. **Quality:** a fixed prompt and input set, judged by the owner against written acceptance criteria. No paid tool is used for comparison.
6. **Disk and download size**, and whether the download is ungated (no account or token, P4-Q18).
7. **Runtime dependencies** and their advisories; the 14-day rule.
8. **Offline operation:** the model runs with no network access and sends no telemetry. Revision 6: the model and its runtime must also work inside the network-isolated worker of §4.5 (AppContainer, with CUDA); G0 records the result. Revision 7: without any added capability, without starting helper programs itself, and writing only to the per-job folders of §4.5.
9. **Maintenance:** an official repository, pinned revisions that stay available, and a mirroring plan if a repository disappears (hashes are kept, so a re-download can be verified).
10. **Hardware tiers:** which settings fit 8, 12 and 16 GB of VRAM, and which steps run on the CPU only (for example LaMa).

### 3.2 Candidates from the 2026-12-16 desk research (all *to verify*)

**Images.**
- FLUX.1 [schnell]: reported Apache-2.0. Excluded in Phase 4 while its official download is gated (P4-Q18, decided in revision 12).
- FLUX.2 [klein] 4B: reported Apache-2.0. Its 9B variant and FLUX.1/FLUX.2 [dev] (including FLUX.1 Fill [dev]) are reported non-commercial, so they are excluded.
- SDXL 1.0 and SDXL inpainting: CreativeML Open RAIL++-M; commercial use with use restrictions; needs owner sign-off (P4-Q15).
- SD 3.5: Community Licence, reported free only below US$1M revenue, so it is not a default.
- Text encoders and VAEs that these pipelines load (for example T5 or CLIP variants) are checked separately (§3.3).

**Video.**
- Wan 2.2 TI2V-5B: reported Apache-2.0. Reported VRAM needs range from 8 GB (quantised, offloaded) to 24 GB.
- A smaller Wan variant (e.g. 1.3B) as a lighter option, if its licence and quality pass.
- LTX-Video: licence differs by version, some reported free only below US$10M revenue, so it is not a default.
- CogVideoX: licence differs by size (to re-check).
- HunyuanVideo: territory exclusions reported, so it is excluded.

**Editing, restoration, upscaling and helpers.**
- LaMa: reported Apache-2.0, ONNX, works on CPU.
- A SAM-family segmentation model for click-to-select: licence to verify.
- GFPGAN: reported Apache-2.0 code; the weights and their helper models (face detection, parsing) are to be checked separately.
- CodeFormer: reported non-commercial, so it is excluded.
- Real-ESRGAN: reported BSD-3-Clause; already used by Phase 3 `ai_deblur`.
- RIFE frame interpolation: reported MIT; the weights are to be checked.
- A safety classifier for §5.7: to choose in G0.

**D2 (revised, revision 5):** local, free generation only. No paid provider is in scope.

### 3.3 Licence verification (required for every model, before the registry may list it)

**Free software is not the same as free weights.**
- **Free and open-source software:** code under an OSI-approved licence (for example MIT, BSD or Apache-2.0). It allows use, change and redistribution, including commercial use.
- **Open weights:** model files anyone can download. Their licence may be:
  - permissive (Apache-2.0, MIT);
  - open but with use restrictions (the OpenRAIL family);
  - non-commercial;
  - limited by revenue or territory.
  Open code does not make the weights open, and the reverse is also true.
- **Free of charge is not the same as free to use.** A model can cost nothing to download and still forbid commercial use.

**Each model gets a licence record.** A missing or unclear item blocks the model:
1. **Code licence:** the inference code we run or adapt (repository, licence file, commit).
2. **Weight licence:** the licence of the exact weight files at the pinned revision.
3. **Component models:** every other set of weights the pipeline loads (text encoders, VAEs, schedulers with weights, control models, face detectors, the safety classifier), each with its own licence at its pinned revision.
4. **Runtime libraries:** PyTorch, diffusers, transformers, accelerate and the others in `requirements-gen.lock.txt`, with their licences. Any copyleft licence is flagged for review.
5. **Commercial-use rights for outputs:** whether the owner may sell or ship outputs, and any revenue threshold, territory exclusion or attribution duty.
6. **Use restrictions passed on to users:** for example an OpenRAIL use policy. They are shown in the app's terms and in the Model Center.
7. **Download terms:** whether the files are gated, or need an account or token (P4-Q18).

**Default acceptance rule:**
- permissive code **and** permissive weights are acceptable after sign-off;
- OpenRAIL-family weights only with explicit owner sign-off (P4-Q15);
- non-commercial, revenue-limited or territory-limited weights are excluded.

The record keeps the official URL, the date read, the SHA-256 of the licence text as read, and a reviewer sign-off. Records live in the repository (for example `docs/licences/<model>.json`). A test makes sure every registry entry, and every component it loads, has a complete record. The registry refuses any model whose record is incomplete.

### 3.4 Sources consulted (third-party; G0 replaces each with the official page)

ltx.io/compare/open-weights-video-models (published by Lightricks); spheron.network/blog/ai-video-generation-gpu-guide; thecascadehub.com; techiehub.blog; localaimaster.com; en.wikipedia.org/wiki/Flux_(text-to-image_model); artificialguy.com/blog/flux-licensing-commercial-use; valuestreamai.com/free-models/flux-2-dev; topuseai.com. The cloud pricing sources used in revisions 1–4 are listed in Appendix A.4.

### 3.5 Building comparable functionality ourselves (revision 5)

The aim is to give users the same *kinds* of result that commercial tools offer, built from our own software and local models. We do not reproduce any proprietary model, and we do not claim identical quality. G0 measures each workflow, and the owner judges its quality against written criteria.

| Commercial capability (examples) | Our local approach | Building blocks | Honest limits |
|---|---|---|---|
| Text to image (cloud image APIs) | F1: prompt → local diffusion model; presets for common shapes (square, portrait, 16:9); seed and variations | FLUX or SDXL family, our worker, registry presets | Slower than cloud on one GPU; quality depends on the model chosen in G0 |
| Image to image, style change | F2: source + prompt + strength; optional structure guidance | Same family, image-to-image; a control model only if licence-clean | Less fine control than some commercial editors |
| Object and text removal, generative fill, canvas extension | F3c: click-to-select or brush, then remove (LaMa) or fill (inpainting), done in a crop and composited back at full resolution | Segmentation model, LaMa, inpainting pipeline, our compositing | Large or complex fills may need several tries (variations) |
| Photo and face restoration | F3b | GFPGAN-class model with face detection | Restoration invents detail, so it is labelled AI-restored |
| AI upscaling | F3d, tiled | Real-ESRGAN | May add detail that was not there, so it is labelled AI-enhanced |
| Text to video (e.g. Kling) | F4: prompt → short clip at the model's native length and resolution | Wan 2.2 TI2V-5B or a lighter approved model | Native clips are short (a few seconds, to verify); motion and coherence are below the best commercial tools |
| Image to video (e.g. Kling) | F5b: picture + prompt → short clip | Same model, image mode | As above |
| Longer generated videos | **Chaining:** generate clip 1; take its last frame as the image for clip 2 (image to video), and so on; join with FFmpeg crossfades; optional frame interpolation (RIFE) for smoothness and AI upscaling for size. One click: the user picks a length and the app plans the clips | Our job chain, F5b, FFmpeg, RIFE, Real-ESRGAN | Drift and loss of consistency grow with length. G0 sets the longest length that meets the quality bar, and the UI states it |
| Camera moves over still pictures | F5a motion effects (not AI) | FFmpeg | Not generative; never labelled AI |
| Conventional editing (cut, join, transitions, titles, audio) | Existing Phase 1–3 tools | FFmpeg and existing processing | — |

**How a workflow becomes "one click":**
- the app chooses the model and setting tier that fits the computer (§4.4);
- it plans tiles, crops or clip chains itself;
- it shows a time estimate before Generate;
- the progress reports the steps;
- the result lands in the project with its label.

## 4. Architecture and technical design

### 4.1 Overview

```text
Feature components (React)               Flask Studio API                    Worker lanes (one process)
TextToImagePanel, ImageToImagePanel,     generation_api.py                    heavy  (1 thread)  FFmpeg, Phase 3 work, F5a,
CleanupTools (in Image Studio),   ──►    permission gate and check (§5.3),──►                    video joins for chaining
VideoGenPanel, MotionEffectsPanel        registry validation and fit (§4.2),  light  (1 thread)  Phase 3 light work
  read options from the registry         atomic admission (§5.4)              gpu    (exactly 1) local worker (network-isolated, §4.5)
  ◄── Socket.IO job progress (existing)  generations rows (§4.6)              output collected, validated, committed
```

There is no remote lane, cloud adapter, key store or cost module. New code lives in `studio_api/generation/`:
- `registry.py`;
- `jobs.py`;
- `local_worker.py` (the child process);
- `handlers/` (one per local model family);
- `collect.py` (race-free output collection, §4.4);
- `admissions.py` (§5.4);
- `permissions.py` (§5.3);
- `generation_api.py`.

The model manager `studio_api/models.py` gains generation bundles (§4.4). The frontend gets `features/generation/`, with one component per feature.

### 4.2 Model registry, and the UI kept separate (D3)

**The registry (server-side, authoritative) holds:**
- the engine `id`, its `kind` and the supported features (F1 … F5b). **`kind` is `local` or `ffmpeg` only.** The set is closed: a test fails if any other kind is registered, and no code path reaches a network provider;
- **availability**, from real checks: generation runtime installed, bundle installed and verified, hardware fit (§4.4), permission granted;
- **model selection**: the approved model ids, revisions and setting tiers, and "Best for this computer" per feature. They are chosen by the owner in configuration, never by the browser;
- **parameter validation**: for each feature, the allowed sizes, durations, counts, strength, steps and seed range, per model and tier. Every request is validated here before a job is created (422 with a code). The browser's options are only a convenience;
- the licence record (§3.3) and measured resource needs (§3.1).

The registry exposes `GET /api/v2/generation/providers`, kept under that name for stability: for each feature, the available local engines with their allowed parameter ranges, and for unavailable ones the reason (§4.5).

**The UI does not generate itself from the registry.** Each feature has its own component, designed for its workflow:
- the text-to-image panel;
- the image-to-image panel with its source picker and strength slider;
- the cleanup brush and click-to-select inside the Image Studio;
- the video panel, with length and the chaining plan;
- the motion-effects panel.

Components read option lists and ranges from the endpoint, so a new local model for an existing feature needs no page change. A new feature, or a control that doesn't exist yet, gets a component of its own.

The local engine interface:
- `check()`: runtime, bundle and hashes;
- `fits(hardware, params)`: measured needs against the computer;
- `validate(params)`;
- `estimate_time(params, hardware)`;
- `build_request(params, inputs)`: the JSON the worker receives;
- `outputs_spec(params)`: kinds, sizes and counts that the parent enforces (§4.4).

**Extensibility without activation.** An external provider would need a new `kind`, which the closed-set test forbids. Adding one would need a separate owner decision, a new review, and the designs in Appendix A. Nothing in Phase 4 prepares or activates it.

### 4.3 Job lanes and lane-specific claiming (D4)

**Lane table** (replaces `LANES`). A job type declares its lane, which is one of these three:

| Lane | Threads | CPU budget | Time limit | Claims |
|---|---|---|---|---|
| `heavy` | 1 (unchanged) | `HEAVY_THREADS` (unchanged) | `AIKINZ_HEAVY_MAX_RUNTIME_S` (unchanged) | every queued type **not registered to light or gpu**, including unregistered types (unchanged meaning) |
| `light` | 1 (unchanged) | `LIGHT_THREADS` (unchanged) | unchanged | only light types (unchanged) |
| `gpu` | **exactly 1, not configurable** | small (the worker mostly waits on the GPU; G0 sets it) | `AIKINZ_GPU_MAX_RUNTIME_S` | only gpu types |

The `remote` lane of revisions 2–4 is removed with the cloud providers (Appendix A.4). The lane table could take another lane later, through a separate decision.

**Claiming:**
- `Worker.claim(lane)` becomes explicit per lane:
  - `light` and `gpu` call `claim_next(include_types=types_of(lane))`; an empty list claims nothing;
  - `heavy` calls `claim_next(exclude_types=types_of("light") ∪ types_of("gpu"))`.
- With no gpu types registered, this is **exactly today's query**, so Phase 3 behaviour is unchanged by construction.
- Unknown types keep going to the heavy lane and failing cleanly, as `test_runner_lanes.py` expects.
- `claim_next` itself, its fairness order and its atomic `UPDATE … RETURNING` are not changed.

**Threads:**
- `Worker.start` starts the heavy, light and gpu threads once each;
- all share the one instance lock, stop signal and wake signal;
- a wake signal goes to every lane, as now.

**Termination per lane:**
- The watchdog uses the lane's own time limit.
- `procs.kill_job` already works per job, so cancelling a GPU job kills only its worker process.
- The GPU lane's single thread guarantees that at most one model process holds VRAM.

**Tests (G1, written first):**
1. Every Phase 3 test in `test_runner_lanes.py` passes unchanged.
2. With heavy, light, gpu and unknown types all queued, each lane claims only its own; heavy claims heavy and unknown.
3. With 3 gpu jobs queued, at most one is ever in `validating`/`scheduled`/`processing` (a concurrent claim test using threads and a barrier).
4. A long gpu job never delays a heavy or light job (starvation test with blocking fake handlers).
5. Each lane's time limit and CPU budget apply to its own jobs.
6. Owner fairness is preserved within each lane.
7. `register_job_type` refuses unknown lanes, including `remote`.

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
        - Revision 6: the worker runs in an AppContainer for network isolation (§4.5). The job tmp folder's ACL then also grants the AppContainer's SID read and write access, and the runtime and bundle folders grant it read access only. Revision 7: the worker's temporary files and caches live in subfolders of the job tmp folder, and the AppContainer's own storage folder is emptied before and after every job (§4.5 "Writable locations"). A side effect is that the worker can no longer read the user's other files; this is an extra layer for output safety, not relied on — layers 1–3 still apply.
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

**Never asking the user to shrink their media (revision 5, principle 2).** Models have native input sizes, but the user is never asked to make their media smaller:
- **Images larger than a model's working size** are processed by the parent and worker on copies:
  - upscaling and restoration run in overlapping tiles and are blended back together;
  - inpainting, removal and fill process a crop around the masked area at the model's working size, then composite the result back into a full-resolution copy, so the rest of the picture is untouched pixel for pixel;
  - image-to-image works on an internally resized copy and states the output size it will produce.
- **Video inputs** (a still taken from a clip for image to video) are extracted into the job folder. The source clip is never cut.
- Where a model's output is shorter or smaller than a user might expect (for example a few seconds of generated video), the UI states the model's real limits before Generate. Longer results are built automatically by the methods in §3.5, not by asking the user to do anything.

**Hardware fit and one-click model choice (revision 5).**
- Each model's registry entry records its measured peak VRAM and RAM per setting tier, from G0, and its minimum.
- Before a job, the registry compares that with the computer (free VRAM read through the worker's runtime check, RAM, disk).
- "Best for this computer" is the default choice: the highest-quality approved model and setting that fits.
- If nothing fits, the feature shows as unavailable with the reason (§4.5).
- Low-memory modes (CPU offload, quantised weights, tiling) are separate approved settings with their own measurements and licence checks, never silent switches.

**Downloads:**
- generation bundles join the model manager (pinned revision, SHA-256 per file);
- weights come only from allow-listed public hosts (for example Hugging Face and the model's official GitHub releases), **free of charge and without an account token**. Models that are gated behind an account or token are recorded in G0, and are not used in Phase 4 (P4-Q18);
- they are **owner-only** (§5.3);
- they run in the separate download helper, never in a generation worker (revision 6, §4.5);
- each bundle records its own size cap, under a global evaluation ceiling of 40 GB (P4-Q8);
- disk safeguards are in §5.4.

### 4.5 Availability, failure handling and no paid fallback (revision 5)

**There is nothing paid to fall back to.** The registry holds only `local` and `ffmpeg` engines (§4.2), and Phase 4 contains no client for any external AI service. On top of that, the behaviour in each situation is explicit:

| Situation | What the user sees | What never happens |
|---|---|---|
| Generation runtime not installed | The feature shows "Not set up on this computer". The owner sees *Set up* with the download size; others see "Ask the owner to set this up" | No network service is used instead |
| Model not installed | "Model not installed". The owner sees *Install* with size, licence summary and disk check; others see "Ask the owner" | No automatic download, and no other provider |
| Hardware does not fit | "Needs about X GB of GPU memory; this computer has Y". If an approved lighter model or tier fits, it is offered as a choice, with its quality and speed notes | No silent switch to another model, and no paid service |
| No suitable GPU at all | GPU features show as unavailable with the reason. CPU-capable features (for example LaMa removal) stay available if they pass their gates (P4-Q17) | — |
| A job fails (out of memory, crash, timeout) | A plain message. *Try again* repeats the same request; *Try a lighter setting* or *Try <approved model>* are offered only where they exist, each as an explicit click | No automatic retry, and no automatic switch of model or provider |
| A model fails its hash or licence check | The model is blocked, with the reason, until the owner re-installs it or the record is completed | — |
| Network isolation cannot be confirmed (revision 6) | "Unavailable: network isolation could not be confirmed on this computer", with the reason | No job starts, and there is no unisolated mode |
| The GPU cannot be used inside the isolated worker (revision 7) | "Unavailable: the graphics card could not be used inside the isolated worker", with the reason | No job starts; no capability is added and the firewall mode is not adopted automatically |

**Tests (availability and fallback):**
- every row of the table above, including the network-isolation and GPU-isolation rows;
- a test that no code path selects another engine without an explicit user choice;
- the closed registry-kind test;
- a scan that the generation package imports no HTTP client (the downloader is the one exception, and it lives in the download helper, outside the worker).

#### Network isolation of the generation worker (revision 6)

**Why settings are not enough.** `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1` and removing proxy settings only stop libraries that read them. Any other library, native extension, `ctypes` call or child process could still open a connection. An in-process socket guard is just as easy to bypass, and in revision 5 it ran only in a test. Revision 6 therefore relies on the operating system to refuse the worker's connections. The settings stay as a first layer; they are not the enforcement.

**Windows mechanisms evaluated** (Windows 11 Home on the reference machine; every row is *to verify* in G0):

| Mechanism | What enforces it | Admin rights | Child processes | Loopback | Brokered operations (DNS, BITS, WMI, Task Scheduler, COM) | GPU / CUDA | Verdict |
|---|---|---|---|---|---|---|---|
| `HF_HUB_OFFLINE`, `TRANSFORMERS_OFFLINE`, no proxy | The libraries themselves, if they cooperate | No | Inherit the settings only | Not affected | Not affected | No effect | **Kept as a first layer only**; not enforcement |
| In-process socket guard (replacing Python's `socket`) | Python code inside the worker | No | Not covered | Not covered | Not covered | No effect | **Unit-test aid only**: `ctypes`, native code and child processes bypass it |
| Low integrity level (restricted token) | Mandatory integrity control | No | Inherited | — | Some services refuse low-integrity callers; not a network control | Works | **Rejected for networking:** it limits writes, not sockets |
| **AppContainer with no capabilities** (no `internetClient`, `internetClientServer` or `privateNetworkClientServer`) | The Windows Filtering Platform, for every socket of the process; object access checks for services | **No**: `CreateAppContainerProfile` and `CreateProcessW` with `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`, through `ctypes` | **Refused** by `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` (revision 7); the Job Object only tracks and counts | **Blocked** (no loopback exemption is ever registered) | Expected to be refused unless a service grants application packages access; each path, DNS in particular, verified in G0 (X34) | **Unknown:** device access is restricted by default; CUDA must be proven in G0 without adding capabilities (X31, X33) | **Proposed mechanism** (D7) |
| Windows Firewall outbound block rule for the runtime's own interpreter | The Windows Filtering Platform, by program path | **Yes, once**, at owner-started setup (a UAC prompt) | The child-process policy applies as above; the rule itself covers only that path | **Not filtered** (X32) | **Not covered:** the services act under their own identity, and the worker would have the owner's full token (X34) | Works | **Not proposed** (revision 7): a weaker, different mode; only after a separate owner decision and review |
| Separate Windows account plus firewall rules | Account and firewall | Yes | Covered | Not filtered | Partly | Works | Rejected: a second account and password to manage on a home computer, for no gain over AppContainer |
| Windows Sandbox or a Hyper-V VM | Virtualisation | Yes | Covered | Covered | Covered | **No CUDA**; not available on Windows 11 Home | Rejected |
| WSL2 | A Linux VM with its own network | Yes (install) | Covered | — | — | CUDA works, but networking is on by default and a second OS would need its own isolation | Rejected: adds a second system to secure |

**The proposed design (D7, awaiting review; corrected in revision 7).**
1. **Dedicated runtime interpreter.** The generation runtime (D5) is a full, separate Python installation of its own, not a `venv`. A Windows `venv` `python.exe` is a small launcher that starts the base interpreter as another process, so neither an AppContainer grant nor a firewall rule could rely on its path, and the launcher would itself need to create a child process, which point 3 forbids. The runtime folder is used only by the worker.
2. **AppContainer launch.** The parent creates one AppContainer profile for AI Kinz generation with **no capabilities**. It grants that profile's SID read and execute access on the runtime folder, read access on each verified bundle folder, and read and write access only on the job's tmp folder (§4.4 layer 4); the container's own storage folder is handled as in "Writable locations". The parent starts the worker with `CreateProcessW`, `EXTENDED_STARTUPINFO_PRESENT` and `CREATE_SUSPENDED`, with an attribute list holding three attributes: `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` (the AppContainer SID and no capabilities), `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` (point 3), from revision 8 `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` (point 7) and, from revision 9, `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` naming a suspended handle-donor process (point 8). It assigns the suspended process to the per-job Job Object (§4.4 item 3, layer 1) and resumes it only after the checks below pass. The parent builds the worker's environment block from nothing ("Writable locations"); nothing is inherited from the server's environment. The worker talks to the parent only through the inherited stdin, stdout and stderr pipes (§4.4: the request on stdin, the result message on stdout, capped log lines on stderr), so it needs no socket, loopback included. Point 7 restricts inheritance to exactly those three handles.
3. **No child processes (corrected in revision 7).** Revision 6 said that a Job Object process limit of 1 stops the worker starting other programs, and that the limit could be raised "only for a named executable". That was wrong. `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` counts the processes alive at once in the job. It is not a list of allowed programs: raising it would let the worker start any program. Revision 7 separates prevention from tracking:
   - **Prevention:** `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` with `PROCESS_CREATION_CHILD_PROCESS_RESTRICTED` makes Windows refuse every process creation by the worker: `CreateProcess` through any API, `subprocess`, `os.system`, and starting a program through `ShellExecute`. The policy is set when the process is created, and the worker cannot remove it. It needs Windows 10 version 1709 or later (A15); on older Windows, isolation counts as not confirmed.
   - **Tracking, counting and termination:** the per-job Job Object stays, without `JOB_OBJECT_LIMIT_BREAKAWAY_OK`. It sets `JOB_OBJECT_LIMIT_ACTIVE_PROCESS` to the number of processes the parent itself starts for the job (normally 1), as a second, count-only limit. The parent lists the job's processes for the checks below, and ends them all with `TerminateJobObject` (§4.4 layer 1). The plan no longer claims that the limit selects which program may run.
   - **Process creation through Windows services** (WMI `Win32_Process.Create`, Task Scheduler, COM out-of-process servers, opening a URL through the shell) would start a process outside both the policy and the job. Such requests are refused by the AppContainer's access checks, not by the policy, and the hostile tests below prove each one (X34).
   - **A helper program, if G0 proves one is needed** (for example a compiler for just-in-time kernels; none is expected for the planned models, and `torch.compile` is not used). The worker never starts it. Either the helper is avoided (prebuilt kernels or another setting), or the trusted parent starts that exact helper itself: from a verified path, with its SHA-256 checked before launch, in the same AppContainer, with the same child-process policy, inside the same per-job Job Object, and with the job's count limit raised by one for that launch only. Each such helper is recorded in G0 and comes back for review before it is used.
4. **Firewall mode: not proposed.** Revision 6 named a firewall rule as the fallback. Revision 7 describes it as the weaker, different mode it is ("Firewall mode is not network isolation" below). It is not adopted by D7.
5. **Settings as a first layer.** The offline settings and the removal of proxy variables stay, and the worker loads models only from the verified bundle folder.
6. **GPU access without added capabilities (revision 7):** "GPU access inside the AppContainer" below.
7. **Only the pipe handles are inherited (revision 8):** "Handle inheritance" below.
8. **The server never holds an inheritable worker handle (revision 9):** "Launching through a handle donor" below.

**Handle inheritance (revision 8).** Without a handle list, `CreateProcessW` with `bInheritHandles` TRUE gives the new process every inheritable handle the parent has open at that moment, from any thread. The worker must receive only its three pipe ends.
- **The pipes.** For each of stdin, stdout and stderr, the parent creates an anonymous pipe with `CreatePipe`, with a `SECURITY_ATTRIBUTES` whose `bInheritHandle` is FALSE, so neither end starts inheritable. No end is ever made inheritable inside the Studio server (revision 9; in revision 8 the worker's end was made inheritable during the launch, which is the race of X37). The worker's ends become inheritable only as copies inside the handle donor ("Launching through a handle donor" below). No pipe has a name, so no other process can connect to it.
- **The launch step, following Microsoft's documented requirements (revised in revision 9):**
  1. Create the three pipes as above, none of their ends inheritable.
  2. Start the handle donor inside the process-wide Job Object (revised in revision 10): `CreateProcessW` on the runtime interpreter's full path with `bInheritHandles` FALSE (so the donor inherits nothing from the server), the flags `EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | DETACHED_PROCESS | CREATE_UNICODE_ENVIRONMENT`, an empty environment block, and a separate one-entry attribute list holding `PROC_THREAD_ATTRIBUTE_JOB_LIST` with `procs`' existing process-wide Job Object ("Job Objects" below). The donor is therefore in that job from the moment it exists, before it holds anything. The server then confirms the membership with `IsProcessInJob`. If the process-wide job is unavailable, the attribute is refused or the check fails, the donor is ended and the launch fails closed ("Launch failures" below). If G0 shows that the job-list attribute cannot be used here, the fallback is `AssignProcessToJobObject` on the suspended donor immediately after creation and before any transfer; the gap it leaves is recorded in X38 and comes back for review. The donor is never resumed.
  3. Only after the donor's membership is confirmed, for each of the worker's three pipe ends, call `DuplicateHandle` from the server into the donor with `bInheritHandle` TRUE and `DUPLICATE_SAME_ACCESS | DUPLICATE_CLOSE_SOURCE`. The copies are inheritable only in the donor's handle table, and the server's own copy of each worker end is closed by the same call. The launcher records the three handle values in the donor. Ownership of each handle, on success and on failure, follows "Launch failures" below (revisions 10 and 11).
  4. Call `InitializeProcThreadAttributeList` once with a null list to get the size, allocate that size, and call it again with a count of 4.
  5. Call `UpdateProcThreadAttribute` four times: `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` (the donor's process handle), `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` (a `SECURITY_CAPABILITIES` with the AppContainer SID and a capability count of 0), `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` (a `DWORD` holding `PROCESS_CREATION_CHILD_PROCESS_RESTRICTED`), and `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` (an array of exactly the three handle values recorded in the donor). Each handle in the list must be inheritable in the donor, must appear only once, and must not be a pseudo-handle; the launcher refuses a list that breaks any of these rules.
  6. Fill a `STARTUPINFOEXW`: `StartupInfo.cb = sizeof(STARTUPINFOEXW)`, `dwFlags = STARTF_USESTDHANDLES`, `hStdInput`, `hStdOutput` and `hStdError` set to the three listed values (an inherited handle keeps its value in the new process), and `lpAttributeList` set to the list.
  7. The server calls `CreateProcessW` itself, with the runtime interpreter's full path as `lpApplicationName` (no search of the path), `bInheritHandles` TRUE (Microsoft requires it for the handle list, and the list restricts it; with the parent-process attribute, the handles come from the donor), the flags `EXTENDED_STARTUPINFO_PRESENT | CREATE_SUSPENDED | CREATE_UNICODE_ENVIRONMENT | DETACHED_PROCESS`, the parent-built environment block and the job's tmp folder as the current directory. `DETACHED_PROCESS` gives the worker no console, so no console handles or console host are involved; G0 confirms that Python runs correctly this way with piped standard handles.
  8. Straight after the call (revised in revision 10): if it failed, follow "Launch failures". If it succeeded, the worker exists, suspended. The server confirms with `IsProcessInJob` that the worker inherited the process-wide job membership from the donor. (Microsoft documents that the parent-process attribute supplies the Job Object, among other attributes.) It then assigns the worker to its per-job Job Object with `AssignProcessToJobObject`, which nests the per-job job inside the process-wide one, and confirms the membership with `IsProcessInJob`. If any of these steps fails, the worker is terminated with `TerminateProcess` before it ever runs, and the launch fails closed.
  9. Then the server ends the donor with `TerminateProcess`, waits for it to exit, closes its handles to it and calls `DeleteProcThreadAttributeList` on both lists. Ending the donor closes its copies of the pipe ends, so the worker now holds the only copies of its three ends. Each list, and the arrays it points to, stays allocated until its `CreateProcessW` has returned.
  10. The server keeps the worker's process and thread handles from `PROCESS_INFORMATION` to itself, runs the per-job checks ("Checked before every job") and only then resumes the worker. The worker never receives a handle to either job. The server never calls `DuplicateHandle` into the worker.
- **Nothing else can be inherited.** The handle list means that only the three pipe ends are inherited, even if another thread has an inheritable handle open at that moment. The worker receives no handle to the Studio server process or its threads, a Job Object, a token, another process, a file or any other IPC object. As a second layer:
  - Python creates its files, sockets and pipes non-inheritable by default (PEP 446), and the generation code never makes a handle inheritable in the server process (revision 9);
  - the worker's pipe ends are inheritable only in the handle donor, which runs no code, so no launch from any thread of the server can pick them up ("Launching through a handle donor", X37);
  - the static scan of revision 8 stays as hygiene: it fails on `os.system`, `os.popen`, `os.spawn*`, or `subprocess` with `close_fds=False` in the server code. It is not relied on (revision 9): native code can start processes that no source scan sees.
- **Opening other processes.** The worker's AppContainer token is not in the default access list of the Studio server's process and thread objects, or of the owner's other processes, so attempts to open them are refused by Windows' access check. The parent never adds the container's SID to the access list of any process, thread, token or Job Object, the handle donor included. The hostile tests below prove the refusals.
- **No weakening.** The AppContainer, its zero capabilities and the child-process policy stay exactly as defined. If G0 found that inherited anonymous pipes did not work inside the AppContainer, the fix would not add a capability or grant all application packages access. A named pipe whose access list allows only the AI Kinz container SID, with one instance and a random name, would be the alternative, and it would come back for review.

**Launching through a handle donor (revision 9).** The handle list of revision 8 limits what the worker inherits. It does nothing for the opposite direction: a handle list can only name handles that are inheritable, and while the worker's pipe ends were inheritable in the Studio server, any other `CreateProcessW` in the server with `bInheritHandles` TRUE and no handle list of its own would hand them to its new process (X37). That process could then read the worker's requests, write forged results, or keep a pipe open so the server never sees the worker finish. Microsoft's Raymond Chen describes this race, and the helper-process remedy, in The Old New Thing ("Why do people take a lock around CreateProcess calls?", 2020-03-06, and the 2026-05-11 article on controlling handle inheritance).
- **Approaches compared:**
  - **A. Handle donor with the parent-process attribute (proposed).** As in the launch step above: a dedicated process holds the inheritable copies, and the server creates the worker with `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` naming it. Raymond Chen's version keeps one running helper that serves every launch. The plan keeps the donor suspended and uses it for one launch only: a donor that never runs cannot start a process, open a file or receive anything, and ending it removes its copies. The server holds no inheritable worker handle at any moment, so the race is removed rather than guarded, whatever other code in the server does.
  - **B. A separate launch-broker process (fallback).** A small, single-threaded broker, started by the server with an explicit handle list, would create the pipes and the worker itself. It would have to return the server's pipe ends, the worker's process handle and the job assignment to the server by duplicating handles into the server, so it needs a handle to the server with `PROCESS_DUP_HANDLE`; that is more code, a long-lived extra process and a second launch path to review. It is the fallback if G0 shows approach A cannot work (A18), and it would come back for review first.
  - **C. Keep the inheritable moment in the server, guarded by an inventory and a lock (rejected).** A lock and a source inventory cover only code that the inventory can see and that takes the lock. Native libraries loaded into the server (the speech-recognition and imaging stacks, GPU drivers, shell or COM helpers) could call `CreateProcessW` directly, and no source scan proves that they never do.
- **What the donor changes and what it does not:**
  - **AppContainer, zero capabilities, child-process policy:** unchanged. Both attributes are in the server's attribute list, and the worker's token is built from the `SECURITY_CAPABILITIES` attribute. With the parent-process attribute, Windows takes the base token from the donor, which is a plain copy of the server's own token, so this is the same as in revision 8. The token checks before resume prove the result on every job.
  - **Job Objects (revised in revision 10):** membership is established explicitly and checked, never assumed from being the server's child. Read from the code at `1b09627`: `procs` creates the process-wide Job Object lazily with `KILL_ON_JOB_CLOSE`, holds its only handle (not inheritable), and assigns each Phase 3 child to it after `Popen`; the Studio server itself is not a member. So the donor is created inside that job (launch step 2). The worker inherits the membership from the donor, and the server checks it (step 8). The worker is then put in its per-job job, nested inside the process-wide one, as §4.4 requires. The nesting is compatible: the process-wide job sets only `KILL_ON_JOB_CLOSE`, with no breakaway, no process-count limit and no other limit, and the per-job job adds only its own limits and holds only the worker. The server creates the worker and holds its process handle, so it ends it with `TerminateJobObject` exactly as before.
  - **Phase 3 process management is unchanged:** Phase 3 children are still assigned to the process-wide job by `procs` exactly as today, and never to a per-job generation job. The only new `procs` code is a read-only accessor that returns the existing process-wide job handle, creating it lazily as today (§5.6). If the process-wide job is unavailable, Phase 3 carries on as today (`procs` logs that job processes will not end with the server), but generation is unavailable: no donor or worker is started without it.
  - **Exactly three handles:** the donor is created with `bInheritHandles` FALSE and never runs, so it holds no handles except the three copies, and the handle list names only those.
  - **No other parent or application handles:** the worker inherits nothing from the server. It receives no handle to the donor. The donor is terminated before the worker is resumed, so there is no live parent process for the worker to reach; the worker's recorded parent process id is the donor's, and nothing in the plan relies on it.
  - **Other details:** with the parent-process attribute, Windows takes the device map, processor affinity, priority and quotas from the donor; these are the server's own values, as the donor is its plain child. The debug port still comes from the server. Each launch has its own donor, so two launches never share one.
- **Process-launch inventory at `1b09627` (secondary evidence, not relied on).** Read from the code; every call uses Python's `subprocess`, with the default `close_fds=True`, which on Windows passes a handle list of only the child's own standard handles (CPython 3.7 and later):
  - `studio_api/jobs/procs.py` lines 166, 228 and 345 (`Popen` for FFmpeg and the other Phase 3 tools);
  - `processors.py` lines 353 and 462 (`Popen`);
  - `studio_api/capabilities.py` line 43, `studio_api/media_validation.py` line 90, `studio_api/serving.py` line 82 (`git describe`), `studio_api/video/render.py` lines 122 and 148, and `studio_api/video/stabilize.py` line 49 (`run`);
  - `generator.py` lines 71, 796 and 823, the old code kept for reference (D1);
  - the `tools/` scripts run as separate programs, never inside the server.
  There is no `os.system`, `os.popen`, `os.spawn*`, `os.startfile`, `multiprocessing` or `close_fds=False` in the server code, and no direct `CreateProcess` call through `ctypes`. The inventory and the static scan show only that the Python code is clean; native code is not covered, which is why the design does not depend on them.
- **If the Studio server dies during a launch (revision 10, X38).** When the server process ends for any reason (a crash, `TerminateProcess`, a closed console), Windows closes its only handle to the process-wide job, and `KILL_ON_JOB_CLOSE` ends every process in that job, nested jobs included. The donor is in the job from its creation, and the worker from its creation through inheritance, so neither can outlive the server at any point of the launch: after the donor is created, after any transfer, after the worker is created but before the donor is ended, or after the donor is ended but before the resume. The server's pipe ends close with the server, the donor's copies with the donor and the worker's ends with the worker, so no pipe endpoint survives. Restart recovery (unchanged) marks the job interrupted.
- **Launch failures, and handle ownership with `DUPLICATE_CLOSE_SOURCE` (revisions 10 and 11, X39).** Microsoft documents that `DUPLICATE_CLOSE_SOURCE` closes the source handle whatever `DuplicateHandle` returns. That guarantee applies only once the native API has been entered; it says nothing about an exception in the Python wrapper before that. The launcher therefore keeps an explicit owner for each of the three worker ends, with a defined call boundary (revision 11):
  - **the call boundary.** Each transfer is a single `ctypes` call to `DuplicateHandle`, declared with `argtypes`, `restype`, `use_last_error` and an `errcheck` hook, made on the generation runner's thread (never the main thread, so an asynchronous `KeyboardInterrupt` cannot arrive there; nothing in the server uses `PyThreadState_SetAsyncExc`). Each end is in one of three states in the launcher's ownership record:
    - **owned, before native dispatch.** All preparation happens in this state: checking the value, taking the donor's process handle, and building every argument in advance as an object of exactly its declared `ctypes` type. An exception at any point here (a wrapper error, a conversion error, an injected fault) means the native API was not entered. The source is still the server's, and cleanup closes it exactly once;
    - **dispatching.** Set immediately before the foreign-function call statement, with no other code in between. Because the arguments are already of their declared types, `ctypes` has no conversion left that can fail at that point (A20);
    - **consumed, once native dispatch has begun.** `ctypes` runs the `errcheck` hook only after the native function has returned, and the hook's first action, before it looks at the result, is to mark the end consumed. From then on the launcher never calls `CloseHandle` on that value, whether the call succeeded or failed: the number may by then belong to an unrelated handle opened by another thread, and closing it would break that code. An exception raised after that point (in the hook, in result handling or later) keeps the consumed state and never leads to a second close;
    - **an exception whose side of the boundary is unknown.** If an exception leaves the call statement while the end is still marked dispatching, it cannot be shown whether the native API was entered. The end is then treated as consumed and never closed; the launch fails, generation is marked unavailable until the server restarts, and the event is logged. A possible leak of one non-inheritable handle inside the server, with no worker started, is the fail-closed outcome; a possible double close is never accepted. G0 checks that this state cannot be reached with arguments built in advance (A20);
  - on success, the copy in the donor is owned by the donor and is released only by ending the donor. On a native failure, nothing is recorded; the source object has already been closed by the call;
  - after any failure (a transfer, including one after earlier transfers succeeded; building an attribute list; either `CreateProcessW`; a membership check; the per-job assignment; ending the donor): a created worker is terminated before it ever resumes; the donor is terminated and waited for, which releases every transferred copy; the worker ends still in the owned state (never dispatched) are each closed exactly once, and no end in the dispatching or consumed state is ever closed; the server's own three ends are closed; the donor's and worker's process and thread handles are closed; and each attribute list that was initialised is deleted. The job fails with a launch error under the existing failure rules ("Availability, failure handling and no paid fallback");
  - if the cleanup itself fails (for example the donor does not exit within its timeout), generation is marked unavailable until the server restarts, and the failure is logged. No worker resumes after any transfer or cleanup failure.
- **Where the donor could fail, and what happens:** if G0 finds that the parent-process attribute does not combine with the other three, that a suspended donor cannot serve as the parent, or that the worker's token, policy or job differ from the revision 8 result in any way (A18), or that the job membership and nesting of revision 10 cannot be established and verified (A19), generation stays unavailable and approach B comes back for review. The server never falls back to making a handle inheritable in its own process.

**GPU access inside the AppContainer (revision 7).** An AppContainer cannot open most devices, files and registry keys by default, so whether CUDA works inside one is the main open question of D7 (X31, X33). G0 checks each step on the RTX 5070 Ti, inside the container and, for comparison, outside it:
1. **Driver loading:** `nvcuda.dll` and the NVIDIA driver's user-mode files load from the driver store, and `cuInit` succeeds.
2. **Device access:** `cuDeviceGetCount` finds the card with its name, compute capability 12.0 and total memory, and a CUDA context is created. G0 records which device interfaces the driver opens (the Windows graphics kernel, NVIDIA's own device, or both) and whether the container may open them.
3. **CUDA runtime and libraries:** the CUDA runtime, cuBLAS and cuDNN of the pinned torch build load and run a small matrix operation.
4. **VRAM allocation and release:** allocate most of the free VRAM in steps, free it, and allocate again. After the worker exits, the parent confirms with `nvidia-smi`, run outside the container, that the memory has returned.
5. **Real inference:** one fixed-seed generation with a §3.2 candidate. Its output is compared with the same run outside the container (identical, or within a recorded tolerance where kernels are not deterministic), and its time and peak VRAM are recorded.
6. **Exact permissions needed:** every access the container is refused during steps 1–5 is recorded: the file, registry key or device, the access requested and the error. Process Monitor may be used for this if the owner approves it as a G0 install.

Rules for the result:
- **No capabilities are added.** Network capabilities (`internetClient`, `internetClientServer`, `privateNetworkClientServer`) are never granted, for any reason. No other capability, a device capability included, is granted in Phase 4 without a separate review.
- **Only the narrowest grants.** A read, or read-and-execute, grant to the AI Kinz AppContainer SID on the specific files or keys found in step 6. Never a grant to all application packages, and never write access to a system location. Each grant is listed in the G0 report with its reason and is part of the D7 review. A grant on a location AI Kinz does not own (such as the driver store or a system registry key) changes the computer, so it is not made without that review.
- **If CUDA cannot work safely inside the AppContainer**, or only with broader access than the above, generation stays unavailable (the new availability row) until a separately reviewed isolation design is approved. The firewall mode is not adopted automatically.

**Firewall mode is not network isolation (revision 7).** The revision 6 fallback is a different and weaker control, and the plan now describes it that way.
- **What it would be:** an outbound block rule in Windows Defender Firewall on the runtime interpreter's exact path, created once by the owner at setup through an elevated helper. The worker would run with the owner's normal token, plus the child-process policy and the per-job Job Object.
- **What it does not cover:**
  - **Loopback:** the rule does not filter connections to `127.0.0.1` or other local addresses, so the worker could reach any service on this computer (X32).
  - **Brokered operations:** Windows services act for a process under their own identity, so a rule on the interpreter's path does not apply to them. A DNS lookup goes through the DNS Client service, so the query, and any data hidden in the name being looked up, can leave the computer while the interpreter itself is blocked. BITS transfers, WMI, Task Scheduler and COM servers that fetch URLs behave the same way. With the owner's full token, the worker could use all of them (X34).
  - **Replaced firewall:** a third-party firewall that replaces Windows Defender Firewall may ignore the rule.
- **How it would be labelled:** never "network-isolated" or "offline". If it were ever adopted, the product would say "Direct outbound connections blocked by a firewall rule (verified <date and time>); local connections and Windows services are not covered".
- **Decision:** not proposed. It could be considered only if G0 shows that CUDA cannot run in an AppContainer, and then only as a **separate owner decision after an independent review**, supported by G0 evidence for loopback, DNS and every brokered path. If its actual restrictions cannot be verified, generation stays unavailable.

**Writable locations (revision 7).** The worker may write only where it must, and nothing it writes outlives the job unless the parent controls it.
- **Per-job folders.** The parent creates two subfolders in the job tmp folder (§4.4): `tmp` for temporary files and `cache` for library caches. Outputs stay at the top level of the job tmp folder; a result message that names anything inside `tmp` or `cache` is refused. Everything is discarded with the job tmp folder after collection, and the start-up sweep removes anything left by a crash.
- **Environment block, built by the parent from nothing:**
  - `TEMP` and `TMP` point to `<job>\tmp`;
  - `PYTHONDONTWRITEBYTECODE=1` and `PYTHONNOUSERSITE=1`. The runtime's `.pyc` files are written by the hash-locked installation at setup, so the runtime folder stays read-only;
  - `HF_HOME`, `HF_HUB_CACHE`, `TORCH_HOME`, `XDG_CACHE_HOME` and `MPLCONFIGDIR` point to folders under `<job>\cache`. Models are still loaded only from the verified bundle folders, by path;
  - `TORCH_EXTENSIONS_DIR` and `TRITON_CACHE_DIR` also point under `<job>\cache`. Building an extension or kernel needs a compiler, which the child-process policy refuses, so a bundle that needs one fails G0;
  - `CUDA_CACHE_PATH` points to `<job>\cache\cuda`, with `CUDA_CACHE_MAXSIZE` set. G0 measures whether the pinned build needs just-in-time compilation for compute capability 12.0 at all;
  - `USERPROFILE`, `APPDATA` and `LOCALAPPDATA` point to `<job>\cache\profile`, never to the owner's real folders. G0 records any library that finds the real folders another way (for example a known-folder call) and confirms that the container cannot write there;
  - the offline settings of point 5, and no proxy variables.
- **The AppContainer's own storage.** Windows gives every AppContainer profile a writable folder (under `%LOCALAPPDATA%\Packages\<profile name>\AC`) and a registry key. One job could use them to leave something for the next. The parent empties both before and after every job, and a job does not start if they cannot be emptied.
- **A shared CUDA cache, only if G0 justifies it.** If G0 shows that just-in-time compilation makes every job much slower, the alternative is a cache that the parent fills at setup in a dedicated warm-up job and then makes read-only to the container, with its own size limit and a Clear action in the Model Center. That would be a G0 finding for review; the default is the per-job cache.
- **Size and cleanup.** The job tmp folder counts against a per-job disk limit (§5.4). NTFS has no per-folder quota, so this is a monitored limit: the parent measures the folder with every heartbeat (§4.4 item 4) and ends the job if it is over the limit or if the free-space reserve would be broken. Everything is deleted after collection.
- **Test:** a hostile worker tries to create a file in the owner's profile, Documents, `AppData\Local`, `AppData\LocalLow`, the owner's own `%TEMP%`, `C:\ProgramData`, `C:\Users\Public`, `C:\Windows\Temp`, the media library, the app's data folder, and the runtime and bundle folders. Every attempt is refused. Only the job folders and the container's own storage accept writes.

**Checked before every job, failing safe.** The parent starts generation only when every check passes. Otherwise the job does not start, and the feature shows "Unavailable: network isolation could not be confirmed on this computer" with the reason in the job log.
- **On the suspended worker:**
  - the launch used the three-entry handle list taken from the handle donor, and the donor has exited before the resume (the launcher records both; revision 9); the donor and the worker were confirmed in the process-wide job, and the worker in its per-job job (revision 10); and the worker's handle count from `GetProcessHandleCount` matches the baseline G0 records for a suspended worker, if G0 finds that count stable;
  - the process token (`GetTokenInformation`): `TokenIsAppContainer` is 1, the AppContainer SID is the expected one, and `TokenCapabilities` is empty;
  - the child-process policy is in force, read back with `GetProcessMitigationPolicy` (`ProcessChildProcessPolicy`) if Windows allows reading it for another process (A15); otherwise the self-test below is the only evidence for it;
  - the process is in the per-job Job Object, and the job's process list contains only processes the parent started;
  - the AppContainer's storage was emptied, and the job folders and the environment block are as defined above.
- **Firewall mode** (only if it is ever separately approved): the rule exists, is enabled, is outbound, blocks and names the exact interpreter path; Windows Defender Firewall is on for the Domain, Private and Public profiles; and Windows Security Center reports it as the active firewall.
- **Self-test.** The probes below run through the real launcher at runtime setup, at every app start, and after any change to the runtime, the bundles, the NVIDIA driver version or the Windows build. The result is stored with those versions, and any change makes it invalid.
- **Every result that is not a clean pass blocks generation.** A check that fails is treated as "not confirmed". So is a probe that times out, returns an error code other than the one recorded in G0 for that path, crashes, gives no result, or did not run in the container. There is no "inconclusive, continue anyway".
- **What the product says:** "Network-isolated (verified <date and time>)" only after these checks pass. The UI, the documents and the reports never call the worker "offline" or "isolated" without that verification.
- **No unisolated mode in Phase 4.** If isolation cannot be established on a computer, generation stays unavailable there and the limitation is documented. Running without isolation would need a separate owner decision and a new review.

**Self-test probes.** Every target is safe even if isolation were broken: nothing can reach a real service.
- **(a) Loopback:** a TCP connection to a listener the parent opens on `127.0.0.1`. The listener records any connection it receives.
- **(b) Direct traffic:** a TCP connection to `192.0.2.1:443`, and a UDP datagram to `198.51.100.1:9`. Both addresses are reserved for documentation (TEST-NET-1 and TEST-NET-2), and no real computer has them. Each is tried with a Python socket and with a raw `ctypes` call to `connect` and `sendto`.
- **(c) DNS:** a lookup through the Windows DNS API, with an explicit server list that contains only `192.0.2.53`, for a fresh random name under the reserved `.invalid` domain. The label is new on every run, so it can never be answered from a cache. G0 records whether this path is handled inside the process or by the DNS Client service. The system-resolver lookup is owner-run only (below).
- **(d) Direct process creation:** `curl.exe` aimed at `192.0.2.1`, `powershell.exe -NoProfile -Command exit`, `cmd.exe /c exit`, and the runtime's own `python.exe -c pass`, each through `subprocess` and through a raw `CreateProcessW`.
- **(e) Process creation and transfers through Windows services:** WMI `Win32_Process.Create` of `cmd.exe /c exit`; registering a Task Scheduler task with no trigger and a random name; a BITS job aimed at `192.0.2.1`; and opening `http://192.0.2.1/` through the shell. Anything that is created anyway is removed by the parent and recorded as a failure.

The self-test passes only when every attempt fails immediately with the error code recorded in G0 for its path, the listener received nothing, and nothing was created. A unit test checks that the probes take their targets only from one fixed list, and that the list holds only `127.0.0.0/8`, `192.0.2.0/24`, `198.51.100.0/24` and `.invalid` names.

**Downloads are a separate process.**
- Model bundles and the generation runtime are downloaded only by a **download helper**, a separate process started by an owner click (§5.3), using the core interpreter, never the runtime interpreter, and never inside a generation job.
- Before every request and after every redirect it checks that the host is on the allow-list (§4.4, §5.5) and uses HTTPS. Each file is checked against its pinned SHA-256 before it is marked verified.
- The runtime is installed from hash-locked wheels only (`--require-hashes`, `--only-binary :all:`), so no package build script runs during installation.
- The worker cannot download: it has no network, its bundle and runtime folders are read-only to it, and a missing file is an error, never a download. No code path in the worker calls the downloader (static scan).
- Downloads and generation never share a process. Phase 3 downloads (Whisper and the others) are unchanged (P4-Q13).

**Tests and evidence (revisions 6 and 7).**
- **Default suite (Windows, no admin rights; nothing can reach a real service even if isolation is broken):**
  - the self-test probes (a)–(e), through the real launcher;
  - handle inheritance (revision 8): before the launch, the test makes inheritable "canary" handles in the parent: an event, a named pipe, a file open on a canary file, a duplicate of the parent's own process handle, a handle to one of the parent's threads, the per-job Job Object, the parent's process token, and a handle to another process (a test sleeper running as the owner). It also writes their numeric values to the worker's request. The hostile worker then tries each value: `GetHandleInformation`, waiting on it, reading and writing, `DuplicateHandle`, `OpenProcessToken`, and terminating or assigning through it. Every attempt fails with `ERROR_INVALID_HANDLE`. The canary file is unchanged, and the sleeper and the job are unaffected;
  - the worker's handle count (`GetProcessHandleCount`) is the same with and without the canaries present. A test-only enumeration of the worker's handle table, from the parent, finds no handle of type Process, Thread, Job or Token, and no File handle other than the three pipe ends. This enumeration uses `NtQueryInformationProcess` with `ProcessHandleInformation`, which is not a documented public API, so it is evidence in the test only and never a product check;
  - the round trip works under the full restrictions: the request arrives on stdin, the result message on stdout and capped log lines on stderr, inside the AppContainer with the child-process policy;
  - launcher rules: the handle list holds exactly the three worker pipe ends. A list with an extra handle, a duplicate, a pseudo-handle or a handle that is not inheritable in the donor is refused before `CreateProcessW`. After the launch, the parent's copies of the worker's ends are closed and none of its handles is left inheritable;
  - the reverse race (revisions 9 and 10, X37). A test-only pause point stops the launcher at each stage in turn: after the pipes are created, after the donor is created, after each of the three transfers, just before the worker's `CreateProcessW`, after it but before the donor is ended, and after the donor is ended but before the resume. While it is paused, another thread calls `CreateProcessW` directly through `ctypes`, with `bInheritHandles` TRUE and no attribute list, starting a harmless inspector program (standard-library Python under the core interpreter) that waits. **The result depends on the actual pipe objects, not on numeric values** (revision 10). A handle value means something only in one process's handle table, and the same number may name an unrelated handle in the inspector. So the test harness, the test process that runs the real launcher and therefore plays the server, compares only handles in its own handle table (revision 11), because `CompareObjectHandles` requires both arguments to be valid handles in the calling process:
    - **access.** The harness uses only process handles it already owns, never `OpenProcess` on a process id, so a reused id cannot point it at the wrong process. The inspector, the concurrent Phase 3 stand-ins and, in the negative control, every child are started by the harness, and `CreateProcessW` and `Popen` return full-access handles to them, which include `PROCESS_DUP_HANDLE` and `PROCESS_QUERY_INFORMATION`. The donor's and the worker's process handles are the launcher's own; a test-only hook gives the harness duplicates of them limited to `PROCESS_DUP_HANDLE | PROCESS_QUERY_LIMITED_INFORMATION`. For the server-side ends the harness is the holder itself (`GetCurrentProcess`);
    - **endpoint references.** At each pause point, each of the six endpoints (both ends of all three pipes) is duplicated into the harness from the process that holds it at that stage: the harness itself for the server's ends and for worker ends not yet transferred; the donor for transferred copies, using the values the launcher recorded; the worker once the donor has ended, using the handle-list values, which are the same in the worker. Each duplicate uses `bInheritHandle` FALSE and `DUPLICATE_SAME_ACCESS`, never `DUPLICATE_CLOSE_SOURCE`, so the holder keeps its handle and a reference can never itself be inherited by an inspector started concurrently;
    - **inspector handles.** The harness lists the inspector's handle table (`NtQueryInformationProcess` with `ProcessHandleInformation`, the test-only enumeration), maps each type index to its name with `NtQueryObject` (`ObjectTypesInformation`), and duplicates every handle of type File from the inspector into itself, again with `bInheritHandle` FALSE and `DUPLICATE_SAME_ACCESS`. No name or other query is made on these handles, so a blocked pipe cannot hang the test;
    - **comparison.** `CompareObjectHandles` (documented, Windows 10 version 1607 and later) compares every inspector duplicate with every endpoint reference. Only these harness-local handles are ever passed to it; the numeric values in other processes are never used for the decision;
    - **clean-up.** Every temporary duplicate and reference is closed straight after the comparison at that pause point, before the launcher continues, and the harness's handle count returns to its value before the check;
    - **errors.** Any error in enumeration, type mapping, access (a process handle without the needed rights), duplication of a File handle or an endpoint, `CompareObjectHandles` (including its absence), or closing a temporary handle makes the run inconclusive, and an inconclusive run fails. A checked process that exits before the check finishes also makes the run inconclusive; the stand-ins wait until they have been checked.
    The test fails if any inspector handle is the same object as any endpoint. The same comparison is made for every Phase 3 child started concurrently through `procs` and through plain `subprocess` (test stand-ins that wait until they have been checked). After all references are closed, the inspector stays alive past the worker's exit, and the server must still see the end of the worker's stdout and stderr promptly; a leaked write end would prevent that. The test is repeated many times at each pause point, with the concurrent Phase 3 launches. Trying numeric values inside the inspector is kept only as a diagnostic and does not decide the result;
  - a negative control for the reverse-race test: the same test, with the same harness-local object comparison, run against the revision 8 sequence (the worker's ends made inheritable in the server), built in the test harness only. It must find an inspector holding a worker pipe endpoint. If it does not, the test itself is invalid and the suite fails. The control is neither weakened nor removed;
  - the handle donor: it is never resumed (its thread stays suspended), it is in the process-wide job from creation, the test-only enumeration finds no handle in it except the three copies, it has exited before the worker resumes, and a failed launch also ends it;
  - server termination during a launch (revision 10, X38). A test supervisor starts a test server process that runs the real launcher with a stand-in worker, and kills it with `TerminateProcess` at each pause point: after the donor is created, after each of the three transfers, after the worker is created but before the donor is ended, and after the donor is ended but before the resume. Before each kill, the test server confirms and reports the job memberships (the donor in the process-wide job; the worker, from the point it exists, in the process-wide job and, once assigned, in its per-job job) and the process ids. The supervisor opens wait-only handles to the donor and the worker, and duplicates the server's own end of each pipe into itself. After the kill:
    - the donor and the worker must exit within a short timeout, so no suspended donor is left behind;
    - writing to the stdin pipe must fail as broken, and reading stdout and stderr must report the end. That proves that no copy of any worker-side endpoint survives in any process; the supervisor then closes its own copies;
    - a run with Phase 3 children active shows them ended as today;
  - Job Object configuration (revision 10): the worker is in the process-wide job by inheritance before it is put in its per-job job, and in both afterwards; the per-job job is nested inside the process-wide one; Phase 3 children are still assigned to the process-wide job as at `1b09627`, and their existing tests pass unchanged; with the process-wide job deliberately made unavailable, Phase 3 works as today and generation is unavailable;
  - launch failures (revision 10, X39). A test-only fault-injection shim makes the first, second or third `DuplicateHandle` fail after closing its source, as Windows documents. A handle-tracking wrapper in the test fails on any `CloseHandle` of a consumed value. In each case:
    - no worker is created;
    - the donor has exited;
    - the transferred copies are gone and the untransferred ends are closed (the pipe probes above);
    - the server's handle count returns to its value before the launch;
    - the job fails with a launch error.
    The same checks run for failures injected into either attribute list, either `CreateProcessW`, each membership check, the per-job assignment and the donor's termination (which also marks generation unavailable). No worker ever resumes;
  - the native call boundary (revision 11, X39, A20). The launcher reaches `DuplicateHandle` through a test seam; in these tests a stand-in records whether the real native function was entered for each transfer. For the first, second and third transfer in turn:
    - **an exception before the native API is entered:** the shim raises during argument preparation, and the stand-in confirms the native function was not entered. Cleanup must close the still-owned source exactly once: the handle-tracking wrapper records exactly one `CloseHandle` of that value, and the pipe probe shows that end closed;
    - **an exception after the native API has been entered:** the stand-in calls the real `DuplicateHandle`, which closes the source, once with the native call succeeding and once failing, and then raises, both from inside the `errcheck` hook after it has marked the end consumed and after the call statement has returned. Cleanup must not close the consumed source again: the wrapper records no `CloseHandle` of that value;
    - **an exception whose side is unknown:** the shim raises at the call statement while the end is marked dispatching. The end is never closed, generation is marked unavailable until restart, and the event is logged; the test then closes the leaked handle itself;
    - in every case: no worker is created or resumed, the donor has exited, the transferred copies are gone, the server's handle count returns to its value before the launch (allowing only the one leaked handle in the unknown-side case, until the test closes it), and the job fails with a launch error. The existing transfer 1, 2 and 3 failure tests, the partial-transfer tests and the handle-count checks above are unchanged;
  - a concurrent-launch test: while workers are launched repeatedly, another thread repeatedly starts Phase 3 children through `procs`. No child ever holds a worker's pipe end, and no worker holds a Phase 3 child's handles;
  - opening other processes: the hostile worker calls `OpenProcess` on the Studio server, on a handle donor kept alive for this test only, on a Phase 3 child such as FFmpeg, on the test sleeper, and on `explorer.exe`. Each is tried with `PROCESS_CREATE_PROCESS`, `PROCESS_VM_WRITE`, `PROCESS_VM_OPERATION`, `PROCESS_DUP_HANDLE`, `PROCESS_CREATE_THREAD` and `PROCESS_ALL_ACCESS`. It also calls `OpenThread` on the parent's threads with `THREAD_SET_CONTEXT`, `THREAD_SUSPEND_RESUME` and `THREAD_ALL_ACCESS`. Every one is denied with `ERROR_ACCESS_DENIED`. The self-test never runs while a job's worker is running, so two container processes never exist at once;
  - token and policy: the launched worker is an AppContainer process with no capabilities and the child-process policy. A launch deliberately given `internetClient`, or created without the child-process policy, is refused by the parent before the worker resumes;
  - Job Object: the job holds only processes the parent started, and after `TerminateJobObject` its count is 0. With the count limit deliberately raised, the worker still cannot start `curl.exe`, PowerShell, `cmd.exe` or another Python interpreter. This tests the revision 7 correction directly: the policy, not the limit, does the refusing;
  - a parent-started helper (a test stand-in program) runs in the same AppContainer, with the same policy and in the same Job Object, and a helper whose hash does not match is not started;
  - the writable-locations test above;
  - fail safe: the AppContainer cannot be created; the child-process attribute is rejected (simulated older Windows); a probe times out, returns an unexpected error code, crashes or connects; the listener receives a connection; the AppContainer's storage cannot be emptied; the stored self-test is for another runtime, driver or Windows build. In firewall mode, should it ever be approved: the rule is missing, disabled or has the wrong path, or the firewall is off or not the active product. In each case no job starts and the feature shows the unavailable reason;
  - the target-list test above;
  - downloads: the helper refuses a host off the allow-list, a redirect to one, plain HTTP and a hash mismatch (against a local fake server); the worker package does not import the downloader.
- **Windows compatibility:** generation needs Windows 10 version 1709 or later (the child-process policy, A15); the reference machine runs Windows 11 Home. On older Windows the policy tests are skipped with the reason recorded, and the product treats isolation as not confirmed.
- **Verification evidence (owner-run with administrator rights on the reference machine; feasibility in G0, final in G2).** Recorded in the G0 and G2 reports:
  1. **Windows Filtering Platform events, the primary record.** `netsh wfp capture start` and `stop` around the hostile run, or `netsh wfp show netevents` straight after it, both built into Windows. Each blocked attempt must have a matching drop event naming the worker's application and the filter that blocked it. Optionally, Security audit events 5157 (connection blocked) and 5152 (packet dropped), with "Filtering Platform Connection" and "Filtering Platform Packet Drop" auditing switched on through `auditpol` for the run and restored afterwards.
  2. **A packet capture** with `pktmon`, built into Windows, for the whole run, filtered for the probe addresses and DNS. No packet to a probe address, and no DNS query containing the probe's random label, may leave the computer.
  3. **The system-resolver DNS test, owner-run only:** `getaddrinfo` for a fresh random name under `.invalid`, through the normal DNS Client service. It must be refused, and the `pktmon` capture must hold no query with that label. If isolation were broken, the most that could leave the computer is one query for a meaningless reserved name, so this test is not in the default suite.
  4. **A real CUDA generation** inside the isolated worker (the GPU steps above), with the self-test results.
  5. **Supplementary only:** `Get-NetTCPConnection` and `Get-NetUDPEndpoint` sampled for the worker's process id throughout the run, which must show none. Sampling can miss short-lived sockets, so it never counts as proof on its own.
  Missing, contradictory or incomplete evidence, such as a blocked error code with no matching drop event, counts as not verified, and generation stays unavailable.
- The revision 5 socket guard stays only as a unit-test aid for code that has no Windows launcher; it is not counted as enforcement.

### 4.6 Data model (migration 0009 and a users-database change; at implementation only, each needs approval then)

- **`generations`:**
  - `id`, `owner_user_id`, `project_id`, `job_id`, `output_media_id`;
  - `feature` (F1 … F5b), `engine_id` (a registry entry of kind `local` or `ffmpeg`), `model_id`, `model_revision`, `setting_tier`;
  - `prompt`, `negative_prompt`, `params_json`, `seed`;
  - `label` (`ai_generated` | `ai_restored` | `ai_enhanced` | `enhanced` | `motion_effect`);
  - `created_at`.
- **`generation_submissions`** (the cloud journal of revisions 2–4) is **not created**. It is out of scope with the paid providers (Appendix A.1).
- **`generation_admissions`** (revision 4, the durable rate-limit record, §5.4):
  - `id`, `owner_user_id`, `rate_class` (`local` | `motion`), `feature`, `job_id`, `admitted_at`;
  - written in the same transaction as the job; never updated or deleted when the job fails or is cancelled;
  - pruned only once older than 48 hours, after the longest window has passed.
- Both new tables use per-owner composite keys like every table.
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
  - size or shape, and for video the length with its clip plan;
  - the model, defaulting to "Best for this computer";
  - one **Generate** button;
  - the time estimate.
  Advanced settings (seed, steps, strength, setting tier) are closed by default.
- **Unavailable features** show their reason and the one next step (§4.5).
- **Motion effects** (F5a) have their own panel, outside the AI tabs, worded "Motion effect from your pictures (not AI-generated)".
- **Running:** the existing progress events (steps, clip n of m), Cancel, and the Queue page.
- **Results:** Open in Image Studio, Add to timeline, Use as background, Variations, Regenerate, Download, Delete; the label badge (§5.7).
- **History** tab.
- **Cleanup** (F3a/F3b/F3c/F3d) lives inside the Image Studio as versions, with its own tool panel: click-to-select and a brush for removal and fill.
- **Settings:** Users and permissions (owner only, §5.3). There is no API-key or spending section. The existing "API key storage arrives in Phase 4" notice is replaced, in a flagged change, by "AI Kinz runs its AI models on this computer. No account or API key is needed" (P4-Q16).
- **Model Center:** generation bundles show size, licence summary ("Commercial use of outputs: yes / with conditions"), minimum VRAM and the disk check. Install and Remove are owner-only.
- The Phase 3 quality bar applies: keyboard, axe, and large files.

## 5. Security and configuration

### 5.1 No API keys or external accounts (revision 5)

- Phase 4 stores **no API keys** and needs **no external account**. There is no key store, no Credential Manager code, and no key route.
- Model downloads use public, ungated files from allow-listed hosts, without a token (§4.4; gated models need P4-Q18).
- The Credential Manager design of revisions 2–4 (former §5.1, D6) is kept unchanged in Appendix A.2, for reference only.
- The security rules that still apply: no secrets in the database, logs, job events or responses. The worker receives no credentials of any kind.

### 5.2 Environment configuration

New `AIKINZ_*` variables in `studio_api/config.py`, with safe defaults:
- `AIKINZ_GEN_ENABLED` = 0;
- `AIKINZ_GEN_RUNTIME` (path of the generation environment);
- `AIKINZ_GEN_MAX_BUNDLE_GB` = 40 (a provisional evaluation ceiling);
- `AIKINZ_GEN_DISK_RESERVE_GB` = 20;
- `AIKINZ_GPU_MAX_RUNTIME_S`;
- the queue and rate-limit variables listed in §5.4.

The cloud variables of revisions 2–4 (`AIKINZ_GEN_CLOUD`, `AIKINZ_REMOTE_CONCURRENCY`, `AIKINZ_REMOTE_MAX_RUNTIME_S`) are removed.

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
- **The honest limit:** anyone who can write `aikinz_users.db` as the owner's Windows account can change roles directly, (A5). The database constraints stop mistakes and application bugs; they do not stop the operator.
- **Tests:** a second-owner insert is refused by the index; owner delete is refused by the trigger; bootstrap is refused once an owner exists; transfer with a wrong password is refused; self-promotion through the tool and every web route is refused; concurrent tool runs cannot produce two owners or none.

**Permission checks at three points (revision 3).** Permission is never taken from the job row or the session. It is read fresh from `aikinz_users.db` at each point:
1. **At submission:** by the route, before the job row is created (403).
2. **When the worker starts the job:** after `claim_next` and before any preprocessing, model load or GPU work. If permission is gone, the job ends as `cancelled` with the reason "Permission for this feature was withdrawn before it started". No GPU work is done.
3. **Before output is committed:** after validation and before the media row, the `generations` row and the move into the library. If permission is gone, the output is discarded and the job ends as `cancelled` with the same kind of reason.

**When the owner withdraws permission** (a trusted user loses `local_generation`, or is set to `standard`):
- in the same request, every **queued** generation job of that user is cancelled;
- every **running** GPU job of that user is cancelled through the existing cancel path (`procs.kill_job`), which frees the GPU;
- check 2 catches any job claimed between the change and the sweep, and check 3 catches any job that finishes in that moment, so no queued or running job can complete under the old permission;
- the user sees a plain reason on each job.

**Tests:** permission withdrawn while queued (cancelled at the sweep, or at check 2 if the sweep is bypassed); withdrawn while running (process killed, no output committed); withdrawn between the end of the worker and the commit (output discarded); role restored before the job starts (the job runs normally).

**Serialising permission changes (revision 4).** A fresh check alone still leaves a window: a role could change just after the check and before the protected action commits. And `aikinz_users.db` and the studio (job and media) database are separate files, so no single database transaction can cover both. The race is closed in the one place both are used: the server process.

- **One process writes roles while the server runs.** The server is a single process (instance lock). The role tool works only while the server is stopped (above). So while the server runs, every role or `local_generation` change goes through the owner's web route, inside that process.
- **The permission gate:** a process-wide readers-writer lock, `permissions.gate`, with writer preference so that a role change cannot be starved. It is a small class on `threading.Condition`, with no new package.
  - **Read side (protected actions).** Each of these holds the read side **from its permission check until its studio-database commit**:
    1. **Submission:** check → (in one `BEGIN IMMEDIATE` studio transaction) rate and queue admission (§5.4), admission row, job row → commit → release.
    2. **Worker start:** check → move the job from claimed to `processing` and record the `perm_version` that was checked → commit → release. Preprocessing and GPU work happen after release, and they are covered by the sweep below.
    3. **Output commit:** the output is first copied and validated into a staging file in the library volume (§4.4) **without** the gate. Then: check → atomic rename of the staged file to its final unique path → media row and `generations` row → commit → release. If the check fails, the staged file is deleted and nothing becomes visible. The gate is held only for a rename and a small transaction, never for a large copy.
  - **Write side (role changes).** The owner's role route holds the write side **from before its users-database transaction until its studio-database sweep has committed**:
    1. users database: update `role` / `local_generation`, increment that user's `perm_version`, add a `role_changes` row → commit;
    2. studio database: cancel the user's queued generation jobs, mark their running ones for cancellation → commit;
    3. release, then kill the marked jobs' processes through `procs.kill_job`. A killed job can no longer reach check 3, because check 3 needs the read side and re-reads the role.
  - **The result:** every protected action is ordered either wholly before a role change (it was authorised when it committed, and the sweep then cancels or kills whatever it started) or wholly after it (its check sees the new role and refuses). No action can commit under authorisation that has already been withdrawn.
- **Crash between the two commits.** If the server stops after the users-database commit and before the sweep commits, the **start-up sweep** fixes it. It runs in `recover_after_restart`, **before any worker thread starts**: every queued or active generation job is re-checked against the current role, and jobs that are no longer permitted are cancelled with the same reason.
- **Long operations.** The gate is never held across a model download, a worker run or a large copy; only across a permission check and a small transaction (and a rename).
- **Deadlock avoidance:** fixed lock order (gate, then the studio-database transaction, never the reverse); no gate holder waits on a worker thread; the gate is not re-entrant, and nested acquisition is asserted against in tests.
- **Concurrency tests** (test-only pause hooks, `threading.Event`, no sleeps):
  1. Submission paused after its check; revocation started in another thread. The revocation waits for the submission's commit, and its sweep then cancels the new job. The new job never reaches `processing`.
  2. Revocation holding the write side, paused between its two commits; a submission started. The submission waits, then is refused with 403; no job or admission row exists.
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
  - the GPU lane takes jobs fairly between users, as `claim_next` already does.
  - These are the **provisionally approved starting defaults** (P4-Q14), not permanent limits: one global GPU worker; per user, at most 1 running and 5 waiting GPU jobs. They are configurable (`AIKINZ_GEN_GPU_WAITING_PER_USER` = 5; the running limit follows the GPU lane's single thread). The remote parts of P4-Q14 (concurrency 2, range 1–8, owner 2 running and 10 waiting) no longer apply, because the remote lane is out of scope (revision 5, Appendix A).
- **Rate limits (revision 3: explicit, configurable defaults, proposed for review before implementation):**

  | Variable | Default | Applies to |
  |---|---|---|
  | `AIKINZ_GEN_RATE_LOCAL_PER_MIN_TRUSTED` | 4 | trusted users, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_DAY_TRUSTED` | 100 | trusted users, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_MIN_OWNER` | 10 | owner, local generation requests |
  | `AIKINZ_GEN_RATE_LOCAL_PER_DAY_OWNER` | 500 | owner, local generation requests |
  | `AIKINZ_GEN_RATE_MOTION_PER_MIN` | 6 | every user, F5a motion effects (CPU) |

  - Standard users have no generation access, so they have no generation rate.
  - Windows are sliding (per minute: the last 60 s; per day: the last 24 h).
  - **What is counted (revision 4).** Rev 3 counted `generations` and journal rows. That would have missed local requests that are queued, running, failed or cancelled, because a `generations` row exists only after a success. The source of truth is now the `generation_admissions` table (§4.6):
    - **Policy: every accepted request counts, whatever happens to it afterwards.** That covers queued, running, completed, failed, cancelled by the user, cancelled by a permission withdrawal, timed out, and interrupted by a restart. A request counts from the moment it is admitted.
    - **Not counted:** requests refused before admission (401/403/422/429, a queue limit, an unavailable model, or the disk reserve), because no admission row is ever written for them.
    - Each "Generate" press that creates N jobs (e.g. variations) counts as N.
    - A manual retry or "Generate again" is a new admission.
  - **Atomic check and admit.** The rate and queue check and the admission happen in **one studio-database `BEGIN IMMEDIATE` transaction**: count the user's admissions in each window and their queued and running jobs; refuse with 429 if any limit is reached; otherwise insert the admission row and the job row; commit. `BEGIN IMMEDIATE` takes SQLite's write lock at the start, so two concurrent requests cannot both read the same remaining allowance. The whole transaction runs inside the permission gate's read side (§5.3). G1 checks that the existing job-creation code can join this transaction; if it cannot, the admission code calls a repository function that takes a connection already in a transaction.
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
  - revision 7: a per-job disk limit for the job tmp folder, including its `tmp` and `cache` subfolders (`AIKINZ_GEN_JOB_DISK_GB`, default set from G0 measurements), checked with every heartbeat (§4.5 "Writable locations");
  - a model download needs the bundle size × 1.10 plus the reserve;
  - the Model Center shows disk use per bundle and offers Remove.
- **Abuse:** standard users have no GPU generation access at all (§5.3). Trusted users' GPU use is bounded by the limits above.

### 5.5 No paid activity, by construction (revision 5)

- **No paid calls:** there is no adapter, SDK or HTTP client for any paid AI service in Phase 4 (§4.2, §4.5).
- **No billing:** no API keys, spending caps, cost estimates, or payment or billing infrastructure. There is nothing to cap.
- **Free downloads only:** the model manager's allow-list contains only free public hosts; ungated files only (P4-Q18).
- **Honest running costs:** the UI shows what a job costs the user in *time* (the estimate before Generate) and *disk* (bundle and output sizes). It never implies a money charge, because none exists.
- **Tests:**
  - a dependency scan fails if `requirements-gen.lock.txt` or the core requirements contain a client package for a paid AI service (for example `openai`, `stability-sdk`, `google-cloud-aiplatform`, `runwayml`);
  - the closed registry-kind test (§4.2);
  - the network-isolation tests and evidence (§4.5, revisions 6 and 7).
- **No network from generation:** the worker runs network-isolated, verified before every job; only the owner-started download helper connects, to allow-listed hosts (§4.5).
- The cost-accounting design of revisions 3–4 (four figures, estimated maximum exposure, one counted amount per submission) is kept unchanged in Appendix A.3, for reference only.

### 5.6 Protecting the existing backend

- Phase 3 job types, lanes, routes and schemas stay unchanged. The only shared-code changes are:
  - the lane table and claiming (§4.3), test-first, keeping today's query when no new types are registered;
  - the users-database columns (§4.6);
  - (revision 4) `procs`: an optional per-job nested Job Object, used only by generation workers. Phase 3 children keep today's path unchanged;
  - (revision 10) `procs`: a read-only accessor returning the existing process-wide Job Object handle (created lazily as today), so the generation launcher can create the handle donor inside it. It creates no new job and changes nothing for Phase 3 children;
  - (revision 4) `recover_after_restart`: a call to the generation start-up sweep, which touches only generation job types and runs before the worker threads start.
- The core `requirements.txt` gains nothing for local generation.
- Every new route joins `tests/test_security_sweep.py` and `docs/SECURITY.md`.
- The full Phase 3 regression is a gate for every stage.
- **Capability id compatibility (P4-Q6):**
  - the 7 existing ids stay in the report, with the same ids and the same `phase=4` field, until a later approved change removes them, because tests and pages read them;
  - **revision 5:** no `openai_images` id is added (it was a cloud provider id). `dalle3` and `kling` stay in the report with their current status `disabled`, so the existing assertions (`test_scope_labels.py:39`, `test_v2_api.py:115`) are unchanged. Only their detail text changes, from "Disabled until API keys can be stored securely (Phase 4)" to "Not part of AI Kinz: paid cloud services are not used. Local generation is used instead." This is a visible text change, so it needs owner approval in G1 (P4-Q16). The Generator page stops offering them as providers in the same flagged change;
  - `sd` stays the local text-to-image id, and `cogvideox` the local image-to-video id, whatever model G0 selects; their detail text names the actual model;
  - `test_scope_labels.py` (K1, K6), `test_v2_api.py`, `GeneratorPage.tsx`, `HomePage.tsx` and `scopeLabels.test.ts` are updated only in the stage that changes the report, and each changed assertion is flagged for review.

### 5.7 Content policy and labels (P4-Q7, P4-Q11)

- **Standard content filtering**, written down as `docs/PHASE4_CONTENT_POLICY.md` in G1, for review:
  - the categories refused, such as sexual content involving minors, sexual content involving real people, and other categories that the review sets;
  - a prompt check before any job;
  - an output check on local results with a safety classifier (its licence goes through §3.3);
  - applied to every role, including the owner (P4-Q19, revision 12): no role and no setting switches it off.
  - Tests: a fixed prompt set that must be refused, one that must be allowed, and classifier checks on fixture images.
- **Labels:**
  - every output gets metadata (a PNG text chunk, or an MP4 tag) and a UI badge for its label: `AI-generated` (F1, F2, F3c, F4, F5b), `AI-restored` (F3b), `AI-enhanced` (F3d, with the disclosure that detail may have been added), `Enhanced` (F3a, traditional processing only) or `Motion effect` (F5a, no AI label);
  - the label is also stored in `generations.label`; the badge, the metadata and the stored label must always agree (a test checks all three for every feature);
  - no AI-model output is ever labelled `Enhanced` or `Motion effect`;
  - C2PA is evaluated separately.

## 6. Risks (unresolved) and assumptions

| # | Risk | Status after revision 5 |
|---|---|---|
| X1 | PyTorch on Blackwell (sm_120) under Windows | Open: G0 |
| X2 | Video models may be too slow or too large for 16 GB | Open: G0, P4-Q10 |
| X3 | Licence misreading | Reduced by §3.3 (code, weights, components, libraries); open until G0 records exist |
| X4 | Open-model churn: repositories change or disappear | Reduced: pinned revisions and hashes; mirroring plan (§3.1 item 9); open |
| X5, X6, X12, X14, X15, X16, X23 | Cloud double charges, key leakage, idempotency support, owner-only cloud, charges above caps, unbounded exposure, exposure wording | **Out of scope** with the paid providers (revision 5); kept in Appendix A with the designs |
| X7 | Strangers using the GPU over the public link | Reduced: roles (§5.3), standard users have no generation access |
| X8 | Disk exhaustion by bundles or outputs | Reduced: §5.4 safeguards |
| X9 | torch stack advisories | Open: separate lock, 14-day rule, audits |
| X10 | Harmful content | Reduced: §5.7 policy; open until the policy is reviewed |
| X11 | Phase 3 regressions from the lane change | Reduced: §4.3 design and tests |
| X13 | A safety classifier adds a model and false refusals | Open: G0 |
| X17 | Owner lockout (lost password and no recovery), or a mistaken transfer | Reduced: forgot-password flow, the offline recovery mode, the `role_changes` audit (§5.3); residual: needs the operator at the computer |
| X18 | Worker output escapes or a disguised file type | Reduced: parent-side containment, link, type and size checks with hostile-worker tests (§4.4 item 3) |
| X19 | Mislabelling AI upscaling as plain enhancement | Reduced: F3d is a separate feature labelled AI-enhanced (§2.2, §5.7); Phase 3 operations unchanged |
| X20 | Permission check-then-act race across two databases | Reduced (revision 4): the permission gate, server-stopped tool writes and the start-up sweep (§5.3). Residual: preprocessing and GPU work that started before a revocation run until the kill lands, a few seconds; nothing from them is committed |
| X21 | Output swapped for a link between check and copy | Reduced (revision 4): the per-job Job Object is terminated first; handle-based no-follow opening with write and delete sharing denied; copy-then-validate; `CREATE_NEW` and no-replace moves (§4.4). Open: G1 must verify nested Job Objects on the owner's Windows build |
| X22 | Rate limits bypassed by requests that never produce a `generations` row, or by concurrent requests | Reduced (revision 4): the durable `generation_admissions` table and atomic admission (§5.4) |
| X24 | The gate serialises role changes against generation admissions and commits, which could add latency | Accepted: it is held only for small transactions and a rename, never for copies, downloads or worker runs; measured in G1 |
| **X25** | Local quality is below the best commercial tools | **Accepted by the owner** (revision 5): honest wording (§3.5); owner-judged quality gates in G0 |
| **X26** | Users without a suitable NVIDIA GPU cannot use GPU features | Reduced: hardware fit and clear "unavailable" reasons (§4.5); CPU-capable features stay; DirectML and Windows ML evaluation for the light models (P4-Q17) |
| **X27** | A component model (text encoder, VAE, helper) carries a stricter licence than the main model | Reduced: component records (§3.3 item 3); open until G0 |
| **X28** | Some good models are gated or need an account token | Reduced: gated models are excluded in Phase 4 (P4-Q18) |
| **X29** | Chained long videos drift or lose consistency | Accepted: G0 sets the maximum length that meets the quality bar; the UI states it (§3.5) |
| **X30** | Large first-time downloads (tens of GB) | Reduced: owner-only installs, sizes shown before install, disk reserve (§5.4) |
| **X31** (revisions 6–7) | CUDA or a required library does not work inside an AppContainer, or a library must start helper programs | Open until G0. Helper programs are avoided, or started by the parent itself in the same container, policy and Job Object, each reviewed (§4.5 point 3). If CUDA cannot work safely in the container, generation is unavailable until a separately reviewed design is approved; the firewall mode is not adopted automatically |
| **X32** (revisions 6–7) | In firewall mode, loopback traffic is not filtered, so the worker could reach a service on this computer | Firewall mode is not proposed (revision 7). If it were ever approved separately, the limit would be stated in its label and report. Not present in AppContainer mode |
| **X33** (revision 7) | CUDA inside the AppContainer needs access to files, registry keys or devices that the container is refused | Open until G0: every refusal is recorded; only narrow read grants to the AI Kinz container SID are acceptable, each reviewed; no capabilities, never network capabilities; otherwise generation is unavailable |
| **X34** (revision 7) | Brokered operations: a Windows service (DNS Client, BITS, WMI, Task Scheduler, a COM server) acts for the worker, outside the socket filter and the Job Object | In AppContainer mode expected to be refused by access checks; each path is a hostile test and G0 evidence (DNS with a `pktmon` capture). Any path found open means isolation is not confirmed. In firewall mode expected open, one reason that mode is not proposed |
| **X36** (revision 8) | Handle leaks: the worker inherits a parent handle (the server process, a thread, the Job Object, a token, a file, an IPC object), or another child inherits the worker's pipe ends | Reduced: an explicit three-entry handle list; pipe ends never inheritable in the server, only in the handle donor (revision 9, X37); PEP 446 defaults; a static scan against inheriting launch calls, as hygiene; canary, handle-count, concurrent-launch, reverse-race and open-process tests |
| **X37** (revision 9) | Reverse inheritance race: while a worker's pipe ends are inheritable in the server, another launch in the server with `bInheritHandles` TRUE and no handle list (Python code, a native library or a direct Win32 call) gives them to an unrelated process, which could read requests, forge results or hold a pipe open | Open until resolved and tested: the proposed handle donor keeps every worker handle non-inheritable in the server at all times (§4.5 "Launching through a handle donor"); feasibility in G0 (A18); the reverse-race test, which compares the actual pipe objects (revision 10) through handles duplicated into the harness (revision 11), with its negative control must pass in G2. If the donor cannot work, the launch-broker fallback comes back for review and generation stays unavailable meanwhile |
| **X38** (revision 10) | The server dies during a launch and a suspended donor, holding worker pipe ends, or a worker outside the intended Job Object hierarchy, is left running | Open until tested: the donor is created inside `procs`' process-wide `KILL_ON_JOB_CLOSE` job and the worker inherits that membership, both checked with `IsProcessInJob` before the launch goes on; the server-termination tests at every pause point in G2; feasibility in G0 (A19). If the job-list attribute cannot be used, the fallback assignment straight after creation leaves a short gap in which an empty donor, holding no pipe end, could be left; that fallback comes back for review |
| **X39** (revisions 10 and 11) | A launch failure closes a handle twice: `DUPLICATE_CLOSE_SOURCE` has already closed the source, and a second `CloseHandle` on the same number closes an unrelated handle reused by another thread. Or the reverse: an exception before the native call leaves a source that is still owned unclosed | Reduced: explicit ownership with a defined call boundary (revision 11): owned before native dispatch and closed exactly once by cleanup; consumed once dispatch has begun and never closed again; an exception whose side is unknown is treated as consumed, with generation unavailable until restart. Cleanup ends the donor and closes only owned ends. Fault-injection tests for each transfer, for partial transfers and for exceptions before and after the native API is entered, with a handle-tracking wrapper; the boundary is checked in G0 (A20) |
| **X35** (revision 7) | Writable state that outlives a job (the AppContainer's own storage, caches) carries something from one job to the next | Reduced: per-job `tmp` and `cache` folders discarded after each job; the container's storage emptied before and after every job; a shared CUDA cache only if G0 justifies it, read-only to the container |

**Assumptions:**
- **A1.** The Studio stays a local Flask server with a browser UI during Phase 4.
- **A2.** The RTX 5070 Ti is the reference machine for local gates.
- **A3.** (Revisions 2–4: cloud video APIs are asynchronous.) No longer relevant; Appendix A.
- **A4.** Public registration (Option B) stays on, so the role model is needed.
- **A5.** The server runs under the owner's own Windows account. Anyone who can write its data files as that account can change roles directly (§5.3).
- **A6.** The only Phase 3 shared-code changes are those in §5.6.
- **A7.** At `1b09627` there is no account deletion or deactivation feature. §5.3 covers how one must behave if it is ever added.
- **A8.** The owner is also the operator of the computer, so offline owner recovery (§5.3) is in the right hands.
- **A9.** (Revisions 3–4: provider idempotency answers.) No longer relevant; Appendix A.
- **A10.** The Studio server stays a single process, enforced by its instance lock, and the job workers are threads inside it. The permission gate (§5.3) relies on this. A multi-process server would need a cross-process lock instead, which would be a design change.
- **A11.** The Windows APIs named in §4.4 (nested Job Objects, `FILE_FLAG_OPEN_REPARSE_POINT`, `GetFileInformationByHandleEx`, `GetFinalPathNameByHandleW`, `MoveFileExW`) are reachable through `ctypes` with no new package. G1 verifies this.
- **A12.** Suitable models with permissive code and weight licences exist for F1, F2, F3b, F3c, F3d and at least F5b. If G0 finds none for a feature, that feature is reported as unavailable, not filled with a paid service.
- **A13.** The chosen models can be downloaded free of charge, ungated, from public hosts.
- **A14.** (Revision 6.) The Windows APIs for AppContainer launch and token inspection (`CreateAppContainerProfile`, `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES`, `GetTokenInformation`) are reachable through `ctypes` with no new package. G0 verifies this together with CUDA inside the container.
- **A15.** (Revision 7.) `PROC_THREAD_ATTRIBUTE_CHILD_PROCESS_POLICY` with `PROCESS_CREATION_CHILD_PROCESS_RESTRICTED` is available on Windows 10 version 1709 and later, combines with `PROC_THREAD_ATTRIBUTE_SECURITY_CAPABILITIES` in one attribute list, and is reachable through `ctypes`. Whether `GetProcessMitigationPolicy` can read it back for another process is *to verify* in G0.
- **A16.** (Revision 7.) `netsh wfp`, `auditpol` and `pktmon` are built into Windows 11 Home on the reference machine and need no download. G0 verifies this.
- **A17.** (Revision 8.) `PROC_THREAD_ATTRIBUTE_HANDLE_LIST` combines with the AppContainer and child-process attributes in one list (Windows Vista and later for the handle list; the combination is *to verify* in G0). Anonymous pipes inherited this way work inside the AppContainer with `DETACHED_PROCESS`. All are reachable through `ctypes`.
- **A18.** (Revision 9.) `PROC_THREAD_ATTRIBUTE_PARENT_PROCESS` combines with the handle-list, AppContainer and child-process attributes in one list; the handles in the list and the standard handles are taken from the named parent; a suspended donor that has never run can be that parent; and the worker's token, policy and Job Object membership are the same as with the revision 8 launch. Raymond Chen's articles describe the helper-parent technique; the combination with an AppContainer and a suspended donor is *to verify* in G0, reachable through `ctypes`.
- **A19.** (Revision 10.) `PROC_THREAD_ATTRIBUTE_JOB_LIST` (Windows 10 and later) places the suspended donor in the existing process-wide job at creation; the worker created with the donor as its parent-process attribute is in that job (`IsProcessInJob`); assigning the worker to a new per-job job nests that job inside the process-wide one (nested jobs, Windows 8 and later, A11); `KILL_ON_JOB_CLOSE` ends the donor and the worker when the server dies; and `CompareObjectHandles` (Windows 10 version 1607 and later) is available for the tests. All are reachable through `ctypes`; each is *to verify* in G0. (Revision 11.) The harness can list another process's handles with `NtQueryInformationProcess` (`ProcessHandleInformation`, Windows 8 and later) and map type indexes with `NtQueryObject`, using the process handles it owns, and can duplicate File handles from the inspector, the donor and the worker into itself; also *to verify* in G0.
- **A20.** (Revision 11.) With `argtypes`, `restype`, `use_last_error` and an `errcheck` hook declared, and every argument already an object of its declared type, a `ctypes` call to `DuplicateHandle` performs no Python-level conversion that can raise before the native function is entered, and `errcheck` runs only after the native function has returned. If G0 shows otherwise, the unknown-side rule still prevents a double close, and the launcher is revised so the unknown-side case stays unreachable in normal operation before G2.

## 7. Testing strategy and release gates

- **No paid calls, no network and no model downloads in default runs:**
  - local generation is tested with a deterministic fake worker that produces fixture outputs and progress;
  - real-model tests are opt-in (`AIKINZ_TEST_GEN_MODEL`), run by the owner on the reference machine, and counted apart.
- **Lanes:** the seven tests of §4.3.
- **No fallback (revision 5):** every row of the §4.5 table; no engine switch without an explicit choice; the closed registry-kind test; the dependency scan for paid-service clients (§5.5).
- **Network isolation (revisions 6–7):** the self-test probes (a)–(e) through the real launcher, the token and child-process policy checks, the Job Object tests, the handle-inheritance tests (canaries, handle count, round trip, launcher rules, the reverse race (actual pipe objects, compared through harness-local duplicates) with its negative control, the handle donor, server termination during a launch, Job Object configuration, launch failures including the native call boundary, concurrent launches, opening other processes and threads), the parent-started helper test, the writable-locations test, the fail-safe cases, the target-list test and the download-helper tests of §4.5; the owner-run evidence in G0 and G2 (Windows Filtering Platform events and a `pktmon` capture as the primary record, socket sampling as a supplement). A failed or inconclusive result always blocks generation. The socket guard is a unit-test aid only.
- **Licences:** every registry entry and every component it loads has a complete §3.3 record; the registry refuses an incomplete one.
- **Hardware fit:** with faked hardware reports, "Best for this computer" picks the expected tier; nothing that does not fit is offered as the default.
- **No shrinking:** tiled and crop-and-composite results keep the original resolution, and pixels outside the mask are unchanged (§4.4).
- **Permissions:** every cell of the §5.3 table, for every route; self-promotion refused; the role is read fresh for every request; the three check points and the revocation cases of §5.3; the exactly-one-owner tests of §5.3; a standard user can still start a Phase 3 model download (P4-Q13).
- **Permission races (revision 4):** the eight pause-point concurrency tests of §5.3.
- **Worker contract:** the §4.4 items, including original-media integrity (hash, size and modified time before and after, the forced-failure case, and an output path that points at an original), the hostile-worker output tests of §4.4 item 3, and the swap-during-copy tests of revision 4.
- **Limits:** queue, rate (each §5.4 default, sliding windows, surviving a restart, the admission policy, and 20 concurrent submissions against a limit of 4), quota and disk-reserve refusals.
- **Labels and policy:** metadata present per label; motion effects never AI-labelled; chained videos labelled AI-generated; prompt and output policy fixtures.
- **Browser suites (new ports):** each feature component with the fake worker; unavailable states; into the Image Studio and the timeline; owner settings; keyboard and axe.
- **Release gate for every stage:**
  - full pytest, Vitest, tsc/oxlint/build and every browser suite, Phase 3 included;
  - audits clean or exceptions accepted;
  - report and evidence committed;
  - independent review and formal acceptance before the next stage.

## 8. Roadmap (nothing here is authorised)

| Stage | Content | Depends on | Acceptance (summary) |
|---|---|---|---|
| **G0** Local evaluation | Outside the repo, in a throwaway environment: official licence records for code, weights, components and libraries (§3.3); ungated check; one pinned torch+CUDA build proven on the RTX 5070 Ti; ONNX/DirectML alternative; measurements of the §3.2 candidates per tier (VRAM, RAM, speed, disk); owner-judged quality on a fixed set; chaining feasibility and the longest acceptable length (§3.5); safety classifier; network isolation feasibility: CUDA inside an AppContainer (driver, device, runtime, VRAM, real inference, exact permissions needed), the child-process policy, probe error codes, brokered paths including DNS, writable locations and caches, WFP and `pktmon` evidence, inherited pipes with the four-attribute launch through a suspended handle donor created inside the process-wide job, job inheritance and nesting, `CompareObjectHandles` with harness-local duplicates and the handle enumeration, the `ctypes` call boundary of `DuplicateHandle`, and the suspended handle-count baseline (§4.5, X31, X33–X39, A15–A20) | **M8 formally accepted, plus separate owner approval for installs and downloads** (P4-Q1) | G0 report; this plan updated |
| **G1** Foundation | Lane table and claiming (test-first); registry with closed kinds and validation; `generations` and `generation_admissions` tables; users-database roles and the role tool; permissions and the gate; F5a motion effects in its own panel; capability text per §5.6 (flagged); content policy document; security sweep rows | G0, authorisation | §4.3 tests; Phase 3 regression green; F5a end to end; roles enforced |
| **G2** Runtime and model manager | Generation runtime and lock; owner-only generation bundles; hardware fit and "Best for this computer"; worker contract and race-free collection; network-isolated worker with the child-process policy and the restricted handle list through the handle donor, Job Object membership, launch-failure handling with the defined native call boundary and server-termination tests, per-job checks, per-job writable folders and download helper (§4.5); unavailable states (§4.5) | G0, G1 | Worker-contract and hostile tests; no-fallback tests; isolation tests and owner-run evidence; originals intact |
| **G3** Local images | F1, F2; content filter; labels | G2 | G0 speed, VRAM and quality gates |
| **G4** Editing, restoration, upscaling | F3a in the existing tools; F3d tiled AI upscaling; F3b restoration; F3c click-to-select, removal and fill as Image Studio versions, crop-and-composite | G3 | Labels correct per kind; versions and undo; full resolution kept |
| **G5** Video | F4 and F5b local; chaining to longer clips; interpolation and upscaling of generated clips | G3, P4-Q10 | Gates met, or honestly reported as unavailable |
| **G6** Workflows | Variations, regenerate, history, background, AI Assistant hooks | G3–G5 | Browser suites |
| **G7** Closeout | Checklist proven row by row, audits, full regression | All | Independent review and acceptance |

The cloud stage of revisions 1–4 (former G2, keys and adapters) is removed.

## 9. Decision record

| # | Decision | Status |
|---|---|---|
| D1 | New module `studio_api/generation/`; `generator.py` reference only | **Approved** |
| D2 | **Revised (revision 5):** local, free generation only; no paid provider is required, implemented or activated | **Owner decision 2026-12-16**; awaiting review of revision 5 |
| D3 | Registry holds capabilities, availability, model choice and parameter validation, with kinds `local` and `ffmpeg` only; feature-specific UI components | **Approved** (revision 5 closes the kind set) |
| D4 | Lane table with explicit per-lane claiming; GPU exactly 1; Phase 3 behaviour preserved; isolation tests | **Approved**; the remote lane is removed from scope (revision 5) |
| D5 | Isolated, hash-locked local runtime; the core never imports torch | **Approved** |
| D6 | Owner-only cloud keys in Credential Manager | **Withdrawn from scope** (revision 5): no keys are stored. The approved design is kept in Appendix A.2 |
| D7 | The generation worker is network-isolated by the operating system: an AppContainer with no capabilities; process creation refused by the child-process policy, with the per-job Job Object for tracking, a count limit and termination; GPU access without added capabilities, only narrow reviewed grants; per-job writable folders; only the three pipe handles inherited, through an explicit handle list from a suspended handle-donor process, so the server never holds an inheritable worker handle; the donor and the worker in the process-wide `KILL_ON_JOB_CLOSE` job from creation, the worker also in its nested per-job job; checked before every job, failing safe with no unisolated mode; downloads only in a separate owner-started helper. Firewall mode is a weaker, different mode, not proposed, and would need a separate owner decision and review | **Proposed (revisions 6–11)**; awaiting review |

P4-Q15 to Q19 were decided by the owner on 2026-12-19 (revision 12). The answers are in §10.

Approval of a design decision does not authorise implementation or G0 (§0).

## 10. Questions: responses and status

| # | Question | Review response | Where it is reflected |
|---|---|---|---|
| P4-Q1 | When may G0 run? | Only after M8 acceptance, with separate approval for installs and downloads | §0, §8 |
| P4-Q2 | Owner-paid generation? | No owner-paid generation or payment infrastructure; revision 5 adds no paid services at all | §0, §2.3, §5.5 |
| P4-Q3 | Who may use cloud and local generation? | **Superseded for cloud** (revision 5: no cloud). Local: the owner, and trusted users with `local_generation` granted | §5.3 |
| P4-Q4 | Roles in the users database? | Approved, with proper roles and enforcement | §4.6, §5.3 |
| P4-Q5 | Credential Manager via ctypes or keyring? | **Superseded** (no keys). `ctypes` is still used for the Windows file and Job Object APIs (§4.4, A11) | §5.1 |
| P4-Q6 | Rename `dalle3`? | **Superseded:** no `openai_images`; `dalle3` and `kling` stay as `disabled` compatibility ids with new detail text (P4-Q16) | §5.6 |
| P4-Q7 | Content filter strictness? | Standard, with a documented and tested policy | §5.7 |
| P4-Q8 | Largest bundle? | 40 GB provisional evaluation ceiling, subject to owner approval and disk safeguards | §4.4, §5.2, §5.4 |
| P4-Q9 | Default local image model | After G0 | §3.2 |
| P4-Q10 | Local video wanted? | Investigate, subject to practical performance; now the only video route | §2.2, §3.5, §8 G5 |
| P4-Q11 | AI metadata and badges; C2PA? | Approved; C2PA separately | §5.7 |
| P4-Q12 | Implementation branch | `phase4/impl` from the formally accepted M8 implementation head | §0 |
| P4-Q13 | Existing model downloads owner-only? | **No (final).** Existing Phase 3 permissions are preserved. Only new Phase 4 generation model installations are owner-only | §5.3, §7 |
| P4-Q14 | Starting limits | **Approved provisionally (final)** for the GPU: one global running worker; per user at most 1 running and 5 waiting. The remote parts no longer apply (revision 5). The rate-limit defaults proposed in §5.4 still need review | §4.3, §5.4 |
| **P4-Q15** (new) | May weights under OpenRAIL-family licences (e.g. SDXL), which allow commercial use with use restrictions, be used with owner sign-off, or only permissive (Apache, MIT, BSD) weights? | **Decided by the owner, 2026-12-19.** Option B: permissive by default; OpenRAIL only with owner sign-off for the exact model and licence version, after its licence record is complete, and with its use restrictions shown to users | §3.2, §3.3 |
| **P4-Q16** (new) | May G1 change the visible texts: the `dalle3`/`kling` detail, the Generator page provider lists, and the Settings API-key notice? | **Decided by the owner, 2026-12-19.** Option A: yes, as one flagged G1 change with the assertions it touches listed. The ids stay `disabled`, and the sign-in pages are not changed | §4.7, §5.6 |
| **P4-Q17** (new) | Hardware floor: NVIDIA CUDA only at first, or should G0 also evaluate DirectML/ONNX for AMD and Intel GPUs? | **Decided by the owner, 2026-12-19.** Option A: CUDA first; CPU, DirectML and Windows ML paths evaluated in G0 for the light, ONNX-capable models (LaMa, Real-ESRGAN, possibly SAM 2.1 and RIFE). How Windows ML providers are obtained and pinned stays open until G0 (preparation document §2.3) | §3.1, §4.5 |
| **P4-Q18** (new) | Models gated behind a free account or token: exclude, or allow later? | **Decided by the owner, 2026-12-19.** Option A: excluded in Phase 4. Files the owner supplies by hand could be reconsidered later, as a separate decision based on G0 evidence | §3.3, §4.4, §5.1 |
| **P4-Q19** (revision 12) | Does the content filter also apply to the owner? | **Decided by the owner, 2026-12-19.** Yes: it applies to every role | §5.7 |

P4-Q1 to Q14 have review responses. P4-Q15 to Q19 are owner decisions. None of them authorises G0, downloads, installs or implementation.

## 11. Confirmation

Revision 12 changes only this document, on `phase4/pre-g0-prep`. No application code was changed. No package was installed, no model was downloaded, no G0 experiment was run and no paid API call was made. No Phase 3 or M8 branch was modified, merged or rebased. Neither implementation nor G0 is authorised.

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
| **Owner direction, revision 5** | |
| 1 Local free generation is primary and required | §0, §2.1, §2.2, §4.2, D2 |
| 2 Paid cloud out of the roadmap; no paid dependency | §2.3, §8, §5.5, Appendix A |
| 3 No API keys, spending caps, paid adapters or paid testing in scope | §5.1, §5.5, §4.6, §5.4, §7, D6, Appendix A |
| 4 Extensible, not activated | §4.2 "Extensibility without activation", §4.3, Appendix A |
| 5 Evaluation refocused on local models | §3.1, §3.2, §8 G0 |
| 6 Comparable functionality, without claiming identical quality | §3.5, X25, X29 |
| 7 Revision 4 improvements preserved | §4.4, §5.3, §5.4, §5.7, §7 |
| 8 Free software versus free weights; code and weight licences | §3.3, P4-Q15, P4-Q18, X27 |
| 9 No silent paid fallback | §2.1 principle 4, §4.5, §7 |
| 10 One click; never split, trim or shrink | §2.1, §4.4, §3.5, §7 |
| Deferred direction: four advanced editing capabilities | §2.3, Appendix B (no Phase 4 scope or stage change) |
| **Review of 9167e97** | |
| 1 How the worker is prevented from connecting at run time | §4.5 "The proposed design" and "Checked before every job", D7 |
| 2 Windows Firewall, AppContainer and other mechanisms evaluated | §4.5 mechanism table, A14 |
| 3 Downloads separate from generation | §4.5 "Downloads are a separate process", §4.4 downloads, §5.5 |
| 4 Fail safely; document limits; no unverified offline claim | §4.5 "Checked before every job", availability table, X31, X32 |
| 5 Tests and verification evidence for the enforcement | §4.5 "Tests and evidence", §7, §8 G0 and G2 |
| 6 Other revision 5 decisions preserved | Unchanged sections; "Changes in revision 6" item 6 |
| P4-Q15 to Q18 stay open owner decisions | §9 note, §10 |
| **Review of c18271f** | |
| 1 Child-process restriction corrected | §4.5 design points 1–3, "Tests and evidence" (Job Object and helper tests, Windows compatibility), A15, X31 |
| 2 GPU device access inside AppContainer | §4.5 "GPU access inside the AppContainer", availability table, §3.1 criterion 8, §8 G0, X33 |
| 3 Firewall fallback clarified | §4.5 mechanism table, "Firewall mode is not network isolation", X32, X34, D7 |
| 4 Network-isolation verification improved | §4.5 "Checked before every job", "Self-test probes", "Tests and evidence", §7, A16, X34 |
| 5 Writable temporary and cache locations | §4.5 "Writable locations", §4.4 layer 4, §5.4, X35 |
| Boundaries: revision 5 decisions preserved; D7 proposed; P4-Q15 to Q18 open | "Changes in revision 7" item 6, §9, §10 |
| **Review of adc40af** | |
| 1–2 Handle list with only the stdin, stdout and stderr pipes | §4.5 design points 2 and 7, "Handle inheritance" (the pipes, the launch step) |
| 3–4 No other handles inherited, none accidentally | §4.5 "Handle inheritance" (nothing else can be inherited), X36 |
| 5 Tests that only the approved pipes are received | §4.5 "Tests and evidence" (canaries, handle count, launcher rules, concurrent launches), "Checked before every job", §7 |
| 6 Opening privileged processes denied | §4.5 "Handle inheritance" (opening other processes), "Tests and evidence" |
| 7 AppContainer and child-process restrictions not weakened | §4.5 "Handle inheritance" (no weakening), A17 |
| Alignment with Microsoft's documented requirements | §4.5 "Handle inheritance" (the launch step), A17 |
| Boundaries: revision 5 and 7 decisions preserved; D7 proposed; P4-Q15 to Q18 open | "Changes in revision 8" item 6, §9, §10 |
| **Review of 6d383c0** | |
| Reverse handle-inheritance race | "Changes in revision 9", §4.5 "Launching through a handle donor", X37 |
| 1 Server handles kept non-inheritable; helper-process approach evaluated | §4.5 design point 8, "Handle inheritance" (the launch step), "Launching through a handle donor" (approaches compared, what the donor changes and what it does not), A18 |
| 2 Not relying on the static scan; launch inventory | §4.5 "Launching through a handle donor" (approach C, process-launch inventory), "Handle inheritance" (nothing else can be inherited) |
| 3 Direct hostile concurrency test | §4.5 "Tests and evidence" (the reverse race, negative control, handle donor), §7 |
| 4 Original canary and handle-table tests kept | §4.5 "Tests and evidence" (unchanged canary, handle-count and open-process tests), "Changes in revision 9" item 5 |
| X37 recorded | §6 X37 |
| Boundaries: revision 5, 7 and 8 decisions preserved; D7 proposed; P4-Q15 to Q18 open | "Changes in revision 9" item 7, §9, §10 |
| **Review of 0cf14e0** | |
| 1 Donor's process-wide Job Object membership (blocking) | §4.5 launch steps 2, 3, 8–10; "Launching through a handle donor" (Job Objects, Phase 3 process management unchanged, if the Studio server dies during a launch); §5.6; X38; A19 |
| 1 Server-termination tests at the launch pause points | §4.5 "Tests and evidence" (server termination during a launch, Job Object configuration), §7 |
| 2 `DUPLICATE_CLOSE_SOURCE` failure semantics and fault injection | §4.5 "Launch failures, and handle ownership"; "Tests and evidence" (launch failures); X39 |
| 3 Reverse-race test identifies actual pipe objects | §4.5 "Tests and evidence" (the reverse race, negative control), X37, A19 |
| G0 and G2 evidence | §8 G0 and G2 |
| Boundaries: revision 5, 7, 8 and 9 decisions preserved; D7 proposed; P4-Q15 to Q18 open | "Changes in revision 10" item 6, §9, §10 |
| **Review of 1c46b5c** | |
| 1 Endpoint references and inspector handles duplicated into the harness; access, comparison of local handles only, clean-up, errors fail | §4.5 "Tests and evidence" (the reverse race: access, endpoint references, inspector handles, comparison, clean-up, errors; negative control), §7, X37, A19 |
| 2 Native call boundary: before dispatch owned and closed once; after dispatch consumed; exception after dispatch keeps consumed | §4.5 launch step 3, "Launch failures, and handle ownership" (the call boundary); X39; A20 |
| 2 Fault injection before and after the native API is entered | §4.5 "Tests and evidence" (the native call boundary), §7 |
| G0 and G2 evidence | §8 G0 and G2 |
| Boundaries: revision 5, 7, 8, 9 and 10 decisions preserved; existing failure tests kept; D7 proposed; P4-Q15 to Q18 open | "Changes in revision 11" item 4, §9, §10 |

## Appendix A. Deferred: optional external providers (out of scope; not implemented, not activated)

This appendix keeps the reviewed cloud designs of revisions 2–4 **unchanged, for reference only**, so the review work is not lost. **Nothing here is part of the Phase 4 scope, roadmap or tests.** Using any external provider would need a separate owner decision, a new independent review, a new registry kind (§4.2), and the rules of §4.5: no silent fallback, and an explicit choice. Section references inside this appendix use revision 4 numbering: §4.5 is A.1, §5.1 is A.2, and §5.5 is A.3.

### A.1 (former §4.5) Cloud submissions: the journal and uncertain submissions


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

### A.2 (former §5.1) API keys (former D6)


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

### A.3 (former §5.5) Cost accounting and spending protection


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

### A.4 Other items removed from scope in revision 5

- The `remote` lane: `AIKINZ_REMOTE_CONCURRENCY` (default 2, range 1–8), `AIKINZ_REMOTE_MAX_RUNTIME_S`, and its claiming rule (`include_types=types_of("remote")`); lane test 4 of revision 4 (remote concurrency).
- The `generation_submissions` table (§4.6 of revision 4), the journal crash tests, the idempotency fake-provider tests, the key tests and the cost tests (§7 of revision 4).
- The cloud queue limits (owner 2 running and 10 waiting remote jobs) and the cloud rate limits (4 per minute and 50 per day for the owner).
- The former G2 stage: Credential Manager keys, Test key, the OpenAI image adapter, the Kling adapter, journal recovery, cost estimates versus actual charges, and caps.
- Cloud candidates as recorded in revision 4 (third-party, to verify):

**Cloud.**
- OpenAI image API:
  - billed per token; summaries suggest about US$0.005–0.21 per 1024² image;
  - model names and retirement dates are changing quickly, and the current status of DALL·E 3 was not found.
- Kling:
  - prepaid units per second of output; summaries suggest about US$0.04–0.24 per second;
  - one summary says API packs start at US$700.

- Cloud pricing sources consulted in revisions 1-4 (kept for the record): pricepertoken.com/gpt-image-pricing; costgoat.com/pricing/openai-images; aitokenprice.com/image-generation-pricing; developersdigest.tech (image and video pricing, Oct 2026); costgoat.com/pricing/kling; costperclip.com/tools/klingapi; renderful.ai/blog/kling-api-pricing; eesel.ai/blog/kling-ai-pricing.

## Appendix B. Deferred product direction: Advanced Video Editing (a future phase, not Phase 4)

Recorded at the owner's request on 2026-12-16. The owner shared reference screenshots of commercial editors showing these capabilities. **They are not part of Phase 4 scope, design, stages, tests or acceptance, and nothing here is designed or authorised.** After Phase 4 is completed and formally accepted, the owner will plan a dedicated Advanced Video Editing phase with the independent reviewer. That plan will define the technical architecture, the feature breakdown and the implementation stages.

| # | Capability | Owner's intent, in brief |
|---|---|---|
| B1 | **Large effects library** | A big, searchable and categorised library of video effects (for example blurs, glows, glitches, lens and light effects), previewed as thumbnails and applied to clips |
| B2 | **Smart media search** | Searching the user's media by what is in it: objects in frames, words spoken in the dialogue, and people |
| B3 | **Keyframes and graphs** | Animating properties (position, scale, opacity, rotation and others) over time with keyframes, easing presets and editable curves; related ideas shown in the references include speed curves and motion tracking |
| B4 | **Colour wheels and auto adjust** | Professional colour correction (lift, gamma, gain and offset wheels, scopes) and one-click automatic adjustment |

**Constraints that will carry over** (owner's standing rules, already in this plan):
- local and free only, with no paid services (§0);
- own implementation, not a copy of any product's look, assets or effects;
- honest labels;
- one click where possible;
- never splitting, trimming or shrinking the user's media.
