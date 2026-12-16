# Phase 4 licence record template

One record per model and one per component model (text encoder, tokenizer, VAE, helper model, safety classifier) and per runtime library, as plan §3.3 requires; the required records per candidate are listed in the preparation document §3.2b. A model is no more approvable than its least-resolved component. In the implementation phase each record becomes `docs/licences/<id>.json`; this Markdown form is for G0. **Any field left empty, "unclear" or "open" blocks approval of the model and of every model that loads it.**

Labels for every factual field: **verified** (read on the publisher's own page or file at the pinned revision, with the licence text hash), **reported** (secondary; never enough), **open**.

**Revision 2 rules.**
- Item 6 answers eight legal questions separately; one answer never implies another.
- **Local use is not distribution.** A model can be usable after a direct official download while redistribution, bundling or mirroring is still unresolved.
- **An unresolved question blocks the distribution method it concerns** (the Decision block below). An unresolved commercial-use question (6.1) blocks the model altogether.
- **Outputs.** A permissive licence does not, by itself, give anyone copyright ownership of generated outputs; whether an output is protected, and who owns it, depends on the applicable law. Item 6.6-6.7 records only what the licence or the publisher says, quoted, and never states an ownership conclusion.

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

6. Rights, distribution and outputs   (each answer: yes | with conditions | no | open,
                                       with a quote, the clause and a label)
   6.1 Commercial use of the model by AI Kinz:      <...>
   6.2 Redistribution of the weights:               <...>
   6.3 Bundling or embedding the weights in an AI Kinz installer or application:
                                                    <...>
   6.4 Hosting or mirroring the weights for the model manager:
                                                    <...>
   6.5 Downloading the weights directly from the official publisher (terms of
       the host and of any gate included):          <...>
   6.6 Licensor's position on generated outputs:    <quote, or "none found">
   6.7 Output clause type:  grants rights | licensor claims no rights | silent | open
       (a grant or a no-claim statement is recorded as such; neither is
       recorded as copyright ownership of outputs)
   6.8 Conditions:
       User restrictions passed on (e.g. OpenRAIL attachment items): <list>
       Attribution and notices to ship or display:     <list>
       Other conditions (revenue, territory, registration, acceptable-use policy,
       changes the licensor may make):                <list>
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
    CPU (PyTorch / ONNX Runtime CPU): yes/no/not tested   CUDA: yes/no/not tested
    DirectML (ONNX Runtime): yes/no/not tested
    Windows ML: yes/no/not tested   execution provider and version: <...>
    Windows ML provider acquisition: catalog-managed | bring-your-own
      source: <...>   file SHA-256: <...>   update behaviour: <automatic / manual>
      (acquired outside the worker, with owner approval; version checked before and after each run)
    Windows build and runtime version for each path:   <...>

13. Maintenance
    Last release / commit: <date>   active: yes/no
    Mirroring plan:        <how a re-download is verified if the source disappears>

14. Limitations and exclusion reasons
    <text>

Decision
   Default rule result:    acceptable | needs owner sign-off (OpenRAIL, P4-Q15) | excluded
   Components complete:    yes | no (<record ids still open>)
   Distribution methods (each: allowed | blocked, with the item that blocks it):
     Local use after direct official download (6.1, 6.5):   <...>
     Redistribution (6.2):                                   <...>
     Bundled in an installer or application (6.3):           <...>
     Hosted or mirrored for the model manager (6.4):         <...>
   (Bundling and mirroring are not part of the plan; an "allowed" answer here
   records a legal fact and approves nothing.)
   Blocking items:         <list, or "none">
   Reviewer:               <name>   date: <YYYY-MM-DD>
   Owner sign-off (only where required): <name>   date: <YYYY-MM-DD>
```
