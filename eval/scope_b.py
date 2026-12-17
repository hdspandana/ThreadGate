"""Read-only development diagnostics. No model, workspace writes or reserved inference."""
from collections import Counter
import hashlib
import json
import re
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from eval.assurance_eval import extraction_metrics, gate_metrics, rate, verified_corpus
from threadgate.clock import fixed
from threadgate.compare import normalize_value
from threadgate.pipeline import run_case
from threadgate.records import load_vendors
from threadgate.baseline import rules_only_normalized
from threadgate.normalize import normalize_text
from threadgate.reference import reference_state
from threadgate.tokens import find_tokens

GATES = ('CLEAR', 'REVIEW', 'HOLD')
RESOLUTION = ('RESOLVED', 'UNCHANGED', 'MISSING', 'AMBIGUOUS', 'MALFORMED')
ABSTAIN = frozenset(RESOLUTION[2:])
DATE = '2026-10-06'


def development():
    cases, _ = verified_corpus()
    folder = ROOT / 'data/assurance'
    labels = json.loads((folder / 'resolution-development-v1.json').read_text(encoding='utf-8'))
    if hashlib.sha256((folder / 'development.json').read_bytes()).hexdigest() != labels['source_sha256']:
        raise ValueError('Resolution annotations belong to another corpus')
    families = labels['families']
    if Counter(c['category'] for c in cases) != Counter({k: 2 for k in families}):
        raise ValueError('Unmatched development families')
    for state, eligible, reason in families.values():
        if (state not in RESOLUTION or type(eligible) is not bool or not reason.strip()
                or (eligible and state in ABSTAIN)):
            raise ValueError('Invalid eligibility annotation')
    return cases, labels


def comparison(rows, expected, predicted, classes):
    matrix = {a: {b: 0 for b in classes} for a in classes}
    errors = []
    for row in rows:
        a, b = row[expected], row[predicted]
        if a not in matrix or b not in matrix:
            raise ValueError('Unexpected class')
        matrix[a][b] += 1
        if a != b:
            errors.append(row['id'])
    return dict(accuracy=rate(len(rows)-len(errors), len(rows)), expected_by_predicted=matrix,
                disagreement_ids=errors)


def binary(rows, name):
    expected = 'expected_' + name
    result = comparison(rows, expected, name, ('yes', 'no'))
    for label, a, b in [('false_positive', 'no', 'yes'), ('false_negative', 'yes', 'no')]:
        ids = [r['id'] for r in rows if r[expected] == a and r[name] == b]
        result[label] = dict(rate(len(ids), sum(r[expected] == a for r in rows)), ids=ids)
    return result


def flag(value):
    return 'yes' if value else 'no'


def three_class(email, vendor, clock):
    """Transparent comparator sharing lexical detection, never pipeline decisions."""
    if vendor is None or reference_state(vendor, clock) == 'MISSING':
        return 'HOLD'
    text = normalize_text(f"{email.get('subject', '')}\n{email.get('body', '')}")
    tokens = find_tokens(text)
    accounts = {t.normalized for t in tokens if t.kind == 'account'}
    if len(accounts) > 1 or any(not vendor.account_status(a) for a in accounts):
        return 'HOLD'
    if any(t.kind in ('iban', 'swift', 'ifsc') and
           not vendor.is_known_destination_code(t.kind, t.raw) for t in tokens):
        return 'HOLD'
    action = re.search(r'\b(?:chang\w*|updat\w*|new|replace|switch|route|use|pay|remit)\b', text.text, re.I)
    destination = re.search(r'\b(?:account|acct|bank|iban|ifsc|swift|beneficiary)\b', text.text, re.I)
    if action and destination and not accounts:
        return 'HOLD'
    if (action or any(vendor.account_status(a) != 'current' for a in accounts)
            or reference_state(vendor, clock) != 'CURRENT'):
        return 'REVIEW'
    return 'CLEAR'


def evaluate():
    cases, labels = development()
    vendors = load_vendors(ROOT / 'data/records/vendor_master.json')
    rows, results = [], []
    clock = fixed(DATE)
    for case in cases:
        # Do not pass expected fields, reasons, category, or case ID into any system.
        message = {key: case[key] for key in ('email', 'vendor_id')}
        vendor = vendors.get(message['vendor_id'])
        original = rules_only_normalized(message, vendor).decision if vendor else 'HOLD'
        stronger = three_class(message['email'], vendor, clock)
        result = run_case(message, vendors, extractor_mode='offline', clock=clock)
        results.append(result)
        ctx = result.verification
        state, eligible, _ = labels['families'][case['category']]
        active = state == 'RESOLVED'
        target = case['expected_fields'].get('account_number') if active else None
        if active and not isinstance(target, str):
            raise ValueError('Expected one explicit requested account')
        values = {normalize_value(d.field, d.new_value) for d in result.decision.diffs
                  if d.field == 'account_number' and d.changed}
        matches = active and values == {normalize_value('account_number', target)}
        # Score actual eligibility before checking correctness against the annotations.
        ready = result.decision.attestation_required and ctx.rejection() is None
        rows.append(dict(id=case['id'], expected_gate=case['expected_decision'],
                         normalized=original, three_class=stronger,
                         offline=result.decision.decision, expected_resolution=state,
                         resolution=ctx.destination_resolution,
                         expected_abstention=flag(state in ABSTAIN),
                         abstention=flag(ctx.destination_resolution in ABSTAIN),
                         expected_eligible=flag(eligible), eligible=flag(ready),
                         expected_intent=flag(case['change_requested']),
                         intent=flag(result.extraction.intent == 'change_request'),
                         target_matches=matches if active else None,
                         field_accuracy=extraction_metrics([case], [result])['exact_annotated_field_accuracy']))
    targets = [r for r in rows if r['target_matches'] is not None]
    return dict(version=labels['version'], provenance=labels['provenance'], as_of=DATE,
                rows=rows, extraction=extraction_metrics(cases, results), intent=binary(rows, 'intent'),
                gates={key: dict(comparison(rows, 'expected_gate', key, GATES),
                                 metrics=gate_metrics(cases, [r[key] for r in rows]))
                       for key in ('normalized', 'three_class', 'offline')},
                resolution=comparison(rows, 'expected_resolution', 'resolution', RESOLUTION),
                active_account_match=rate(sum(r['target_matches'] for r in targets), len(targets)),
                abstention=binary(rows, 'abstention'), eligible=binary(rows, 'eligible'),
                eligible_wrong_target=[r['id'] for r in rows if r['eligible']=='yes'
                                       and r['target_matches'] is not True])


if __name__ == '__main__':
    if len(sys.argv) != 1:
        raise SystemExit('Only offline development evaluation is supported.')
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
