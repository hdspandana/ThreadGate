# Scope C verification checks

The [Scope B baseline](SCOPE_B_EVALUATION.md) is preserved at commit `538f382`. Run `python -B eval/scope_b.py` on each revision for the respective development results. The same pinned date, sidecar and 32 known synthetic messages apply. The corrections were informed by these cases. No reserved predictions, live inference or independent labels are included.

| Measure | Scope B | Scope C |
| --- | --- | --- |
| Normalized rules | 30/32 | 30/32 |
| Three-class rules | 32/32 | 32/32 |
| Offline gate | 32/32 | 32/32 |
| Exact annotated fields | 18/26 | 18/26 |
| Change intent | 26/32 | 26/32 |
| Active account match | 18/18 | 18/18 |
| Destination resolution | 26/32 | 32/32 |
| Abstention | 28/32 | 32/32 |
| Verification eligibility | 30/32 | 32/32 |
| False eligibility among expected negatives | 2/16 | 0/16 |

The resolution matrix now has diagonal counts 18, 6, 4, 2, 2 in Scope B order. Abstention has eight true positives and 24 true negatives. Eligibility has 16 of each. Neither has development disagreements. Gate and intent matrices and field errors are unchanged.

## Operational behavior

- The pipeline examines normalized subject and body, destination tokens and proposed changes. It retains the message and disputed claims in the in-memory investigation. Persistent reports omit raw content and show instruction, destination, vendor and reference states plus eligibility at analysis time.
- Both AS-dev-05 variants now remain on HOLD with a withdrawn instruction, no active change and no usable destination digest. Mixed instructions can require a new request even if the latest instruction seems plausible. Missing and malformed targets retain their diagnostic state.
- In families 07 and 10, missing identity blocks verification independently of destination resolution. MATCHED means the lookup key agrees with the selected record. It cannot detect every analyst selection error or authenticate the sender.
- A verifier must still satisfy the workspace assignment, preview, revision, reference and event checks. Cases stored before these instruction and vendor checks require a new investigation before verification. Historical receipts remain historical. A separate later email does not automatically invalidate other open cases.
- The rules recognize selected English phrases and common quotation formats. Novel wording, markup, languages or ambiguous discourse can evade them or cause excess holds. They are conservative heuristics. Obtain a fresh independent instruction when evidence is disputed. Verification cannot authorize payment.
