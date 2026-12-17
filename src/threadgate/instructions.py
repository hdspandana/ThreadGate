"""Conservative precedence checks over source text, independent of extraction."""
import html
import re

from .compare import DESTINATION_FIELDS, normalize_value

_HISTORY = re.compile(
    r'(?im)^\s*>|<blockquote\b|\b(?:forwarded|forwarding|quoted|superseded|obsolete|'
    r'(?:original|previous|earlier|old|prior|historical|yesterday.s) (?:payment )?'
    r'(?:message|email|instructions?|request|account|bank details)|'
    r'on [^\n]{1,160} wrote:)|^\s*(?:fw|fwd|from|sent|yesterday|history):')
_CANCEL = re.compile(
    r"\b(?:withdraw(?:n|ing)?|withdrew|cancel(?:led|ed|ling|ing)?|retract\w*|rescind\w*|"
    r"revok\w*|void|disregard|ignore (?:my |the |our )?(?:last|previous|above|earlier|prior)|"
    r"no longer (?:valid|use)|(?:do not|don['’]t|never) "
    r"(?:use|send|pay|remit|switch|change|update|transfer)|not (?:valid|authori[sz]ed))\b")
_KEEP = re.compile(
    r'\b(?:unchanged|no changes?|not chang(?:ed|ing)|(?:retain|keep|continue (?:using|with)) '
    r'(?:the |our )?(?:current|existing|original|same))\b')
_ROUTE = re.compile(r'\b(?:pay|route|remit|transfer|switch|replace|use|update|new account)\b')


def explicit_no_change(source):
    text = ' '.join(html.unescape(source).lower().split())
    return bool(_KEEP.search(text) and not _ROUTE.search(text)
                and re.search(r'\b(?:account|bank|payment)\b', text))


def disputed_instruction(source, tokens, vendor, diffs):
    """Never select a winner from mixed instructions or discard quoted evidence."""
    text = html.unescape(source).lower()
    history = _HISTORY.search(text)
    text = re.sub(r'<[^>\n]{1,200}>', ' ', text)
    text = ' '.join(text.split())
    cancel, keep = _CANCEL.search(text), _KEEP.search(text)
    different = any(d.changed and d.field in DESTINATION_FIELDS for d in diffs)
    accounts = set()
    for token in tokens:
        field = 'account_number' if token.kind == 'account' else token.kind
        if field not in DESTINATION_FIELDS:
            continue
        value = normalize_value(field, token.raw)
        if field == 'account_number':
            accounts.add(value)
        different |= value != normalize_value(field, vendor.current(field))
    if different and (cancel or keep):
        # A withdrawal never licenses the quoted target, including when the
        # extractor chose that target and the reference itself is fresh.
        if _ROUTE.search(text[(cancel or keep).end():]):
            return 'DISPUTED'
        if cancel or re.search(r'\b(?:account|bank details|payment details) (?:remains? |is )?unchanged\b', text):
            return 'WITHDRAWN'
        return 'DISPUTED'
    if history and different:
        return 'DISPUTED'
    if len(accounts) > 1:
        return 'DISPUTED'
    if (history or (cancel and accounts)) and _ROUTE.search(text) and re.search(r'\b(?:account|bank|payment)\b', text):
        return 'DISPUTED'
    return None
