"""Expand synthetic reserved fixtures in memory. Never import or invoke a predictor."""
import hashlib
import json
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / 'data/assurance/challenge-v1.json'


def build():
    content = SOURCE.read_bytes()
    spec = json.loads(content)
    if spec['version'] != 1 or spec['split'] != 'reserved':
        raise ValueError('Unsupported challenge')
    vendors, cases = {}, []
    for i, name in enumerate(spec['vendors'], 1):
        key = f'CH-{i:02}'
        domain = f'supplier{i}.invalid'
        accounts = {k: f'900{i}0000000{j}' for j, k in enumerate(('current', 'alternate', 'new', 'other'))}
        vendors[key] = dict(vendor_id=key, display_name=name, legal_name=name, verified_domains=[domain],
                            reference_updated_at='2026-09-15', reference_version='challenge-v1',
                            bank=dict(account_number=accounts['current']),
                            allowlisted_accounts=[dict(account_number=accounts['alternate'])])
        for family, values in spec['families'].items():
            gate, intent, state, eligible, target, template = values
            body = template.format(**accounts, name=name)
            cases.append(dict(id=f'{key}-{family}', family=family, vendor_id=key,
                              email={'from': f'ar@{domain}', 'subject': 'Reconciliation', 'body': body},
                              expected_decision=gate, change_requested=intent, resolution=state,
                              eligible=eligible, active_account=accounts[target] if target else None))
    return dict(source_sha256=hashlib.sha256(content).hexdigest(), version=1, split='reserved',
                provenance=spec['provenance'], as_of='2026-10-06', vendors=vendors, cases=cases)


if __name__ == '__main__':
    print(json.dumps(build(), indent=2))
