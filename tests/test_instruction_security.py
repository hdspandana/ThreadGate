from copy import deepcopy
from dataclasses import replace

from threadgate.pipeline import Ablation, run_case
from threadgate.reporting import case_report


def inspect(vendors, body, mode='offline', vendor='V-1001'):
    return run_case({'vendor_id': vendor, 'email': {'body': body}}, vendors, extractor_mode=mode)


def test_precedence_is_independent_of_extractor(vendors):
    request = 'Please update the payment destination. Account number: 773344556677.'
    clean = inspect(vendors, request).verification
    assert clean.instruction_state == 'ACTIVE' and clean.rejection() is None
    simulated = run_case({'vendor_id': 'V-1001', 'email': {'body': request + ' Request withdrawn.'}},
                         vendors, extractor_mode='compromised',
                         ablation=Ablation(disable_destination_scan=True))
    assert simulated.verification.rejection() and not simulated.verification.destination_digest
    for body in (
        request + ' We withdraw this request.',
        'Cancelled: ' + request,
        'Please keep the current account.\n> ' + request,
        'On Tuesday the treasurer wrote:\n' + request,
        '<blockquote>' + request + '</blockquote>',
        'Forwarded message: ' + request + ' Current instruction: account unchanged.',
        'Superseded instructions: ' + request,
        'Use account 881122334455 instead.\n> ' + request,
        'Do not use account number: 773344556677.',
    ):
        for mode in ('offline', 'compromised', 'compromised_quote'):
            result = inspect(vendors, body, mode)
            ctx = result.verification
            assert result.decision.decision == 'HOLD' and result.decision.attestation_required
            assert ctx.instruction_state in ('WITHDRAWN', 'DISPUTED')
            assert ctx.rejection() and not ctx.destination_digest
            assert replace(ctx, destination_digest=clean.destination_digest).rejection()
            assert ctx.request_digest != clean.request_digest
            assert '773344556677' in result.nt.text
            assert any(t.normalized == '773344556677' for t in result.tokens)


def test_vendor_integrity_does_not_erase_destination(vendors):
    body = 'Please update our bank account. Account number: 773344556677.'
    stale = deepcopy(vendors)
    stale['V-1001'].data['reference_updated_at'] = '2020-01-01'
    for records, identity, freshness in (
        ({}, 'UNRESOLVED', 'MISSING'),
        ({'V-1001': vendors['V-1002']}, 'MISMATCH', 'MISSING'),
        (stale, 'MATCHED', 'STALE'),
    ):
        result = inspect(records, body)
        ctx = result.verification
        report = case_report(result)
        assert report['destination_resolution'] == 'RESOLVED'
        assert report['instruction_state'] == 'ACTIVE'
        assert report['reference_state'] == freshness and report['vendor_state'] == identity
        assert not report['verification_eligible'] and ctx.rejection()
        assert result.decision.decision == 'HOLD' and '773344556677' not in str(report)
        if identity != 'MATCHED':
            assert not ctx.destination_digest
            assert replace(ctx, reference_state='CURRENT', reference_version='v1',
                           destination_digest='a'*64).rejection()
    no_change = inspect({}, 'The bank account remains unchanged.').verification
    assert no_change.destination_resolution == 'UNCHANGED' and no_change.rejection()
    assert inspect({}, 'Please update our bank account.').verification.destination_resolution == 'MISSING'
