# Phase 4 licence record template

One record per model and one per component model (text encoder, VAE, helper model, safety classifier) and per runtime library, as plan §3.3 requires. In the implementation phase each record becomes `docs/licences/<id>.json`; this Markdown form is for G0. **Any field left empty, "unclear" or "open" blocks approval of the model and of every model that loads it.**

Labels for every factual field: **verified** (read on the publisher's own page or file at the pinned revision, with the licence text hash), **reported** (secondary; never enough), **open**.

```text
Record id:                 <e.g. flux2-klein-4b>
Kind:                      model | component | runtime library
Used by:                   <feature ids, e.g. F1, F2>
Loaded components:         <record ids of every component it loads, or "none">

1. Sources
   Official repository:    <URL>
   Official weight source: <URL, host>          allow-listed host? yes/no
   Mirrors (not used):     <URLs, for reference only>

2. Exact version
   Code commit:            <hash>   date: <YYYY-MM-DD>
   Weight revision:        <hash / tag>
   Files:                  <name, size in bytes, SHA-256> (one line each)

3. Code licence
   Name / SPDX:            <...>           label: verified | reported | open
   Licence file URL:       <URL at the pinned commit>
   Licence text SHA-256:   <...>
   Third-party exceptions: <list, and whether each is on the inference path>

4. Weight licence
   Name / SPDX:            <...>           label: ...
   Licence file URL:       <URL at the pinned revision>
   Licence text SHA-256:   <...>
   Card wording that conflicts with the licence (if any): <quote, and resolution>

5. Component models
   <record id>: <licence> <label>   (repeat; each also has its own record)

6. Commercial use and outputs
   Commercial use allowed: yes | with conditions | no
   Conditions:             <revenue threshold, territory, attribution, registration>
   Output rights:          <what the licence says about generated outputs>
   Use restrictions passed on to users: <list, e.g. OpenRAIL attachment items>
   Training-data notes:    <e.g. dataset licence questions, for the owner's judgement>

7. Download terms
   Gated (account, terms, contact info, token): yes | no   checked logged out on <date>
   Gate terms text SHA-256 (if gated): <...>

8. Download and storage                 label: measured | estimate
   Download size:          <GB>
   Size on disk:           <GB>

9. Runtime and dependencies
   <library==version> (each with its own record)

10. Windows / CUDA / RTX 5070 Ti compatibility   label: measured | reported | open
    <result, PyTorch build, CUDA version, any custom kernels>

11. Memory                               label: measured | estimate
    Peak VRAM:             <MiB per configuration>
    Peak RAM:              <MiB per configuration>

12. Execution paths
    CPU: yes/no   CUDA: yes/no   DirectML/ONNX: yes/no/not tested

13. Maintenance
    Last release / commit: <date>   active: yes/no
    Mirroring plan:        <how a re-download is verified if the source disappears>

14. Limitations and exclusion reasons
    <text>

Decision
   Default rule result:    acceptable | needs owner sign-off (OpenRAIL, P4-Q15) | excluded
   Blocking items:         <list, or "none">
   Reviewer:               <name>   date: <YYYY-MM-DD>
   Owner sign-off (only where required): <name>   date: <YYYY-MM-DD>
```
