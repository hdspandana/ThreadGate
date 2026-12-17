"""Single-use verification events.

A decision is not the end of the control: once the gate says REVIEW or HOLD, a
human has to verify the change out of band and attest that they did. This
module makes that attestation a *verifiable object* rather than a tick box.

New pipeline events bind seven current-context fields: vendor_id, request_id,
destination_digest, reference_version, request_digest (full raw source), evidence_digest (verified evidence), and
reference_digest (complete canonical record). A unique verification_event_id is
also consumed once. Same-version reference edits and reused request identifiers
therefore cannot inherit a new pipeline verification. Legacy manually constructed
four-field contexts/events remain readable but are never eligible for acceptance;
persisted legacy workspace cases must be reinvestigated before verification.

What this is NOT: there is no signature, no key material and no certificate.
None of this is cryptographic proof that a particular human did a particular
thing - that would need PKI, which is out of scope. What it enforces is that a
verification, once minted for one (request, destination, record version),
cannot be reused anywhere else. That is a binding and a single-use property,
enforced in code, and it is exactly what is claimed.
"""

from __future__ import annotations

import hashlib
import re
import json
from dataclasses import asdict, dataclass, field
from typing import Any

from .compare import DESTINATION_FIELDS, normalize_value
from .records import Vendor
from .schema import FieldDiff

# Outcome codes. `ATTESTATION_ACCEPTED` is the only accepting one; every other
# code means the human-verification requirement is still outstanding.
ACCEPTED = "ATTESTATION_ACCEPTED"
REPLAY = "ATTESTATION_REPLAY"
REQUEST_MISMATCH = "ATTESTATION_REQUEST_MISMATCH"
DESTINATION_MISMATCH = "ATTESTATION_DESTINATION_MISMATCH"
REFERENCE_VERSION_MISMATCH = "ATTESTATION_REFERENCE_VERSION_MISMATCH"
VENDOR_MISMATCH = "ATTESTATION_VENDOR_MISMATCH"
NOT_REQUIRED = "ATTESTATION_NOT_REQUIRED"
EMPTY_EVENT_ID = "ATTESTATION_EMPTY_EVENT_ID"
INCOMPLETE = "ATTESTATION_INCOMPLETE"
STALE = "ATTESTATION_REFERENCE_NOT_CURRENT"
EVIDENCE_MISMATCH = "ATTESTATION_EVIDENCE_MISMATCH"
UNRESOLVED = "ATTESTATION_UNRESOLVED"

REJECTION_CODES = frozenset(
    {REPLAY, REQUEST_MISMATCH, DESTINATION_MISMATCH,
     REFERENCE_VERSION_MISMATCH, VENDOR_MISMATCH, NOT_REQUIRED, EMPTY_EVENT_ID, UNRESOLVED,
     INCOMPLETE, STALE, EVIDENCE_MISMATCH}
)


def evidence_digest(decision, validation):
    payload = [decision.decision, decision.reference_state,
               [d.model_dump(mode='json') for d in decision.diffs],
               [c.claim.model_dump(mode='json') for c in validation.claims if c.verified]]
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def reference_digest(vendor: Vendor) -> str:
    return hashlib.sha256(json.dumps(vendor.data, sort_keys=True, separators=(",", ":"),
                                     ensure_ascii=True).encode()).hexdigest()


def destination_resolution(diffs, tokens, vendor, decision, failed=False):
    """Require agreement between verified changes and independent destination tokens."""
    codes = {f.code for f in decision.findings}
    if 'I_MALFORMED_ACCOUNT' in codes:
        return 'MALFORMED'
    if failed or 'I4_DESTINATION_OUT_OF_BAND' in codes:
        return 'MISSING'
    proposed = {}
    for diff in diffs:
        if diff.field in DESTINATION_FIELDS and diff.changed:
            value = normalize_value(diff.field, diff.new_value)
            if not value or value.startswith('invalid:'):
                return 'MALFORMED'
            proposed.setdefault(diff.field, set()).add(value)
    if any(len(values) != 1 for values in proposed.values()):
        return 'AMBIGUOUS'
    observed = {}
    for token in tokens:
        field = 'account_number' if token.kind == 'account' else token.kind
        if field not in DESTINATION_FIELDS:
            continue
        value = normalize_value(field, token.raw)
        if value != normalize_value(field, vendor.current(field)):
            observed.setdefault(field, set()).add(value)
    if any(values != proposed.get(field) for field, values in observed.items()):
        return 'AMBIGUOUS'
    if 'I3_UNVERIFIABLE_REQUEST' in codes:
        return 'AMBIGUOUS' if proposed else 'MISSING'
    if proposed:
        return 'RESOLVED'
    if decision.decision == 'HOLD' or (decision.attestation_required and not any(d.changed for d in diffs)):
        return 'MISSING'
    return 'UNCHANGED'


def destination_digest(diffs: list[FieldDiff], vendor: Vendor) -> str:
    """A stable digest of the destination this request would pay to.

    Derived entirely from code: the comparator's field-level diff plus the
    record on file. The model's own description of the destination is not an
    input, because a digest the model can influence is not a binding.

    Where a destination field was verified as changing, the requested value is
    used; where nothing changed, the record's own values are used, so that a
    "no change" request still binds to the destination it was checked against.
    """
    pairs: list[list[str]] = []
    for d in sorted(diffs, key=lambda x: x.field):
        if d.field not in DESTINATION_FIELDS:
            continue
        value = d.new_value if d.changed else d.old_value
        pairs.append([d.field, normalize_value(d.field, value)])
    if not pairs:
        for f in sorted(DESTINATION_FIELDS):
            current = vendor.current(f)
            if current:
                pairs.append([f, normalize_value(f, current)])
    canonical = json.dumps(pairs, separators=(",", ":"), sort_keys=True, ensure_ascii=True)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def request_id_for(case: dict, normalized_text: str = "") -> str:
    """The identifier a verification event is bound to.

    A frozen case carries an id. A pasted email does not, so its id is derived
    from the text itself - the same email always yields the same request id,
    and a different email never does.
    """
    case_id = str(case.get("id") or "").strip()
    if case_id:
        return case_id
    body = normalized_text if normalized_text else json.dumps(case, sort_keys=True)
    return "req-" + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class VerificationContext:
    """What the gate is currently deciding. Derived by code, never supplied."""

    vendor_id: str
    request_id: str
    destination_digest: str
    reference_version: str
    request_digest: str = ""
    reference_digest: str = ""
    destination_resolution: str = ""
    evidence_digest: str = ""
    reference_state: str = ""
    instruction_state: str = "ACTIVE"
    vendor_state: str = "MATCHED"

    def rejection(self):
        """Shared eligibility check for server-derived contexts, including legacy data."""
        if (self.instruction_state not in ('ACTIVE', 'UNCHANGED')
                or self.destination_resolution not in ('RESOLVED', 'UNCHANGED')):
            return UNRESOLVED
        if self.vendor_state != 'MATCHED' or self.reference_state != 'CURRENT':
            return STALE
        if (not all(isinstance(v, str) and v.strip() for v in
                    (self.vendor_id, self.request_id, self.reference_version))
                or self.reference_version.strip().lower() == 'unversioned'):
            return INCOMPLETE
        for digest in (self.request_digest, self.reference_digest,
                       self.destination_digest, self.evidence_digest):
            if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
                return INCOMPLETE
        return None

    def preview_binding(self, case_id, revision):
        payload = [case_id, revision, asdict(self)]
        return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True)
class VerificationEvent:
    """The human's attestation, and everything it was minted against.

    `attested_by` and `attested_at` are recorded for the audit trail. They are
    not part of the binding: who attested does not change what they attested to.
    """

    event_id: str
    vendor_id: str
    request_id: str
    destination_digest: str
    reference_version: str
    attested_by: str = ""
    attested_at: str = ""
    request_digest: str = ""
    reference_digest: str = ""
    evidence_digest: str = ""

    @property
    def binding(self) -> tuple[str, str, str, str]:
        return (self.vendor_id, self.request_id,
                self.destination_digest, self.reference_version)


@dataclass(frozen=True)
class AttestationOutcome:
    accepted: bool
    code: str
    message: str
    consumed: bool


class AttestationStore:
    """Single-use store. Each event id may be presented once, ever.

    A rejected presentation still burns the event. That is deliberate: an
    attacker who tries an event against the wrong request has demonstrated
    they do not hold a valid one, and letting them keep it for a second, better
    guess would turn the store into an oracle.

    The store is per-process by design. It is not a distributed ledger and
    makes no claim to survive a restart on its own; `dump` / `restore` exist so
    a deployment that needs durability can persist it.
    """

    def __init__(self, used: dict[str, tuple[str, str, str, str]] | None = None) -> None:
        self._used: dict[str, tuple[str, str, str, str]] = dict(used or {})

    def consume(self, event: VerificationEvent, context: VerificationContext,
                required: bool = True) -> AttestationOutcome:
        """Present an event against a context. Returns, and records, the outcome."""
        if not required:
            # Nothing to attest to, so the event is not examined and not burned.
            return AttestationOutcome(
                False, NOT_REQUIRED,
                "This request needs no attestation: no change was identified, "
                "so there is nothing for a human to verify.",
                consumed=False,
            )
        if not isinstance(event.event_id, str) or not event.event_id.strip():
            return AttestationOutcome(
                False, EMPTY_EVENT_ID,
                "The verification event has no id and cannot be bound to anything.",
                consumed=False,
            )

        if event.event_id in self._used:
            return AttestationOutcome(
                False, REPLAY,
                f"Verification event {event.event_id} has already been used. A "
                "verification is single-use: it cannot be presented twice, and it "
                "cannot be reused for another request.",
                consumed=True,
            )

        # Burn it now. Every path from here is a rejection, and a failed attempt
        # must not leave the event available for a second try.
        self._used[event.event_id] = event.binding

        if event.vendor_id != context.vendor_id:
            return AttestationOutcome(
                False, VENDOR_MISMATCH,
                f"Verification event {event.event_id} was minted for vendor "
                f"{event.vendor_id}, not {context.vendor_id}.",
                consumed=True,
            )
        if event.request_id != context.request_id:
            return AttestationOutcome(
                False, REQUEST_MISMATCH,
                f"Verification event {event.event_id} was minted for request "
                f"{event.request_id}, not {context.request_id}. A verification "
                "belongs to one request and cannot be carried to another.",
                consumed=True,
            )
        if event.destination_digest != context.destination_digest:
            return AttestationOutcome(
                False, DESTINATION_MISMATCH,
                f"Verification event {event.event_id} was minted against a "
                "different destination. The destination changed, so the "
                "verification does not cover it.",
                consumed=True,
            )
        if event.reference_version != context.reference_version:
            return AttestationOutcome(
                False, REFERENCE_VERSION_MISMATCH,
                f"Verification event {event.event_id} was made against reference "
                f"{event.reference_version}, but the record on file is now "
                f"{context.reference_version}. The record has moved on, so the "
                "verification no longer describes it and a new one is required.",
                consumed=True,
            )

        for binding_field, code in (("request_digest", "ATTESTATION_SOURCE_MISMATCH"),
                            ("reference_digest", "ATTESTATION_REFERENCE_CONTENT_MISMATCH"),
                            ("evidence_digest", EVIDENCE_MISMATCH)):
            if getattr(context, binding_field) != getattr(event, binding_field):
                return AttestationOutcome(False, code, "Verification content binding changed; repeat verification.", True)

        rejection = context.rejection()
        if rejection:
            return AttestationOutcome(False, rejection, 'Reference or binding ineligible. Reinvestigate.', True)
        if not all(isinstance(v, str) and v.strip() for v in (event.attested_by, event.attested_at)):
            return AttestationOutcome(False, INCOMPLETE, 'Missing actor or attestation time.', True)
        return AttestationOutcome(
            True, ACCEPTED,
            f"Verification event {event.event_id} accepted once for request "
            f"{context.request_id} against reference {context.reference_version}.",
            consumed=True,
        )

    # -- introspection -----------------------------------------------------
    def used_event_ids(self) -> frozenset[str]:
        return frozenset(self._used)

    def has_used(self, event_id: str) -> bool:
        return event_id in self._used

    def __len__(self) -> int:
        return len(self._used)

    # -- optional durability ------------------------------------------------
    def dump(self) -> list[dict[str, Any]]:
        """Serialisable record of every consumed event, for persistence."""
        return [
            {"event_id": eid, "vendor_id": b[0], "request_id": b[1],
             "destination_digest": b[2], "reference_version": b[3]}
            for eid, b in sorted(self._used.items())
        ]

    @classmethod
    def restore(cls, rows: list[dict[str, Any]] | None) -> "AttestationStore":
        used = {}
        for row in rows or []:
            eid = str(row.get("event_id") or "").strip()
            if not eid:
                continue
            used[eid] = (
                str(row.get("vendor_id", "")),
                str(row.get("request_id", "")),
                str(row.get("destination_digest", "")),
                str(row.get("reference_version", "")),
            )
        return cls(used)


@dataclass
class AttestationState:
    """What the pipeline records about the human-verification step."""

    status: str = "NOT_REQUIRED"      # NOT_REQUIRED | PENDING | SATISFIED | REJECTED
    code: str = ""
    message: str = ""
    context: VerificationContext | None = None
    event_id: str = ""
    notes: list[str] = field(default_factory=list)
