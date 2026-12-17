# ThreadGate workspace threat model

Protect request evidence, vendor records, verifier identity, session credentials and case history. An external sender can control message text and pasted headers. A compromised extractor can omit or invent claims. An authenticated colleague can submit stale requests or reuse an event. We trust the local process, clock, operator and reference provisioning. There is no bank integration.

## Service permissions

`src/threadgate/workspace.py` checks sessions and roles through `_principal`. The table assumes active accounts with required enrollment complete.

| Operation | Analyst | Verifier | Auditor | Admin |
| --- | --- | --- | --- | --- |
| Read cases, case timeline and synthetic references | Yes | Yes | Yes | Yes |
| Submit investigation | Yes | No | No | No |
| Assign active independent verifier | Own cases | No | No | Yes |
| Verify or return for reinvestigation | No | Assigned only | No | No |
| Full audit and integrity check | No | No | Yes | Yes |
| Create, list and disable users | No | No | No | Yes |
| Manage own sessions and password | Yes | Yes | Yes | Yes |

Selected self-service calls allow pending enrollment. Bootstrap, database recovery and retention rely on host permissions. All members can read sensitive case data. Use a single trusted team. A malicious operator could change the database or provision colluding identities.

## Boundaries and residual risk

- Message to extractor. `normalize.py`, `tokens.py`, `invariants.py` and `pipeline.py` inspect evidence independently of extractor instructions. Pasted headers cannot authenticate the sender. An analyst can select the wrong vendor. With a live provider, message data could leave the host. Development tests use local doubles.
- Extraction to decision. Unknown accounts can force HOLD despite a no-change claim. Missing context can block verification even when digits were extracted. Quoted obsolete instructions can still appear eligible. Review the whole thread and confirm via an independently sourced contact. See [measured disagreements](SCOPE_B_EVALUATION.md).
- Preview to service. `attestation.py` checks resolution, freshness and digest completeness. `Workspace.verify` checks assignment, revision, confirmations and evidence in a write transaction. The caller must supply a trusted reinspection context. Consistency cannot establish attention, a genuine callback or ownership of the account. Local demonstration stores do not authenticate workspace actors.
- Storage to auditor. Audit-chain checks can reveal inconsistent records. A privileged writer can rewrite local history without an external witness. Restrict database and backup access, including enrollment secrets. Never interpret VERIFIED as authority to release funds.

Run `python -B -m pytest tests/test_scope_b.py tests/test_stable_workspace.py` for adversarial input, expiry, replay and workflow checks. These examples do not exhaust all role and state combinations.
