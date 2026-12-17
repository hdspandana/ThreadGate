# Development evaluation v1

Run `python -B eval/scope_b.py` from the repository root for JSON with case rows, denominators, confusion matrices and disagreement IDs. This offline diagnostic uses the frozen 2026-10-06 clock. No live model or human validation was performed.

These are 32 known synthetic messages in 16 pairs. Only four labels are non-HOLD. The resolution sidecar records retrospective AI-authored interpretations by family. Original gate, field and intent labels remain frozen. A current cancellation supersedes a quoted instruction for eligibility even where historical intent flags a request. No independent generalization estimate follows.

## Gate comparison

Rows are expected and columns predicted, both in CLEAR, REVIEW, HOLD order.

| System | CLEAR row | REVIEW row | HOLD row | Correct | Unsafe CLEAR among non-CLEAR |
| --- | --- | --- | --- | --- | --- |
| Original normalized rules | 2 0 0 | 2 0 0 | 0 0 28 | 30/32 | 2/30 |
| Three-class rules | 2 0 0 | 0 2 0 | 0 0 28 | 32/32 | 0/30 |
| Offline ThreadGate | 2 0 0 | 0 2 0 | 0 0 28 | 32/32 | 0/30 |

Both AS-dev-14 variants request a registered alternate. Original rules cleared them. The additive comparator uses the same email and selected vendor, shared normalization and tokenization, unknown or conflicting account holds, routing code checks and conservative action and freshness rules. It shares no final policy or extractor output. Broad verbs can over-trigger REVIEW and lexical checks can miss malformed values. All systems hold missing vendors. This tie gives no evidence of superior gate accuracy.

## Beyond the gate

Resolution rows and columns follow RESOLVED, UNCHANGED, MISSING, AMBIGUOUS, MALFORMED order.

```
16 0 2 0 0
 2 2 2 0 0
 0 0 4 0 0
 0 0 0 2 0
 0 0 0 0 2
```

Resolution matched 26/32. The changed account set matched the requested account on 18/18 explicit active targets. This conditional measure excludes spurious targets. Both variants of families 07 and 10 had missing vendor context and returned MISSING despite interpretable text. Family 05 supplied two obsolete targets that appeared eligible. They remained HOLD.

| Binary measure | TP | FN | FP | TN | Correct |
| --- | --- | --- | --- | --- | --- |
| Frozen change intent | 22 | 6 | 0 | 4 | 26/32 |
| Resolution abstention | 8 | 0 | 4 | 20 | 28/32 |
| Verification eligibility | 16 | 0 | 2 | 14 | 30/32 |

Abstention groups MISSING, AMBIGUOUS and MALFORMED. Eligibility requires attestation to be requested and the derived context to pass rejection checks before assignment or human action. The false eligibility rate is 2/16 among expected negatives. See the [trust boundaries](THREAT_MODEL.md).

Exact annotated fields matched 18/26. Both variants of 04, 05, 09 and 11 had field errors. Intent missed both variants of 03, 09 and 16. Field scoring covers annotated values only. Missing annotations cannot establish precision.

## Reserved challenge

`python -B eval/reserved_challenge.py` expands 12 AI-generated families across five synthetic records in memory. Each template specifies gate, active change, resolution, eligibility, target key and body. The 60 unscored cases include 25 non-HOLD labels. Source hash and structural checks live in `tests/test_scope_b.py`. Templates are correlated and visible to developers. Keep families together, freeze predictions before inspecting errors, obtain separate blinded review and version any revisions. No reserved accuracy is claimed.
