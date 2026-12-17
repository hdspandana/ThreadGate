"""Current-day synthetic workflow, isolated from the frozen benchmark clock."""
from copy import deepcopy
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest

from threadgate.attestation import AttestationStore, VerificationContext, VerificationEvent
from threadgate.durable import SQLiteAttestationStore
from threadgate.clock import SystemClock
from threadgate.pipeline import run_case
from threadgate.records import load_cases
from threadgate.workspace import AccessDenied, Conflict, Workspace

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def demo(tmp_path, monkeypatch):
    now = [datetime.now(timezone.utc)]
    monkeypatch.setattr(SystemClock, 'now', lambda self: now[0])
    service = Workspace(tmp_path / 'synthetic.db')
    password = 'fictional-workspace-passphrase'
    service.bootstrap('owner', password, synthetic=True)
    tokens = {'admin': service.login('owner', password)}
    for role in ('analyst', 'verifier', 'auditor'):
        service.create_user(tokens['admin'], role, password, role)
        tokens[role] = service.login(role, password)
    return service, tokens, now


def assign(demo, result):
    service, tokens, _ = demo
    case = service.submit(tokens['analyst'], result)
    service.assign(tokens['analyst'], case, 'verifier', 1)
    c = result.verification
    event = VerificationEvent(str(uuid4()), c.vendor_id, c.request_id, c.destination_digest,
                              c.reference_version, 'verifier', 'now', request_digest=c.request_digest,
                              reference_digest=c.reference_digest, evidence_digest=c.evidence_digest)
    return case, event


def test_dated_snapshot_workflow_and_expiry(demo, case_by_id):
    service, tokens, now = demo
    vendors = service.synthetic_references(tokens['analyst'])
    assert all(v.data['reference_updated_at'] == now[0].date().isoformat() for v in vendors.values())
    for key, expected in [('TG-007', 'CLEAR'), ('TG-012', 'REVIEW'), ('TG-001', 'HOLD')]:
        result = run_case(case_by_id[key], vendors, extractor_mode='offline')
        assert result.decision.decision == expected
        assert result.decision.reference_state == 'CURRENT'
    case, event = assign(demo, result)
    c = result.verification
    assert c.destination_resolution == 'RESOLVED'
    binding = c.preview_binding(case, 2)

    def verify(key=case, actor='verifier', preview=binding, context=c):
        return service.verify(tokens[actor], key, 2, event, context, True, True, True,
                              confirmed_preview=preview)

    with pytest.raises(AccessDenied):
        verify(actor='analyst')
    for other in (c.preview_binding(case, 1), c.preview_binding('another', 2), ''):
        with pytest.raises(Conflict, match='Preview'):
            verify(preview=other)
    source = case_by_id['TG-001']
    changed = dict(source, email=dict(source['email'], subject='Changed subject'))
    with pytest.raises(Conflict):
        verify(context=run_case(changed, vendors, extractor_mode='offline').verification)
    modified = deepcopy(vendors)
    modified[source['vendor_id']].data['display_name'] = 'Updated synthetic reference'
    with pytest.raises(Conflict):
        verify(context=run_case(source, modified, extractor_mode='offline').verification)
    assert verify().accepted
    bundle = service.export_case(tokens['auditor'], case)
    assert bundle['case']['state'] == 'VERIFIED'
    assert len(bundle['verification_receipts']) == 1
    second, _ = assign(demo, result)
    with pytest.raises(Conflict, match='already used'):
        verify(second, preview=c.preview_binding(second, 2))
    now[0] += timedelta(days=91)
    reopened = Workspace(service.path).synthetic_references(tokens['verifier'])
    assert reopened == vendors
    assert run_case(source, reopened, extractor_mode='offline').decision.reference_state == 'STALE'
    with pytest.raises(Conflict, match='expired'):
        verify(second, preview=c.preview_binding(second, 2))
    assert service.get_case(tokens['auditor'], second)['state'] == 'ASSIGNED'


def test_withdrawal_blocks_assignment_abuse_and_stale_event(demo, tmp_path):
    service, tokens, _ = demo
    vendors = service.synthetic_references(tokens['analyst'])
    body = 'Please update the payment destination. Account number: 773344556677.'

    def analyze(text):
        return run_case({'vendor_id': 'V-1001', 'email': {'body': text}}, vendors, extractor_mode='offline')

    original = analyze(body)
    withdrawn = analyze(body + ' We withdraw our request.')
    assert original.verification.rejection() is None
    assert withdrawn.verification.instruction_state == 'WITHDRAWN'
    case, event = assign(demo, withdrawn)
    ctx = withdrawn.verification
    with pytest.raises(AccessDenied):
        service.assign(tokens['auditor'], case, 'verifier', 2)
    for role in ('analyst', 'admin', 'auditor'):
        with pytest.raises(AccessDenied):
            service.verify(tokens[role], case, 2, event, ctx, True, True, True,
                           confirmed_preview=ctx.preview_binding(case, 2))
    for attempted in (original.verification, ctx):
        with pytest.raises(Conflict, match='Unresolved'):
            service.verify(tokens['verifier'], case, 2, event, attempted, True, True, True,
                           confirmed_preview=attempted.preview_binding(case, 2))
    assert service.get_case(tokens['auditor'], case)['state'] == 'ASSIGNED'
    assert not service.export_case(tokens['auditor'], case)['verification_receipts']
    # Present a previously valid event against the withdrawn context first.
    _, old_event = assign(demo, original)
    for store in (AttestationStore(), SQLiteAttestationStore(tmp_path / 'withdrawal.db')):
        assert not store.consume(old_event, ctx).accepted
        assert store.consume(old_event, original.verification).code == 'ATTESTATION_REPLAY'


def test_unresolved_cases_have_no_authorizable_destination(demo, case_by_id):
    service, tokens, _ = demo
    vendors = service.synthetic_references(tokens['analyst'])
    cases = load_cases(ROOT / 'data/assurance/development.json')
    examples = [(c, 'MALFORMED') for c in cases if c['id'].startswith('AS-dev-09-')]
    assert len(examples) == 2
    for source, expected in examples + [(case_by_id['TG-020'], 'MISSING'),
                                        (case_by_id['TG-015'], 'AMBIGUOUS')]:
        result = run_case(source, vendors, extractor_mode='offline')
        c = result.verification
        assert c.destination_resolution == expected
        assert not c.destination_digest
        case, event = assign(demo, result)
        with pytest.raises(Conflict, match='Unresolved'):
            service.verify(tokens['verifier'], case, 2, event, c, True, True, True,
                           confirmed_preview=c.preview_binding(case, 2))
        assert not service.export_case(tokens['auditor'], case)['verification_receipts']


def test_product_repreview_clears_confirmations(demo, case_by_id, monkeypatch):
    from streamlit.testing.v1 import AppTest
    service, tokens, _ = demo
    vendors = service.synthetic_references(tokens['analyst'])
    case, _ = assign(demo, run_case(case_by_id['TG-001'], vendors, extractor_mode='offline'))
    monkeypatch.setenv('THREADGATE_WORKSPACE_DB', service.path)
    app = AppTest.from_file(str(ROOT / 'app/product.py'), default_timeout=30)
    app.session_state['workspace_token'] = tokens['verifier']
    app.run()

    def button(prefix):
        assert not app.exception and not app.error
        return next(b for b in app.button if b.label.startswith(prefix))

    for _ in range(2):
        button('Preview current').click().run()
        checks = [w for w in app.checkbox if w.label.startswith('I ')]
        assert len(checks) == 2 and all(not w.value for w in checks)
        assert button('Re-inspect and record').disabled
        for check in checks:
            check.check()
        app.run()
        assert not button('Re-inspect and record').disabled
    button('Re-inspect and record').click().run()
    assert not app.exception and not app.error
    assert service.get_case(tokens['auditor'], case)['state'] == 'VERIFIED'


def test_legacy_stores_reject_missing_metadata_stale_and_unresolved(demo, case_by_id, tmp_path):
    service, tokens, _ = demo
    vendors = service.synthetic_references(tokens['analyst'])
    result = run_case(case_by_id['TG-001'], vendors, extractor_mode='offline')
    case, event = assign(demo, result)
    c = result.verification
    old = VerificationContext(c.vendor_id, c.request_id, c.destination_digest, c.reference_version)
    contexts = [old, replace(c, reference_state='STALE'), replace(c, reference_state='MISSING'),
                replace(c, reference_version='unversioned'), replace(c, evidence_digest='short')]
    contexts += [replace(c, destination_resolution=value) for value in
                 ('MISSING', 'AMBIGUOUS', 'MALFORMED', '', 'UNKNOWN')]
    contexts += [replace(c, **{key: ''}) for key in
                 ('request_digest', 'destination_digest', 'reference_digest', 'evidence_digest',
                  'vendor_id', 'request_id', 'reference_version', 'reference_state')]
    stores = [AttestationStore(), SQLiteAttestationStore(tmp_path / 'binding.db')]
    for ctx in contexts:
        # Match the bad values on both sides. Equality alone must never suffice.
        attempt = replace(event, event_id=str(uuid4()), vendor_id=ctx.vendor_id,
                          request_id=ctx.request_id, reference_version=ctx.reference_version,
                          request_digest=ctx.request_digest, destination_digest=ctx.destination_digest,
                          reference_digest=ctx.reference_digest, evidence_digest=ctx.evidence_digest)
        for store in stores:
            outcome = store.consume(attempt, ctx)
            assert not outcome.accepted and outcome.consumed
            assert store.consume(attempt, c).code == 'ATTESTATION_REPLAY'
    for key, value in [('attested_by', ''), ('attested_at', ''), ('evidence_digest', '0'*64)]:
        attempt = replace(event, event_id=str(uuid4()), **{key: value})
        for store in stores:
            assert not store.consume(attempt, c).accepted
    for store in stores:
        assert store.consume(event, c).accepted
    assert service.get_case(tokens['auditor'], case)['state'] == 'ASSIGNED'
    assert not service.verify(tokens['verifier'], case, 2, replace(event, evidence_digest=''),
                              c, True, True, True, confirmed_preview=c.preview_binding(case, 2)).accepted
    assert service.get_case(tokens['auditor'], case)['state'] == 'ASSIGNED'


def test_pre_upgrade_workspace_context_requires_reinvestigation(demo, case_by_id):
    import json
    service, tokens, _ = demo
    vendors = service.synthetic_references(tokens['analyst'])
    result = run_case(case_by_id['TG-001'], vendors, extractor_mode='offline')
    case, event = assign(demo, result)
    c = result.verification
    with service._db(write=True) as db:
        legacy = {key: getattr(c, key) for key in ('vendor_id', 'request_id', 'destination_digest',
                                                   'reference_version', 'request_digest', 'reference_digest')}
        db.execute('UPDATE cases SET context=? WHERE id=?', (json.dumps(legacy), case))
    with pytest.raises(Conflict):
        service.verify(tokens['verifier'], case, 2, event, c, True, True, True,
                       confirmed_preview=c.preview_binding(case, 2))
    assert not service.export_case(tokens['auditor'], case)['verification_receipts']
