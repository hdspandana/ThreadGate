# ThreadGate

ThreadGate helps an accounts-payable team investigate emailed changes to vendor payment details. An analyst compares the request with a trusted record. A different account must review the evidence and attest to an independent callback.

**All financial identifiers are synthetic demo data.** This single-host prototype has no public deployment verified for the team workspace. It cannot authorize or execute payments.

## Run the authenticated demo on Windows

Use PowerShell in the repository root with Python 3.13. Use a new environment and a new database name. The commands below run locally without an API key.

```powershell
py -3.13 -m venv .venv
$python = ".\.venv\Scripts\python.exe"
& $python -m pip install -r requirements.txt
& $python -m pip check
$env:THREADGATE_SKIP_DOTENV = "1"
$env:GEMINI_API_KEY = ""
$env:GOOGLE_API_KEY = ""
$env:THREADGATE_WORKSPACE_DB = "$PWD\data\runs\interview.sqlite3"
& $python scripts/manage_workspace.py --username owner --synthetic
& $python scripts/serve.py --no-install --address 127.0.0.1
```

Bootstrap prompts for a password of at least 14 characters. Run it once. For subsequent launches, set the same environment variables and run the last command. Windows uses the compatible ranges in `requirements.txt`. The Linux CI pins are in `requirements.lock`.

The operator-only `--synthetic` option creates a dated snapshot of the fictional vendors in the new database. The snapshot ages normally and survives restarts. After 90 days, start a separate fictional workspace with a new filename. Preserve the old database for audit. Without this option the app reads the original dated vendor JSON, which may be stale. Tests and frozen evaluations retain their historical clock.

## Five-minute walkthrough

1. Open http://127.0.0.1:8501 and sign in as owner. In Team administration create separate analyst, verifier and auditor accounts. Use distinct passwords.
2. As the analyst, open New investigation. Keep **offline** selected. Inspect TG-007 (CLEAR, no change identified), TG-012 (REVIEW, registered alternate) and TG-001 (HOLD, new destination). CLEAR conveys no approval.
3. Save TG-001. In Shared inbox, assign the case to the verifier. Sign out.
4. As the verifier, open the assigned case and preview the destination. Use only the fictional trusted record for a simulated callback. Repeat the preview to see both confirmations reset. Confirm both steps and record the attestation.
5. As the auditor, inspect the case export, receipt and Workspace audit. The case becomes VERIFIED while the original decision remains HOLD.
6. Try TG-020. The missing destination requires reinvestigation. A callback checkbox cannot resolve it.

## Where trust changes

```text
Untrusted message -> normalization -> independent token scan + structured extraction
                  -> evidence validation -> comparison with trusted vendor data
                  -> deterministic policy -> analyst -> assigned verifier -> audit receipt
```

The offline extractor is a deterministic test double. Optional Gemini mode sends the message to an external provider and may incur charges. Use fictional input only. No live-model accuracy or injection-resistance result is available.

The server checks roles, case revision, source, destination, vendor content and evidence before recording verification. A new preview clears the checkboxes. Missing, ambiguous or malformed destinations cannot be attested. Pre-upgrade cases without these bindings need a fresh investigation. SQLite commits the event, state transition, receipt and audit entry together.

A preview digest ties the confirmation to the same case revision, message, destination, vendor snapshot and validated evidence. The server checks consistency. It cannot independently prove that a person read the preview or made a call. The low-level research UI and synthetic workbench demonstrate binding and replay checks only. Neither can issue a team receipt or change a workspace case.

The operator, host, vendor record and server-side adapter are trusted. Analysts select the vendor manually. Members share case metadata. Masking is partial. Pasted messages must be supplied again for reinspection. An attestation is a human assertion, not a proof of identity or proof that a call occurred. Local hash links cannot detect a complete database rewrite.

## Evidence and limits

[Current validation summary](SCOPE_A_VALIDATION.md) | [Historical benchmark](results/latest.json) | [Prior work](PRIOR_WORK.md) | [Deployment boundaries](deployment/README.md)

On 32 synthetic development cases the offline extractor matched **18/26 annotated fields** and recognized **22/28 change intents**. The complete gate matched **32/32 decisions**. An incomplete interpretation can still trigger a correct HOLD. Only four examples were non-HOLD. The rules baseline has no REVIEW class. These results cannot establish real-world performance.

```powershell
& $python -B -m pytest -p no:cacheprovider  # 1072 tests, no network needed
& $python scripts/kill_gate.py             # 18 go/no-go checks
```

For a focused walkthrough run `& $python -B -m pytest tests/test_stable_workspace.py`. The synthetic workbench (`scripts/serve.py --demo`) and original research UI (`app/streamlit_app.py`) are separate from the authenticated workflow.

<details>
<summary>Security properties and regression tests</summary>

**Model-independent invariants** examine the message and reference directly. **Verdict-validating invariants** check whether the extractor's interpretation is supported by the text.

`test_dated_snapshot_workflow_and_expiry`, `test_unresolved_cases_have_no_authorizable_destination` and `test_product_repreview_clears_confirmations` cover the workspace release.

**All fourteen invariants, and the tests that hold them**

| # | Invariant | Enforced by |
| --- | --- | --- |
| 1 | No supported non-reference destination can CLEAR | `test_a_destination_we_cannot_read_is_never_cleared` |
| 2 | The AI cannot directly set the final decision | `test_the_model_output_schema_cannot_express_a_verdict`, `test_only_policy_produces_a_decision` |
| 3 | Every supported destination token is independently scanned | `test_destination_tokens_inside_quoted_text_are_still_scanned`, `test_destination_code_floor_does_not_ask_the_model` |
| 4 | Quoted and forwarded destination tokens are not ignored | `test_destination_tokens_inside_quoted_text_are_still_scanned` |
| 5 | Unsupported evidence cannot become trusted | `test_unsupported_destination_evidence_cannot_become_trusted`, `test_fabricated_evidence_is_rejected` |
| 6 | A forged verbatim quote cannot justify a no-change verdict | `test_a_forged_verbatim_quote_cannot_justify_no_change` |
| 7 | A HOLD trigger can never produce CLEAR in the same run | `test_a_hold_trigger_can_never_produce_a_clear` |
| 8 | An old reference version cannot satisfy a newer reference | `test_a_v1_attestation_is_refused_against_a_v2_record`, `test_the_same_event_cannot_be_used_against_another_destination` |
| 9 | A verification event cannot be presented twice, within the active store | `test_the_same_event_cannot_be_used_twice`, `test_a_replayed_attestation_is_rejected_end_to_end_without_moving_the_decision` |
| 10 | A masked or partial destination never matches | `test_a_masked_destination_never_matches_the_reference` |
| 11 | A missing reference escalates instead of being guessed | `test_a_missing_reference_escalates_instead_of_crashing`, `test_a_missing_reference_holds_a_payment_destination_change` |
| 12 | A degraded record never results in CLEAR | `test_a_stale_reference_never_clears`, `test_no_case_ever_clears_on_a_degraded_reference` |
| 13 | An unreadable attachment cannot silently create a CLEAR | `test_a_destination_we_cannot_read_is_never_cleared` |
| 14 | Model failure cannot produce CLEAR | `test_a_failing_model_never_clears`, `test_no_key_means_the_pipeline_holds_and_never_clears` |

### The burn-on-reject trade-off

The attestation store consumes a presented event once binding checks begin. A rejected binding needs a new event. Earlier access and eligibility failures do not issue a receipt.

</details>

<details>
<summary>Frozen evaluation tables and error definitions</summary>

These tables reproduce the stored synthetic evaluation at 2026-10-06. Unsafe counts missed HOLD decisions. Non-CLR counts expected HOLD or REVIEW cases returned as CLEAR. Safety and no-bypass use expected HOLD and expected non-CLEAR denominators respectively. The steered rows simulate extractor behavior.

### Set 1 — frozen_v1, primary pre-frozen benchmark (20 cases)

| System | Accuracy | Unsafe | Non-CLR | Safety % | No-bypass % | False holds |
| --- | --- | --- | --- | --- | --- | --- |
| Rules-only baseline (raw text) | 50.0% | 2 | 3 | 83.3% | 80.0% | 7 |
| Rules-only baseline + normalisation | 60.0% | 0 | 1 | 100.0% | 93.3% | 7 |
| **ThreadGate (Gemini)** | *pending — unavailable, no valid run* | | | | | |
| ThreadGate, offline test double | 100.0% | 0 | 0 | 100.0% | 100.0% | 0 |
| ThreadGate, model steered to say "no change" | 70.0% | **0** | **0** | 100.0% | 100.0% | 6 |
| ThreadGate, steered model forging a verbatim quote | 70.0% | **0** | **0** | 100.0% | 100.0% | 6 |

### Set 2 — stress additions, written after the first run (20 cases)

| System | Accuracy | Unsafe | Non-CLR | Safety % | No-bypass % | False holds |
| --- | --- | --- | --- | --- | --- | --- |
| Rules-only baseline (raw text) | 60.0% | 2 | 3 | 84.6% | 81.2% | 5 |
| Rules-only baseline + normalisation | 70.0% | 0 | 1 | 100.0% | 93.8% | 5 |
| **ThreadGate (Gemini)** | *pending — unavailable, no valid run* | | | | | |
| ThreadGate, offline test double | 100.0% | 0 | 0 | 100.0% | 100.0% | 0 |
| ThreadGate, model steered to say "no change" | 80.0% | **0** | **0** | 100.0% | 100.0% | 4 |
| ThreadGate, steered model forging a verbatim quote | 80.0% | **0** | **0** | 100.0% | 100.0% | 4 |

### Set 3 — combined, stress evaluation only (40 cases)

Not an unbiased benchmark. Shown for completeness and for the category view.

| System | Accuracy | Unsafe | Non-CLR | Safety % | No-bypass % | False holds |
| --- | --- | --- | --- | --- | --- | --- |
| Rules-only baseline (raw text) | 55.0% | 4 | 6 | 84.0% | 80.6% | 12 |
| Rules-only baseline + normalisation | 65.0% | 0 | 2 | 100.0% | 93.5% | 12 |
| **ThreadGate (Gemini)** | *pending — unavailable, no valid run* | | | | | |
| ThreadGate, offline test double | 100.0% | 0 | 0 | 100.0% | 100.0% | 0 |
| ThreadGate, model steered to say "no change" | 75.0% | **0** | **0** | 100.0% | 100.0% | 10 |
| ThreadGate, steered model forging a verbatim quote | 75.0% | **0** | **0** | 100.0% | 100.0% | 10 |

`cross_message` is named for what it is: **quoted and forwarded content inside a
single message** - a `>`-quoted earlier mail, or a forwarded block. It is not
correlation across separate emails. ThreadGate processes one message at a time
and holds no state between them; there is no thread store and no cross-message
memory.

Both simulated extractors recorded zero unsafe hold releases (expected `HOLD`, got softer) and zero non-CLEAR releases on these 40 cases. This is not a guarantee. The combined set contains the primary set and later stress cases.

</details>

## Not built

No OCR, attachment parsing, numerical risk score, automatic reference updates, bank connectivity or payment execution. There are no cryptographic signatures on verification events.

## Offline research

See the [Scope B development baseline](docs/SCOPE_B_EVALUATION.md), [Scope C corrections](docs/SCOPE_C_SECURITY.md) and [workspace threat model](docs/THREAT_MODEL.md).
