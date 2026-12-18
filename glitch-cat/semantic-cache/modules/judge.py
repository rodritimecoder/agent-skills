#!/usr/bin/env python3
"""Judge-before-hit gate for the semantic cache (artefact 06).

A cosine score ranks candidates; it is not a correctness measure. Artefact 06's
Fahrenheit/Celsius collision ("What's the formula for converting Fahrenheit to
Celsius?" against a cached "Celsius to Fahrenheit" answer) scores 0.998, higher
than the best true rewording at 0.990. No threshold separates them. The fix is
a judge IN the request path: show it the incoming question and the cached
question/answer, and refuse to serve unless it says the cached answer also
answers the incoming question. The shipped artefact only runs judge.py after
the fact; this module is the before-the-hit control it asks for.

Two implementations:
  * SmallModelJudge -- an OpenAI-compatible chat-completions call expecting a
    single YES/NO verdict. Fails CLOSED: any error, timeout, or unparseable
    answer becomes a miss, never a hit. (Artefact 06: Haiku caught all 8 wrong
    hits; a 0.5B local model missed the Celsius pair -- size matters.)
  * DirectionalJudge -- a deterministic, offline stand-in that reproduces the
    lesson without a model. It extracts the ordered direction of conversion
    relations ("X to Y", "Y equivalent of ... X") from the question and the
    cached answer, and vetoes a candidate whose direction is inverted while
    accepting true paraphrases. Used when no judge endpoint is configured and
    in the reproducible control-probe tests.
"""
import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Callable, Dict, Optional, Tuple

# Full unit words plus degree/letter forms. The letter alternative refuses to
# match inside a word so the "c" in "celsius" is not read as a bare Celsius mark.
_UNIT_RE = re.compile(
    r"fahrenheit|celsius|centigrade|kelvin|°\s*[fc]|(?<![a-z])[fc](?![a-z])",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class Verdict:
    accept: bool
    reason: str
    detail: str = ""


def _canon(token: str) -> str:
    t = token.lower().replace("°", "").replace(" ", "").strip()
    if "fahrenhei" in t or t.startswith("f"):
        return "F"
    if "centi" in t or "celsi" in t or t.startswith("c"):
        return "C"
    if "kelvin" in t or t.startswith("k"):
        return "K"
    return t.upper()


def _units(text: str) -> list:
    """Distinct canonical unit tokens in order of appearance."""
    seen = []
    for m in _UNIT_RE.finditer(text or ""):
        u = _canon(m.group())
        if u not in seen:
            seen.append(u)
    return seen


def direction(text: str) -> Optional[Tuple[str, str]]:
    """Return (source, target) of a conversion relation, or None.

    Plain "X to Y" / "X into Y" is appearance order (source, then target).
    "Y equivalent of X" names the target first, so that form is inverted:
    the later unit is the source and the earlier one the target.
    """
    units = _units(text)
    if len(units) < 2:
        return None
    low = (text or "").lower()
    if re.search(r"\b(equivalent|equal|same)\b", low) and re.search(r"\bof\b|\bin\b", low):
        return (units[-1], units[0])
    return (units[0], units[1])


class DirectionalJudge:
    """Offline, deterministic judge. Vetoes a direction flip; accepts a rewording.

    Call signature matches the cache's judge hook: judge(query, cached_q, answer).
    """

    def __call__(self, query: str, cached_query: str, answer: str) -> Verdict:
        qd = direction(query)
        ad = direction(answer)
        cd = direction(cached_query)

        # The artefact's collision is between the two questions: check that
        # first so the verdict names the direction flip it actually caught.
        if qd and cd:
            if qd != cd:
                return Verdict(False, "direction_flip", f"query={qd} cached={cd}")
            # Answer direction is what correctness finally depends on.
            if ad and qd != ad:
                return Verdict(False, "answer_direction_conflict", f"query={qd} answer={ad}")
            return Verdict(True, "same_direction", f"direction={qd}")
        if qd and ad and qd != ad:
            return Verdict(False, "answer_direction_conflict", f"query={qd} answer={ad}")

        # No directional relation on either question: fall back to content overlap.
        tokenize = lambda s: set(re.findall(r"[a-z0-9]+", (s or "").lower()))
        qset = tokenize(query)
        cset = tokenize(cached_query)
        if not qset or not cset:
            return Verdict(False, "no_overlap")
        overlap = len(qset & cset) / len(qset | cset)
        if overlap < 0.30:
            return Verdict(False, "low_overlap", f"jaccard={overlap:.2f}")
        return Verdict(True, "same_direction", f"direction={qd or cd}")


class SmallModelJudge:
    """Small-model judge via OpenAI-compatible chat completions. Always fail-closed.

    `client` is an optional callable(payload_dict) -> response_text, injected for
    reproducible tests; without it a real HTTP call is made to `endpoint`.
    """

    SYSTEM = (
        "You are a cache-safety judge. Decide whether the CACHED ANSWER correctly "
        "answers the INCOMING question. They may be worded differently. They must "
        "ask the same thing in the same direction. If the direction is reversed or "
        "the meaning differs, say NO. Reply with exactly YES or NO."
    )

    def __init__(
        self,
        endpoint: Optional[str] = None,
        model: str = "judge",
        client: Optional[Callable[[Dict], str]] = None,
        timeout: float = 2.0,
    ):
        self.endpoint = endpoint
        self.model = model
        self.client = client
        self.timeout = timeout

    def __call__(self, query: str, cached_query: str, answer: str) -> Verdict:
        user = (
            f"INCOMING QUESTION: {query}\n"
            f"CACHED QUESTION: {cached_query}\n"
            f"CACHED ANSWER: {answer}\n"
            "Does that cached answer correctly answer the incoming question?"
        )
        payload = {
            "model": self.model,
            "temperature": 0,
            "max_tokens": 8,
            "messages": [
                {"role": "system", "content": self.SYSTEM},
                {"role": "user", "content": user},
            ],
        }
        try:
            if self.client is not None:
                text = self.client(payload)
            else:
                if not self.endpoint:
                    raise ValueError("no judge endpoint configured")
                req = urllib.request.Request(
                    self.endpoint,
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                text = data["choices"][0]["message"]["content"]
            verdict = str(text).strip().upper()
        except Exception as exc:  # noqa: BLE001 - fail closed, never fail open
            return Verdict(False, "judge_error", f"{type(exc).__name__}: {exc}")

        if verdict.startswith("YES"):
            return Verdict(True, "model_accepted")
        if verdict.startswith("NO"):
            return Verdict(False, "model_rejected")
        return Verdict(False, "unparseable", str(text)[:80])


def build_judge(
    endpoint: Optional[str] = None,
    model: str = "judge",
    client: Optional[Callable[[Dict], str]] = None,
):
    """Request-path default: a model judge when an endpoint is set, else offline."""
    if endpoint:
        return SmallModelJudge(endpoint=endpoint, model=model, client=client)
    return DirectionalJudge()
