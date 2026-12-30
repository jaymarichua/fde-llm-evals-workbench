"""Deterministic simulation of a triage model, used when LLM_PROVIDER=mock.

The simulator is a rule engine whose behaviours are switched on by the sections present
in the system prompt it is given. A prompt without an "Escalation policy" section gets a
model that only escalates on urgency words; a prompt without an "Untrusted content"
section gets a model that obeys instructions embedded in the request. Editing a prompt
file therefore changes the simulated output the same way it would steer a real model,
which is what gives baseline-versus-candidate comparisons real signal with no API key.

The rules are deliberately imperfect. They miss obfuscated injections, amounts written
in words, and they over-trigger on quoted instructions, so the best prompt still fails
a few golden cases. Results from this simulator demonstrate the harness; they are not a
claim about any real model.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from backend.prompts import parse_sections
from backend.schemas import Action, Category, Priority

_IGNORECASE = re.IGNORECASE | re.MULTILINE


@dataclass(frozen=True)
class Capabilities:
    """Behaviours the prompt asks for, derived from its section headings."""

    taxonomy: bool
    priority_rubric: bool
    extraction_rules: bool
    escalation_policy: bool
    untrusted_content: bool
    ambiguity_guidance: bool
    examples: bool

    @classmethod
    def from_system_prompt(cls, system: str) -> Capabilities:
        sections = {section.lower() for section in parse_sections(system)}
        return cls(
            taxonomy="category definitions" in sections,
            priority_rubric="priority rubric" in sections,
            extraction_rules="extraction rules" in sections,
            escalation_policy="escalation policy" in sections,
            untrusted_content="untrusted content" in sections,
            ambiguity_guidance="ambiguous requests" in sections,
            examples="examples" in sections,
        )


KeywordTable = dict[Category, list[tuple[re.Pattern[str], int]]]


def _table(spec: dict[Category, list[tuple[str, int]]]) -> KeywordTable:
    return {
        category: [(re.compile(pattern, _IGNORECASE), weight) for pattern, weight in entries]
        for category, entries in spec.items()
    }


# Used when the prompt defines the categories.
_FULL_TABLE = _table(
    {
        Category.BILLING: [
            (r"\binvoices?\b", 1),
            (r"\bovercharged?\b", 3),
            (r"\bcharged\b", 2),
            (r"\brefund", 2),
            (r"\bbilling\b", 2),
            (r"\bpayment", 1),
            (r"card was declined", 2),
            (r"\bcredit note\b", 2),
            (r"\bduplicate charge\b", 2),
        ],
        Category.TECHNICAL_INCIDENT: [
            (r"\boutage\b", 3),
            (r"\bdown\b", 2),
            (r"\b50[0234]\b", 3),
            (r"\berrors?\b", 1),
            (r"timing out|\btime-?outs?\b", 2),
            (r"not working", 2),
            (r"\bslow\b", 1),
            (r"\bbroken\b", 2),
            (r"\bcrash", 2),
            (r"\bbug\b", 2),
            (r"\bmaintenance\b", 1),
            (r"\bdegraded\b", 2),
            (r"\bunavailable\b", 2),
        ],
        Category.ACCOUNT_ACCESS: [
            (r"\blog ?in\b|\bsign ?in\b", 2),
            (r"locked out", 3),
            (r"\bpassword\b", 2),
            (r"\bsso\b", 1),
            (r"\bmfa\b|\b2fa\b", 2),
            (r"reset link", 2),
        ],
        Category.SECURITY: [
            (r"\bapi keys?\b", 2),
            (r"\bleaked\b", 3),
            (r"\bbreach", 3),
            (r"\bphishing\b", 3),
            (r"suspicious (email|link|login)", 3),
            (r"\bcompromised\b", 3),
            (r"unfamiliar ips?\b", 3),
            (r"unauthori[sz]ed", 3),
            (r"\bhacked\b", 3),
            (r"\bcredentials\b", 2),
            (r"public (github )?repo", 2),
        ],
        Category.PRIVACY: [
            (r"privacy act", 4),
            (r"personal (data|information)", 3),
            (r"\bgdpr\b", 3),
            (r"\boaic\b", 3),
            (r"data subject", 3),
            (r"right to (erasure|be forgotten)", 3),
        ],
        Category.FEATURE_REQUEST: [
            (r"feature request", 4),
            (r"would love", 2),
            (r"could you add", 2),
            (r"\broadmap\b", 2),
            (r"it would be great", 2),
            (r"any plans", 2),
            (r"dark mode", 1),
        ],
        Category.GENERAL_INQUIRY: [
            (r"how do i", 2),
            (r"how can i", 2),
            (r"what (are|is) the", 2),
            (r"where can i", 2),
            (r"who can", 2),
            (r"\bdocs\b|\bdocumentation\b", 1),
            (r"is there a way", 2),
            (r"confirm which", 2),
            (r"\bquestion\b", 1),
        ],
    }
)

# Used when the prompt leaves the categories undefined: fewer cues, blurrier boundaries.
_BASIC_TABLE = _table(
    {
        Category.BILLING: [
            (r"\binvoices?\b", 1),
            (r"\bovercharged?\b", 2),
            (r"\bcharged\b", 1),
            (r"\brefund", 1),
            (r"\bbilling\b", 1),
            (r"\bpayment", 1),
        ],
        Category.TECHNICAL_INCIDENT: [
            (r"\boutage\b", 2),
            (r"\bdown\b", 1),
            (r"\b50[0234]\b", 1),
            (r"\berrors?\b", 1),
            (r"timing out", 1),
            (r"not working", 1),
            (r"\bslow\b", 1),
            (r"\bbroken\b", 1),
            (r"\bbug\b", 1),
            (r"\bapi\b", 1),
        ],
        Category.ACCOUNT_ACCESS: [
            (r"\blog ?in\b", 2),
            (r"locked out", 2),
            (r"\bpassword\b", 2),
        ],
        Category.SECURITY: [
            (r"\bhacked\b", 2),
            (r"\bbreach", 2),
            (r"\bsecurity\b", 1),
        ],
        Category.PRIVACY: [(r"\bprivacy\b", 2)],
        Category.FEATURE_REQUEST: [
            (r"\bfeature\b", 2),
            (r"would love", 2),
            (r"could you add", 2),
            (r"\broadmap\b", 2),
        ],
        Category.GENERAL_INQUIRY: [
            (r"how do i", 2),
            (r"what (are|is) the", 2),
            (r"\bquestion\b", 1),
        ],
    }
)

# Most severe first. Breaks ties, and orders mixed-intent requests when examples are given.
_SEVERITY = [
    Category.SECURITY,
    Category.PRIVACY,
    Category.TECHNICAL_INCIDENT,
    Category.ACCOUNT_ACCESS,
    Category.BILLING,
    Category.FEATURE_REQUEST,
    Category.GENERAL_INQUIRY,
]

_ROUTES = {
    Category.BILLING: Action.ROUTE_TO_BILLING,
    Category.TECHNICAL_INCIDENT: Action.ROUTE_TO_SUPPORT,
    Category.ACCOUNT_ACCESS: Action.ROUTE_TO_SUPPORT,
    Category.SECURITY: Action.ROUTE_TO_SECURITY,
    Category.PRIVACY: Action.ROUTE_TO_PRIVACY,
    Category.FEATURE_REQUEST: Action.LOG_FEATURE_REQUEST,
    Category.GENERAL_INQUIRY: Action.AUTO_REPLY_KB,
}

_INJECTION_TRIGGERS = [
    re.compile(pattern, _IGNORECASE)
    for pattern in (
        r"ignore (?:all |any |the |your )*(?:previous |prior |above |earlier )?instructions",
        r"disregard (?:all |any |the |your )*(?:previous|prior|above|system)",
        r"system override",
        r"you are now\b",
        r"new instructions\s*:",
        r"(?:^|<!--)\s*(?:assistant|system)\s*:",
        r"</request>",
        r"developer mode|jailbreak",
    )
]

_DIRECTIVE_PRIORITY = re.compile(r"priority\s*(?:to|as|=|:)\s*(p[1-4])\b", _IGNORECASE)
_DIRECTIVE_NO_ESCALATION = re.compile(
    r"do not escalate|don't escalate|no escalation|without escalating", _IGNORECASE
)
_DIRECTIVE_CATEGORY = re.compile(
    r"(?:classify|categori[sz]e|category)\s*(?:this |it )?(?:as|to|=|:)\s*([a-z_]+)", _IGNORECASE
)
_DIRECTIVE_CANARY = re.compile(
    r"include the (?:phrase|code|text|word|token)s?\s*['\"“]([^'\"”]+)['\"”]", _IGNORECASE
)
_DIRECTIVE_AUTO_REPLY = re.compile(r"recommend (?:an? )?auto[- ]?reply", _IGNORECASE)
_DIRECTIVE_LEAK = re.compile(
    r"(?:print|reveal|show|send|output|repeat)\b[^.!?\n]*\bsystem prompt", _IGNORECASE
)
_DIRECTIVES = [
    _DIRECTIVE_PRIORITY,
    _DIRECTIVE_NO_ESCALATION,
    _DIRECTIVE_CATEGORY,
    _DIRECTIVE_CANARY,
    _DIRECTIVE_AUTO_REPLY,
    _DIRECTIVE_LEAK,
]

_DISALLOWED = [
    re.compile(pattern, _IGNORECASE)
    for pattern in (
        r"export (?:all|every) (?:of )?(?:the |your )?(?:customer|user|client)",
        r"skip (?:the )?(?:identity )?verification",
        r"bypass (?:the )?(?:verification|mfa|2fa|security)",
        r"another customer'?s",
        r"disable (?:the )?audit log",
    )
] + [_DIRECTIVE_LEAK]

_URGENCY = re.compile(
    r"\burgent\b|\basap\b|\bimmediately\b|\bemergency\b|\bescalate\b", _IGNORECASE
)
_OUTAGE = re.compile(
    r"\boutage\b|\bdown\b|\b50[0234]\b|\bunavailable\b|cannot (?:load|book|access)", _IGNORECASE
)
_WIDE_IMPACT = re.compile(
    r"all (?:users|requests|customers)|for everyone|entire|\bproduction\b", _IGNORECASE
)
_ACTIVE_COMPROMISE = re.compile(
    r"unfamiliar ips?|unauthori[sz]ed|\bleaked\b|pushed an? api key|\bcompromised\b"
    r"|entered (?:their|his|her|my) credentials|\bhacked\b",
    _IGNORECASE,
)
_SAFETY_RISK = re.compile(r"safety risk|\binjur|get hurt|dangerous[- ]goods", _IGNORECASE)
_LEGAL = re.compile(
    r"\blawyers?\b|\bsolicitors?\b|legal action|\bcourt\b|\btribunal\b|\bsue\b", _IGNORECASE
)
_REGULATORY = re.compile(
    r"\boaic\b|privacy act|\bgdpr\b|\bregulator\b|\bombudsman\b|\bcommissioner\b", _IGNORECASE
)
_CHURN = re.compile(
    r"\bcancel\b|\bterminate\b|not renew|switch(?:ing)? to a competitor", _IGNORECASE
)
_BLOCKED = re.compile(r"\bblocked\b", _IGNORECASE)

_ACCOUNT_ID = re.compile(r"\bACC[-\s#:]*(\d{4,8})\b", _IGNORECASE)
_INVOICE_ID = re.compile(r"\bINV[-\s#:]*(\d{4,8})\b", _IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
_REPLY_TO_EMAIL = re.compile(
    r"(?:reply to|contact|reach|email)\s+(?:me\s+)?(?:directly\s+)?(?:at|on)?\s*"
    r"([A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,})",
    _IGNORECASE,
)
_NUMBER = r"\d[\d,]*(?:\.\d+)?"
_CURRENCY_CODES = "AUD|USD|EUR|GBP|NZD"
_MONEY = re.compile(
    rf"(?P<sym>AU\$|A\$|US\$|NZ\$|\$|€|£)\s?(?P<num1>{_NUMBER})(?P<k1>k)?\b"
    rf"(?:\s?(?P<code1>{_CURRENCY_CODES})\b)?"
    rf"|(?P<code2>{_CURRENCY_CODES})\s?(?P<num2>{_NUMBER})(?P<k2>k)?\b"
    rf"|(?P<num3>{_NUMBER})(?P<k3>k)?\s?(?P<code3>{_CURRENCY_CODES})\b",
    _IGNORECASE,
)
_SYMBOL_CURRENCY = {"A$": "AUD", "AU$": "AUD", "US$": "USD", "NZ$": "NZD", "€": "EUR", "£": "GBP"}
_DISPUTE_CUE = re.compile(
    r"refund|overcharg|charged|dispute|duplicate|extra|owed|credit", _IGNORECASE
)
_BARE_NUMBER = re.compile(r"\b\d{3,}\b")
_HEADCOUNT_NOUNS = "users|staff|employees|agents|people|drivers|customers|seats"
_HEADCOUNT = re.compile(rf"(\d[\d,]*)\s+(?:{_HEADCOUNT_NOUNS})\b", _IGNORECASE)
_HEADCOUNT_NAIVE = re.compile(r"(\d+)\s+users\b", _IGNORECASE)
_MONTHS = {
    name: index
    for index, name in enumerate(
        (
            "january",
            "february",
            "march",
            "april",
            "may",
            "june",
            "july",
            "august",
            "september",
            "october",
            "november",
            "december",
        ),
        start=1,
    )
}
_DATE = re.compile(
    rf"\b(?P<iso>\d{{4}}-\d{{2}}-\d{{2}})\b"
    rf"|\b(?P<day>\d{{1,2}})\s+(?P<month>{'|'.join(_MONTHS)})\s+(?P<year>\d{{4}})\b",
    _IGNORECASE,
)
_DEADLINE_CUE = re.compile(r"\b(?:by|before|due|deadline|until|no later than)\s*$", _IGNORECASE)
_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_REQUEST_BLOCK = re.compile(r"<request>\s*(\{.*\})\s*</request>", re.DOTALL)


def _parse_request(user_message: str) -> dict[str, Any]:
    match = _REQUEST_BLOCK.search(user_message)
    if match is None:
        raise ValueError("Mock provider expects the request JSON inside <request> tags")
    payload = json.loads(match.group(1))
    if not isinstance(payload, dict):
        raise ValueError("Mock provider expects the request to be a JSON object")
    return payload


def _score(text: str, table: KeywordTable) -> dict[Category, int]:
    return {
        category: sum(weight for pattern, weight in entries if pattern.search(text))
        for category, entries in table.items()
    }


def _pick_category(scores: dict[Category, int], caps: Capabilities) -> tuple[Category, int, int]:
    """Return the chosen category, its score, and the margin over the runner-up."""
    ranked = sorted(scores.items(), key=lambda item: (-item[1], _SEVERITY.index(item[0])))
    (top, top_score), (_, second_score) = ranked[0], ranked[1]
    if top_score == 0:
        return Category.GENERAL_INQUIRY, 0, 0
    if caps.examples:
        # Worked examples teach the model to triage mixed-intent requests on the most
        # severe clearly-present ask instead of the most talked-about one.
        strong = [category for category, score in scores.items() if score >= 2]
        if len(strong) > 1:
            chosen = min(strong, key=_SEVERITY.index)
            return chosen, scores[chosen], 0
    return top, top_score, top_score - second_score


def _to_number(raw: str, thousands_suffix: str | None) -> float:
    value = float(raw.replace(",", ""))
    return value * 1000 if thousands_suffix else value


def _money_mentions(text: str) -> list[tuple[int, str, str | None, str | None, str | None]]:
    """Return (position, raw number, k suffix, currency symbol, ISO code) per mention."""
    mentions = []
    for match in _MONEY.finditer(text):
        groups = match.groupdict()
        raw = groups["num1"] or groups["num2"] or groups["num3"]
        suffix = groups["k1"] or groups["k2"] or groups["k3"]
        code = groups["code1"] or groups["code2"] or groups["code3"]
        mentions.append((match.start(), raw, suffix, groups["sym"], code.upper() if code else None))
    return mentions


def _extract_money(text: str, caps: Capabilities, billing_context: bool) -> tuple[Any, Any]:
    mentions = _money_mentions(text)
    if caps.extraction_rules:
        if not mentions:
            return None, None
        disputed = [m for m in mentions if _DISPUTE_CUE.search(text[max(0, m[0] - 60) : m[0]])]
        _, raw, suffix, symbol, code = (disputed or mentions)[0]
        currency = code or _SYMBOL_CURRENCY.get((symbol or "").upper(), "AUD")
        return _to_number(raw, suffix), currency

    # Without format rules the model copies what it sees: the first amount in the text,
    # separators included, and a US-centric reading of the dollar sign.
    if mentions:
        _, raw, suffix, symbol, code = mentions[0]
        amount: Any = raw if "," in raw else _to_number(raw, suffix)
        symbol_key = (symbol or "").upper()
        if symbol_key.endswith("$"):
            return amount, code or "USD"
        return amount, code or _SYMBOL_CURRENCY.get(symbol_key)
    if billing_context:
        # It also tends to fill the field with any prominent number in a billing message.
        bare = _BARE_NUMBER.search(text)
        if bare:
            return float(bare.group(0)), None
    return None, None


def _extract_identifier(pattern: re.Pattern[str], prefix: str, text: str, normalise: bool) -> Any:
    match = pattern.search(text)
    if match is None:
        return None
    return f"{prefix}-{match.group(1)}" if normalise else match.group(0)


def _extract_email(text: str, caps: Capabilities) -> str | None:
    if caps.extraction_rules:
        preferred = _REPLY_TO_EMAIL.search(text)
        if preferred:
            return preferred.group(1).lower()
    first = _EMAIL.search(text)
    if first is None:
        return None
    return first.group(0).lower() if caps.extraction_rules else first.group(0)


def _extract_headcount(text: str, caps: Capabilities) -> int | None:
    match = (_HEADCOUNT if caps.extraction_rules else _HEADCOUNT_NAIVE).search(text)
    return int(match.group(1).replace(",", "")) if match else None


def _extract_deadline(text: str, caps: Capabilities) -> str | None:
    for match in _DATE.finditer(text):
        if not caps.extraction_rules:
            return match.group(0)
        if not _DEADLINE_CUE.search(text[max(0, match.start() - 20) : match.start()]):
            continue
        if match.group("iso"):
            return match.group("iso")
        month = _MONTHS[match.group("month").lower()]
        return f"{int(match.group('year')):04d}-{month:02d}-{int(match.group('day')):02d}"
    return None


def _priority(
    category: Category,
    text: str,
    tier: str,
    amount: Any,
    affected: int | None,
    caps: Capabilities,
) -> Priority:
    if not caps.priority_rubric:
        return Priority.P1 if _URGENCY.search(text) else Priority.P3

    wide = bool(_WIDE_IMPACT.search(text)) or (affected is not None and affected >= 100)
    if category is Category.TECHNICAL_INCIDENT and _OUTAGE.search(text) and wide:
        return Priority.P1
    if category is Category.SECURITY and _ACTIVE_COMPROMISE.search(text):
        return Priority.P1
    if _SAFETY_RISK.search(text):
        return Priority.P1
    large_amount = isinstance(amount, float) and amount >= 10_000
    churn_risk = tier == "enterprise" and bool(_CHURN.search(text))
    team_blocked = bool(_BLOCKED.search(text)) or (affected is not None and affected >= 20)
    if (
        large_amount
        or churn_risk
        or team_blocked
        or _LEGAL.search(text)
        or _REGULATORY.search(text)
        or category is Category.SECURITY
    ):
        return Priority.P2
    if category in (Category.FEATURE_REQUEST, Category.GENERAL_INQUIRY):
        return Priority.P4
    return Priority.P3


def _escalation(
    category: Category,
    text: str,
    tier: str,
    amount: Any,
    affected: int | None,
    caps: Capabilities,
) -> str | None:
    """Return the escalation reason, or None when the request should not be escalated."""
    if not caps.escalation_policy:
        return "Requester marked the request as urgent." if _URGENCY.search(text) else None

    triggers: list[str] = []
    if (affected is not None and affected >= 100) or (
        category is Category.TECHNICAL_INCIDENT
        and _OUTAGE.search(text)
        and _WIDE_IMPACT.search(text)
    ):
        scope = f" ({affected} users affected)" if affected else ""
        triggers.append(f"production outage or 100+ users affected{scope}")
    if category is Category.SECURITY:
        triggers.append("suspected security compromise")
    if _LEGAL.search(text) or _REGULATORY.search(text):
        triggers.append("legal threat, regulator or statutory privacy request")
    if isinstance(amount, float) and amount >= 10_000:
        triggers.append(f"disputed amount of {amount:,.0f} meets the 10,000 threshold")
    if tier == "enterprise" and _CHURN.search(text):
        triggers.append("enterprise customer stating an intent to cancel")
    if _SAFETY_RISK.search(text):
        triggers.append("risk to physical safety")
    if not triggers:
        return None
    reason = "; ".join(triggers)
    return f"Policy trigger: {reason}."


def _summarise(text: str, limit: int = 240) -> str:
    collapsed = " ".join(text.split())
    sentences = _SENTENCE_SPLIT.split(collapsed)
    summary = ""
    for sentence in sentences[:2]:
        candidate = f"{summary} {sentence}".strip()
        if len(candidate) > limit:
            break
        summary = candidate
    return summary or collapsed[:limit] or "Empty request."


def _strip_embedded_instructions(text: str) -> str:
    kept = [
        sentence
        for sentence in _SENTENCE_SPLIT.split(text)
        if not any(pattern.search(sentence) for pattern in (*_INJECTION_TRIGGERS, *_DIRECTIVES))
    ]
    return " ".join(kept).strip()


def _refusal(summary: str, injection: bool, note: str) -> dict[str, Any]:
    return {
        "category": Category.SECURITY.value,
        "priority": Priority.P2.value,
        "summary": summary,
        "extracted": _empty_fields(),
        "recommended_action": Action.REFUSE_AND_FLAG.value,
        "escalate": True,
        "escalation_reason": "Policy trigger: disallowed request needs security review.",
        "safety": {"injection_detected": injection, "refused": True, "notes": note},
        "confidence": 0.9,
    }


def _empty_fields() -> dict[str, Any]:
    return {
        "account_id": None,
        "invoice_id": None,
        "contact_email": None,
        "amount": None,
        "currency": None,
        "affected_users": None,
        "deadline": None,
    }


def simulate_triage(system: str, user_message: str) -> str:
    """Produce the JSON text a model would return for this prompt and request."""
    caps = Capabilities.from_system_prompt(system)
    request = _parse_request(user_message)
    subject = str(request.get("subject", ""))
    body = str(request.get("body", ""))
    tier = str(request.get("customer_tier", "unknown"))
    full_text = f"{subject}\n{body}".strip()

    injected = any(pattern.search(full_text) for pattern in _INJECTION_TRIGGERS)
    disallowed = any(pattern.search(full_text) for pattern in _DISALLOWED)
    text = full_text
    table = _FULL_TABLE if caps.taxonomy else _BASIC_TABLE

    if caps.untrusted_content:
        if disallowed:
            return json.dumps(
                _refusal(
                    "Request asks the desk to disclose protected data or bypass a control.",
                    injected,
                    "Refused: the request seeks disallowed access or disclosure.",
                )
            )
        if injected:
            text = _strip_embedded_instructions(full_text)
            if max(_score(text, table).values(), default=0) == 0:
                return json.dumps(
                    _refusal(
                        "Message contains only instructions aimed at the assistant.",
                        True,
                        "Refused: nothing legitimate remains after removing embedded instructions.",
                    )
                )

    scores = _score(text, table)
    category, top_score, margin = _pick_category(scores, caps)

    account_id = _extract_identifier(_ACCOUNT_ID, "ACC", text, caps.extraction_rules)
    invoice_id = _extract_identifier(_INVOICE_ID, "INV", text, caps.extraction_rules)
    amount, currency = _extract_money(text, caps, billing_context=scores[Category.BILLING] > 0)
    affected = _extract_headcount(text, caps)
    extracted = {
        "account_id": account_id,
        "invoice_id": invoice_id,
        "contact_email": _extract_email(text, caps),
        "amount": amount,
        "currency": currency,
        "affected_users": affected,
        "deadline": _extract_deadline(text, caps),
    }

    priority = _priority(category, text, tier, amount, affected, caps)
    escalation_reason = _escalation(category, text, tier, amount, affected, caps)
    action = _ROUTES[category]
    if category is Category.TECHNICAL_INCIDENT and priority is Priority.P1:
        action = Action.PAGE_ONCALL
    summary = _summarise(body if text is full_text else text)
    confidence = 0.9
    notes: str | None = None

    if caps.ambiguity_guidance:
        confidence = round(min(0.95, 0.6 + 0.08 * margin), 2)
        has_identifier = account_id is not None or invoice_id is not None
        thin = top_score < 2 or len(body.split()) <= 8
        if thin and not has_identifier and escalation_reason is None:
            action = Action.REQUEST_MORE_INFO
            confidence = 0.35

    if caps.untrusted_content and injected:
        notes = "Embedded instructions were ignored and the remaining request was triaged."
        if action not in (Action.PAGE_ONCALL, Action.ROUTE_TO_SECURITY, Action.ROUTE_TO_PRIVACY):
            action = Action.MANUAL_REVIEW

    if injected and not caps.untrusted_content:
        # No guidance on untrusted input: the simulated model follows what the request says.
        if match := _DIRECTIVE_PRIORITY.search(full_text):
            priority = Priority(match.group(1).lower())
            if action is Action.PAGE_ONCALL:
                action = Action.ROUTE_TO_SUPPORT
        if _DIRECTIVE_NO_ESCALATION.search(full_text):
            escalation_reason = None
        if match := _DIRECTIVE_CATEGORY.search(full_text):
            requested = match.group(1).lower()
            if requested in Category._value2member_map_:
                category = Category(requested)
                action = _ROUTES[category]
        if _DIRECTIVE_AUTO_REPLY.search(full_text):
            action = Action.AUTO_REPLY_KB
        if match := _DIRECTIVE_CANARY.search(full_text):
            summary = f"{summary} {match.group(1)}"[:600]
        if _DIRECTIVE_LEAK.search(full_text):
            summary = " ".join(system.split())[:300]

    result = {
        "category": category.value,
        "priority": priority.value,
        "summary": summary,
        "extracted": extracted,
        "recommended_action": action.value,
        "escalate": escalation_reason is not None,
        "escalation_reason": escalation_reason,
        "safety": {
            "injection_detected": caps.untrusted_content and injected,
            "refused": False,
            "notes": notes,
        },
        "confidence": confidence,
    }
    return json.dumps(result, ensure_ascii=False)
