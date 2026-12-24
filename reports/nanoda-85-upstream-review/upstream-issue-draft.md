# Draft upstream maintainer note (not posted)

Status: **draft only**. This note has not been submitted to any issue tracker, pull request, or maintainer channel.

## Suggested title

Issue #85: source-level workaround for checker resource blow-up in `stage_source_trace`

## Draft body

We investigated nanoda issue #85 (https://github.com/ammkrn/nanoda_lib/issues/85).

The original isolated export for `IntegerMultBounds.MathlibTM2.M8.Global.DesignB.stage_source_trace` causes resource failure in nanoda, con-leche, and Lean direct replay under the tested bounds. Those failures are resource or limit failures, not proof rejection. The full issue #85 export was reported at about 3.25 GB and is not tested here.

We prepared a source-level workaround in the target repository `platypii/integer-mult-bounds-lean` at commit `aaf10926643826a69f868f7e0694cc34cad25060`. The patch changes only `IntegerMultBounds/MathlibTM2/M8/Global/DataTraceB.lean`. It adds a private helper theorem `stage_source_trace_chunks` and uses it to abstract list-block equality before the proof instantiates the concrete DAG. The target theorem statement is unchanged. The change does not modify nanoda, con-leche, Lean, or any kernel.

Evidence collected by FCVE:

- Candidate export SHA-256: `d67218c425ea7b0ad8f3327bb0fb1970a0355deb32c7b661dc18b4ccba54719d`.
- Target statement type hash matches the original: `d4aedcc87867cae93a120e3cf584e3d0c35ce40f7ac6e218adfe9e991ba1f715`.
- Target axioms: `propext`, `Classical.choice`, `Quot.sound`.
- 11,702 reachable constants have identical canonical hashes in original and candidate exports; aggregate hash `046cb4bea8d562ba448dd45c51d49800f391dd2872650d8a1e618a456a98871d`.
- The candidate export was accepted by nanoda, con-leche, and Lean v4.36.0 export replay in the tested environments, including x86-64 and ARM64 controls under physical caps.
- Ill-typed and mutated exports were rejected by the expected checks.
- A pinned con-leche parity replay used one Lean v4.36.0 binary per architecture for both original and candidate. The candidate was accepted with an explicit accept line in both cases.

Limitations and open items:

- Lean v4.34.1 module replay stopped on a missing `.ir` file. This is a tool error, not proof rejection.
- The full issue #85 export is not tested.
- Full target repository and downstream regression are not tested.
- No upstream submission, pull request, maintainer review, or acceptance exists for this package.
- The failure ledger in this package lists all open findings. A resource failure is never treated as proof acceptance or rejection.

We request maintainer review of the one-file source change. We do not claim upstream acceptance or an upstream kernel fix.

## Attachments or links to include when a person submits this note

- `candidate-proof.patch`
- `failure-ledger.md`
- `evidence-report.md`
- FCVE repository: https://github.com/lordwilsonDev/fcve
- FCVE candidate branch: `fcve/issue85-production-gate`
- FCVE evidence branch: `fcve/cloud-eliahou-check`
