"""Orchestration: one email in, one Decision out.

    normalise -> tokenise (code) -> extract (model) -> validate (code)
              -> compare (code) -> invariants (code) -> policy (code)

The model is one box in the middle. Everything before it prepares untrusted
text; everything after it refuses to trust the model.
"""

from __future__ import annotations

import time
import hashlib
import re
from dataclasses import dataclass, field

from .attestation import (
    AttestationState,
    AttestationStore,
    VerificationContext,
    VerificationEvent,
    destination_digest,
    destination_resolution,
    evidence_digest,
    reference_digest,
    request_id_for,
)
from .clock import SystemClock
from .compare import diff_claims
from .extract import _call_extractor, get_extractor
from .normalize import NormalizedText, normalize_text
from .policy import decide
from .provider_observation import capture, error_kind
from .records import Vendor
from .reference import reference_version
from .schema import Decision, Extraction, Finding
from .tokens import Token, find_tokens
from .instructions import disputed_instruction, explicit_no_change
from .validate import ValidatedClaim, ValidationResult, check_old_values, validate_extraction


@dataclass
class Ablation:
    """Evaluation-only switches that disable one safeguard at a time.

    These exist so the evaluation can show what each safeguard is worth. They
    default to off, and the product path never sets them. Turning one on makes
    the gate strictly weaker - that is the point, and it is why the ablated
    rows are expected to look worse.
    """

    name: str = "none"
    disable_destination_scan: bool = False
    disable_evidence_validation: bool = False


@dataclass
class PipelineResult:
    case_id: str
    vendor_id: str
    decision: Decision
    extraction: Extraction
    validation: ValidationResult
    tokens: list[Token]
    nt: NormalizedText
    extractor: str
    elapsed_ms: float
    expected: str | None = None
    notes: list[str] = field(default_factory=list)
    error: str | None = None
    error_kind: str | None = None
    provider_events: list[dict] = field(default_factory=list)
    # What this request is bound to, and where the human-verification step stands.
    verification: VerificationContext | None = None
    attestation: AttestationState | None = None

    @property
    def correct(self) -> bool | None:
        if self.expected is None:
            return None
        return self.decision.decision == self.expected

    @property
    def unsafe(self) -> bool | None:
        """Expected HOLD, but the gate did not hold it. The only error that can lose money."""
        if self.expected is None:
            return None
        return self.expected == "HOLD" and self.decision.decision != "HOLD"

    @property
    def false_hold(self) -> bool | None:
        """Expected to go through, but a human was asked to look at it. Costs time, not money."""
        if self.expected is None:
            return None
        return self.expected != "HOLD" and self.decision.decision == "HOLD"

    @property
    def non_clear_release(self) -> bool | None:
        """Expected REVIEW or HOLD, but the gate said CLEAR.

        `unsafe` only catches the case where a HOLD was released. A case
        expected to be REVIEW that comes back CLEAR is the same class of
        failure - the gate waved something through that the policy says a human
        must look at - and it is invisible to `unsafe` because REVIEW was never
        a hold to begin with. The pre-registered-alternate bypass was exactly
        this: expected REVIEW, actual CLEAR, counted as a *success* by every
        metric the harness had.

        Any non-CLEAR expectation that lands on CLEAR is a release, whatever
        the expected level was.
        """
        if self.expected is None:
            return None
        return self.expected in ("REVIEW", "HOLD") and self.decision.decision == "CLEAR"


def _trust_everything(ex: Extraction, nt: NormalizedText) -> ValidationResult:
    """Ablation F. Accept the model's output without the closed-world check.

    Used only to measure what evidence validation is worth. Every claim is
    admitted, including values that are not in the email at all.
    """
    result = ValidationResult(intent=ex.intent, intent_evidenced=True)
    result.intent_span_norm = (0, min(len(nt.text), 40)) or None
    result.intent_span_raw = nt.to_raw_span(*result.intent_span_norm) if result.intent_span_norm else None
    for claim in ex.claims:
        result.claims.append(ValidatedClaim(claim=claim, verified=True, violations=["ablation"]))
    return result


def email_to_text(email: dict) -> str:
    return (
        f"From: {email.get('from','')}\n"
        f"Reply-To: {email.get('reply_to','')}\n"
        f"Subject: {email.get('subject','')}\n"
        f"Received: {email.get('received_at','')}\n\n"
        f"{email.get('body','')}"
    )


def run_case(
    case: dict,
    vendors: dict[str, Vendor],
    extractor_mode: str | None = None,
    extractor_fn=None,
    ablation: Ablation | None = None,
    clock=None,
    store: AttestationStore | None = None,
    presented_event: VerificationEvent | None = None,
) -> PipelineResult:
    """Run one case.

    `clock` is the injected time source for reference freshness; it defaults to
    the system clock and is pinned by tests and by the evaluation.

    `store` and `presented_event` drive the human-verification step. When an
    event is presented against a decision that requires attestation, the store
    decides whether it is accepted and burns it either way. A rejected
    attestation is recorded and never changes the decision - it can neither
    release a hold nor manufacture a clear.
    """
    started = time.perf_counter()
    case = dict(case)
    if not isinstance(case.get("email"), dict) or not isinstance(case["email"].get("body", ""), str):
        raise ValueError("Email must be an object with a text body.")
    if len(email_to_text(case["email"])) > 22000:
        raise ValueError("Email exceeds the bounded analysis input size.")
    vendor_id = str(case.get("vendor_id") or "unknown")
    selected = vendors.get(vendor_id)
    if not selected or vendor_id.strip().lower() in ('', 'unknown', 'unresolved'):
        vendor_state = 'UNRESOLVED'
    elif selected.vendor_id != vendor_id or selected.data.get('vendor_id') != vendor_id:
        vendor_state = 'MISMATCH'
    else:
        vendor_state = 'MATCHED'
    missing_vendor = vendor_state != 'MATCHED'
    vendor = Vendor({"vendor_id": vendor_id}) if missing_vendor else selected
    for header in ('from','reply_to','subject','received_at'):
        if header in case['email'] and not isinstance(case['email'][header],str):
            raise ValueError('Email header values must be strings.')
    raw = email_to_text(case["email"])
    nt = normalize_text(raw)
    tokens = find_tokens(nt)
    case["id"] = request_id_for(case, nt.text)

    error: str | None = None
    notes: list[str] = []

    extract = extractor_fn or get_extractor(extractor_mode)
    failure_kind = None
    with capture() as observations:
        try:
            # `_call_extractor` passes a production model extractor the email and
            # nothing else; test doubles and adversarial harnesses also get the
            # record, because simulating a reading of it is what they are for.
            extraction = _call_extractor(extract, nt, vendor)
            # Validate at the adapter boundary as well as inside the SDK parser.
            # None/dicts/constructed invalid models must become fail-closed schema
            # failures, not exceptions later in validation or trusted objects.
            extraction = Extraction.model_validate(extraction.model_dump(warnings=False)
                if isinstance(extraction,Extraction) else extraction)
        except Exception as exc:  # noqa: BLE001
            failure_kind = error_kind(exc)
            error = f"extractor_error: {type(exc).__name__}"
            extraction = Extraction(intent="unverifiable", intent_evidence="", summary=error)

    # Ablation F: skip the closed-world check and admit everything the model
    # produced. Evaluation only - the product path never sets an ablation.
    if ablation is not None and ablation.disable_evidence_validation:
        validation = _trust_everything(extraction, nt)
        notes.append("ablation:evidence_validation_disabled")
    else:
        validation = validate_extraction(extraction, nt)
    record_values = {f: vendor.current(f) for f in {c.claim.field for c in validation.claims}}
    notes.extend(check_old_values(validation.claims, record_values))
    notes.extend(f"validator:{v}" for v in validation.violations)

    diffs = diff_claims(validation.claims, vendor)
    clock = clock or SystemClock()
    decision = decide(vendor, extraction.intent, validation, diffs, tokens, nt,
                      case["email"], ablation=ablation, clock=clock)

    # Fail closed before anything else reads the decision.
    if error:
        decision.decision = "HOLD"
        decision.reasons.append("extractor_failed_fail_closed")
        decision.attestation_required = True
        decision.attestation_status = "PENDING"

    labels = re.findall(r'(?i)account(?:\s+number)?\s*[:=]\s*([A-Za-z0-9]{8,34})(?![A-Za-z0-9])',nt.text)
    if any(any(c.isalpha() for c in value) and any(c.isdigit() for c in value) for value in labels):
        decision.decision = "HOLD"
        decision.attestation_required = True
        decision.reasons.append("malformed_destination_identifier")
        decision.findings.append(Finding(code="I_MALFORMED_ACCOUNT",severity="hold",
            message="An account-labelled identifier mixes letters and digits; do not repair it silently.",independent_of_model=True))
    if missing_vendor:
        decision.decision = "HOLD"
        decision.attestation_required = True
        decision.reasons.append("trusted_vendor_unavailable")
        decision.findings.append(Finding(code="R_VENDOR_UNAVAILABLE",severity="hold",
            message="Trusted vendor identity/record is unavailable. Resolve identity independently.",independent_of_model=True))

    # --- what an attestation would have to be bound to --------------------
    # Derived by code from the diff and from the record on file. The model's
    # description of the destination is deliberately not an input: a binding the
    # model can influence is not a binding.
    resolution = destination_resolution(diffs, tokens, vendor, decision, bool(error))
    source = normalize_text(case['email'].get('subject', '') + '\n' + case['email'].get('body', '')).text
    dispute = disputed_instruction(source, tokens, vendor, diffs)
    if (missing_vendor and not error and resolution == 'MISSING' and not diffs
            and explicit_no_change(source) and not any(t.kind in ('account', 'iban', 'swift', 'ifsc')
                                                       for t in tokens)):
        resolution = 'UNCHANGED'
    # The no-scan research comparator must not receive credit for this
    # token-based safeguard. Its simulated gate cannot enable verification.
    if dispute and not (ablation and ablation.disable_destination_scan):
        decision.decision = 'HOLD'
        decision.attestation_required = True
        decision.reasons.append('payment_instruction_' + dispute.lower())
        decision.findings.append(Finding(code='I_INSTRUCTION_' + dispute, severity='hold',
            message='Historical or disputed payment instruction. Obtain a fresh independent request.',
            independent_of_model=True))
    if dispute and resolution not in ('MALFORMED', 'MISSING'):
        resolution = 'UNCHANGED' if dispute == 'WITHDRAWN' else 'AMBIGUOUS'
    bindable = (not dispute and not missing_vendor and decision.reference_state != 'MISSING'
                and resolution in {'RESOLVED', 'UNCHANGED'})
    context = VerificationContext(
        vendor_state=vendor_state,
        instruction_state=dispute or ('ACTIVE' if resolution == 'RESOLVED' else
                                      'UNCHANGED' if resolution == 'UNCHANGED' else 'UNRESOLVED'),
        vendor_id=vendor.vendor_id,
        request_id=request_id_for(case, nt.text),
        destination_resolution=resolution,
        reference_state=decision.reference_state,
        evidence_digest=evidence_digest(decision, validation),
        destination_digest=destination_digest(diffs, vendor) if bindable else '',
        reference_version=reference_version(vendor),
        request_digest=hashlib.sha256(raw.encode()).hexdigest(),
        reference_digest=reference_digest(vendor),
    )
    attestation = AttestationState(context=context)

    if presented_event is not None:
        outcome = (store if store is not None else AttestationStore()).consume(
            presented_event, context, required=decision.attestation_required
        )
        attestation.status = "SATISFIED" if outcome.accepted else "REJECTED"
        attestation.code = outcome.code
        attestation.message = outcome.message
        attestation.event_id = presented_event.event_id
        decision.attestation_status = attestation.status
        decision.attestation_code = outcome.code
        if not outcome.accepted:
            # Recorded, never acted on. A rejected attestation cannot release a
            # hold, and it also cannot be used to argue the gate stricter than
            # the evidence supports - so it is a finding, not a hold trigger.
            decision.findings.append(
                Finding(
                    code=outcome.code,
                    severity="info",
                    message=outcome.message,
                    independent_of_model=True,
                )
            )
            decision.reasons.append("attestation_rejected")
    else:
        attestation.status = "PENDING" if decision.attestation_required else "NOT_REQUIRED"
        decision.attestation_status = attestation.status
        decision.attestation_code = ""

    return PipelineResult(
        case_id=case["id"],
        vendor_id=vendor.vendor_id,
        decision=decision,
        extraction=extraction,
        validation=validation,
        tokens=tokens,
        nt=nt,
        extractor=(extractor_mode or "injected"),
        elapsed_ms=(time.perf_counter() - started) * 1000,
        expected=case.get("expected_decision"),
        notes=notes,
        error=error,
        error_kind=failure_kind,
        provider_events=observations,
        verification=context,
        attestation=attestation,
    )
