"""Local PII detection and redaction engine (no network, no heavy models).

Layered approach, tuned for precision so normal questions are not mangled:
  1. High-precision patterns (e-mail, URLs with credentials, API keys/tokens, private keys, IPs).
  2. Pattern + checksum validation (credit cards: Luhn, Aadhaar: Verhoeff, IBAN: mod-97, US SSN rules,
     India PAN format) so random digit strings are not flagged.
  3. Context scoring: ambiguous numbers (phones, postal codes, DOB) are only flagged next to cues
     such as "phone", "call", "dob", "pin code" or with strong formatting (+country code, separators).
  4. Person names via cues ("my name is", titles like Dr./Mr., "name:") because no offline NER model
     is assumed. A heavier NER (e.g. Presidio/spaCy) can be plugged in later via `extra_detectors`.

Overlaps are resolved by priority, then length. Output modes:
  * placeholder: "<EMAIL_1>" (consistent, reversible with `restore`)
  * remove:      value replaced by a space (best for web-search queries, where placeholders are noise)
  * mask:        "[REDACTED]"
"""
import re
from dataclasses import dataclass, field
from typing import Callable, Dict, Iterable, List, Optional, Tuple

# Severity classes. "critical" data must never leave the machine, even redacted context is suspicious.
CRITICAL = {"CREDIT_CARD", "SSN", "AADHAAR", "API_KEY", "PASSWORD", "PRIVATE_KEY", "URL_CREDENTIALS", "IBAN"}
HIGH = {"EMAIL", "PHONE", "PAN", "DOB", "ADDRESS"}

# Lower number = wins overlaps.
_PRIORITY = {
    "PRIVATE_KEY": 0, "API_KEY": 1, "PASSWORD": 1, "URL_CREDENTIALS": 1, "CREDIT_CARD": 2, "IBAN": 2,
    "AADHAAR": 3, "SSN": 3, "PAN": 4, "EMAIL": 5, "DOB": 6, "PHONE": 7, "ADDRESS": 8,
    "IP_ADDRESS": 9, "USER_PATH": 9, "COORDINATES": 9, "PERSON": 10,
}


@dataclass(frozen=True)
class Finding:
    type: str
    start: int
    end: int
    text: str
    score: float = 0.9

    @property
    def severity(self) -> str:
        if self.type in CRITICAL:
            return "critical"
        if self.type in HIGH:
            return "high"
        return "medium"


@dataclass
class Redaction:
    text: str
    findings: List[Finding] = field(default_factory=list)
    mapping: Dict[str, str] = field(default_factory=dict)  # placeholder -> original

    @property
    def changed(self) -> bool:
        return bool(self.findings)

    @property
    def has_critical(self) -> bool:
        return any(f.severity == "critical" for f in self.findings)

    def summary(self) -> Dict[str, int]:
        out: Dict[str, int] = {}
        for f in self.findings:
            out[f.type] = out.get(f.type, 0) + 1
        return out


# ----------------------------------------------------------------------------- checksums
def luhn_valid(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2 == 1:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


_VD = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 2, 3, 4, 0, 6, 7, 8, 9, 5], [2, 3, 4, 0, 1, 7, 8, 9, 5, 6],
    [3, 4, 0, 1, 2, 8, 9, 5, 6, 7], [4, 0, 1, 2, 3, 9, 5, 6, 7, 8], [5, 9, 8, 7, 6, 0, 4, 3, 2, 1],
    [6, 5, 9, 8, 7, 1, 0, 4, 3, 2], [7, 6, 5, 9, 8, 2, 1, 0, 4, 3], [8, 7, 6, 5, 9, 3, 2, 1, 0, 4],
    [9, 8, 7, 6, 5, 4, 3, 2, 1, 0],
]
_VP = [
    [0, 1, 2, 3, 4, 5, 6, 7, 8, 9], [1, 5, 7, 6, 2, 8, 3, 0, 9, 4], [5, 8, 0, 3, 7, 9, 6, 1, 4, 2],
    [8, 9, 1, 6, 0, 4, 3, 5, 2, 7], [9, 4, 5, 3, 1, 2, 6, 8, 7, 0], [4, 2, 8, 6, 5, 7, 3, 9, 0, 1],
    [2, 7, 9, 3, 8, 0, 6, 4, 1, 5], [7, 0, 4, 6, 9, 1, 3, 2, 5, 8],
]
_VINV = [0, 4, 3, 2, 1, 5, 6, 7, 8, 9]


def verhoeff_valid(number: str) -> bool:
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VD[c][_VP[i % 8][int(ch)]]
    return c == 0


def verhoeff_check_digit(number: str) -> str:
    """Check digit to append to `number` (used to build valid test Aadhaar numbers)."""
    c = 0
    for i, ch in enumerate(reversed(number)):
        c = _VD[c][_VP[(i + 1) % 8][int(ch)]]
    return str(_VINV[c])


def iban_valid(iban: str) -> bool:
    s = re.sub(r"\s", "", iban).upper()
    if not 15 <= len(s) <= 34 or not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]+", s):
        return False
    rearranged = s[4:] + s[:4]
    num = "".join(str(int(c, 36)) for c in rearranged)
    return int(num) % 97 == 1


def ssn_valid(ssn: str) -> bool:
    m = re.fullmatch(r"(\d{3})-?(\d{2})-?(\d{4})", ssn)
    if not m:
        return False
    area, group, serial = m.groups()
    return not (area in ("000", "666") or area.startswith("9") or group == "00" or serial == "0000")


# ----------------------------------------------------------------------------- patterns
_EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
_URL_CRED = re.compile(r"\b[a-zA-Z][a-zA-Z0-9+.\-]*://[^\s/:@]+:[^\s/@]+@[^\s]+")
_API_KEYS = [
    re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\btvly-[A-Za-z0-9_\-]{12,}"),
    re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bxox[baprs]-[A-Za-z0-9\-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{35}\b"),
    re.compile(r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}"),
    re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/\-]{20,}=*"),
]
_PRIVATE_KEY = re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z ]*PRIVATE KEY-----|$)")
_SECRET_ASSIGN = re.compile(
    r"(?i)\b(api[_\- ]?key|secret|access[_\- ]?token|auth[_\- ]?token|token|passwd|password|pwd|passphrase)\b"
    r"(\s*(?:is|=|:)\s*)[\"']?([^\s\"',;]{4,})"
)
_CARD = re.compile(r"(?<![\d\-])(?:\d[ \-]?){12,18}\d(?![\d\-])")
_SSN = re.compile(r"(?<![\d\-])\d{3}-\d{2}-\d{4}(?![\d\-])")
_SSN_CTX = re.compile(r"(?i)\b(?:ssn|social security(?: number)?)\b\W{0,6}(\d{9})\b")
_AADHAAR = re.compile(r"(?<!\d)[2-9]\d{3}[ \-]?\d{4}[ \-]?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_IBAN = re.compile(r"\b[A-Z]{2}\d{2}(?:[ ]?[A-Z0-9]{4}){2,7}(?:[ ]?[A-Z0-9]{1,3})?\b")
_IPV4 = re.compile(r"(?<![\d.])(?:(?:25[0-5]|2[0-4]\d|1?\d?\d)\.){3}(?:25[0-5]|2[0-4]\d|1?\d?\d)(?![\d.])")
_PHONE = re.compile(r"(?<![\w.])\+?\(?\d[\d\s().\-]{7,17}\d(?![\w])")
_PHONE_CTX = re.compile(r"(?i)\b(?:phone|mobile|cell|tel|telephone|call|whatsapp|contact|fax|reach me)\b[^\d+(]{0,18}$")
_DOB = re.compile(
    r"(?i)\b(?:dob|d\.o\.b|date of birth|birth ?date|born(?: on)?)\b[\s:.\-]{0,4}"
    r"(\d{1,2}[/\-.]\d{1,2}[/\-.]\d{2,4}|\d{4}-\d{2}-\d{2}|[A-Za-z]{3,9}\.? \d{1,2},? \d{4}|\d{1,2} [A-Za-z]{3,9},? \d{4})"
)
_ADDRESS = re.compile(
    r"\b\d{1,5}[A-Za-z]?\s+(?:[A-Z][a-z]+\.?\s+){1,3}"
    r"(?:Street|St|Road|Rd|Avenue|Ave|Lane|Ln|Boulevard|Blvd|Drive|Dr|Nagar|Colony|Marg|Way|Court|Ct)\b\.?"
)
_POSTAL_CTX = re.compile(r"(?i)\b(?:pin(?:\s?code)?|zip(?:\s?code)?|postal(?:\s?code)?)\b[\s:.\-]{0,4}(\d{5,6})\b")
_USER_PATH = re.compile(r"(?i)(?:[A-Z]:\\Users\\|/home/|/Users/)([^\\/\s]+)")
_COORDS = re.compile(r"(?<![\d.])-?\d{1,2}\.\d{4,}\s*,\s*-?\d{1,3}\.\d{4,}(?![\d.])")
_NAME = r"[A-Z][a-z]+(?:[\-'][A-Z][a-z]+)?"
_PERSON_CUES = [
    # "my name is Priya Sharma", "name: Priya"
    (re.compile(rf"(?i:\b(?:my name is|name\s*[:=]|this is|call me|name's))\s+({_NAME}(?:\s+{_NAME}){{0,3}})"), 0.8),
    # "I am Priya Sharma" / "I'm John Smith" (needs 2+ capitalised words to avoid "I am Happy")
    (re.compile(rf"\b(?:I am|I'm)\s+({_NAME}(?:\s+{_NAME}){{1,3}})"), 0.75),
    # Titles: Dr. Rao, Mr John Smith, Prof. Sharma
    (re.compile(rf"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof|Shri|Smt|Sir|Madam)\.?\s+({_NAME}(?:\s+{_NAME}){{0,2}})"), 0.8),
]
_NAME_STOP = {"the", "a", "an", "it", "you", "me", "us", "ai", "assistant", "help"}


def _digits(s: str) -> str:
    return re.sub(r"\D", "", s)


def _looks_like_date_or_decimal(s: str) -> bool:
    return bool(re.fullmatch(r"\d{1,4}[-/.]\d{1,2}[-/.]\d{1,4}", s.strip()) or re.fullmatch(r"\d+\.\d+", s.strip()))


Detector = Callable[[str], Iterable[Finding]]


class PiiEngine:
    def __init__(self, extra_detectors: Optional[List[Detector]] = None):
        self.extra_detectors = extra_detectors or []

    # ------------------------------------------------------------------ detection
    def scan(self, text: str) -> List[Finding]:
        if not text:
            return []
        found: List[Finding] = []
        add = found.append

        for m in _PRIVATE_KEY.finditer(text):
            add(Finding("PRIVATE_KEY", m.start(), m.end(), m.group(), 0.99))
        for rx in _API_KEYS:
            for m in rx.finditer(text):
                add(Finding("API_KEY", m.start(), m.end(), m.group(), 0.97))
        for m in _SECRET_ASSIGN.finditer(text):
            val = m.group(3)
            if val.lower() in {"none", "null", "true", "false", "required", "optional", "string"}:
                continue
            kind = "PASSWORD" if re.match(r"(?i)pass|pwd", m.group(1)) else "API_KEY"
            add(Finding(kind, m.start(3), m.end(3), val, 0.85))
        for m in _URL_CRED.finditer(text):
            add(Finding("URL_CREDENTIALS", m.start(), m.end(), m.group(), 0.95))
        for m in _EMAIL.finditer(text):
            add(Finding("EMAIL", m.start(), m.end(), m.group(), 0.98))

        for m in _CARD.finditer(text):
            if luhn_valid(m.group()):
                add(Finding("CREDIT_CARD", m.start(), m.end(), m.group(), 0.95))
        for m in _AADHAAR.finditer(text):
            d = _digits(m.group())
            if len(d) == 12 and verhoeff_valid(d):
                add(Finding("AADHAAR", m.start(), m.end(), m.group(), 0.93))
        for m in _SSN.finditer(text):
            if ssn_valid(m.group()):
                add(Finding("SSN", m.start(), m.end(), m.group(), 0.9))
        for m in _SSN_CTX.finditer(text):
            if ssn_valid(m.group(1)):
                add(Finding("SSN", m.start(1), m.end(1), m.group(1), 0.85))
        for m in _PAN.finditer(text):
            add(Finding("PAN", m.start(), m.end(), m.group(), 0.8))
        for m in _IBAN.finditer(text):
            if iban_valid(m.group()):
                add(Finding("IBAN", m.start(), m.end(), m.group(), 0.95))

        for m in _IPV4.finditer(text):
            if m.group() not in ("0.0.0.0", "127.0.0.1"):
                add(Finding("IP_ADDRESS", m.start(), m.end(), m.group(), 0.8))

        for m in _PHONE.finditer(text):
            cand = m.group().strip()
            d = _digits(cand)
            if not 10 <= len(d) <= 15 or _looks_like_date_or_decimal(cand):
                continue
            has_plus = cand.startswith("+")
            has_sep = bool(re.search(r"[\s().\-]", cand.lstrip("+")))
            ctx = bool(_PHONE_CTX.search(text[max(0, m.start() - 24):m.start()]))
            indian_mobile = len(d) == 10 and d[0] in "6789"
            if has_plus or ctx or (has_sep and len(d) >= 10 and not re.fullmatch(r"\d{1,3}(?:,\d{3})+", cand)) or indian_mobile:
                add(Finding("PHONE", m.start(), m.end(), m.group(), 0.8 if (has_plus or ctx) else 0.6))

        for m in _DOB.finditer(text):
            add(Finding("DOB", m.start(1), m.end(1), m.group(1), 0.85))
        for m in _ADDRESS.finditer(text):
            add(Finding("ADDRESS", m.start(), m.end(), m.group(), 0.7))
        for m in _POSTAL_CTX.finditer(text):
            add(Finding("ADDRESS", m.start(1), m.end(1), m.group(1), 0.7))
        for m in _USER_PATH.finditer(text):
            add(Finding("USER_PATH", m.start(1), m.end(1), m.group(1), 0.7))
        for m in _COORDS.finditer(text):
            add(Finding("COORDINATES", m.start(), m.end(), m.group(), 0.7))

        for rx, score in _PERSON_CUES:
            for m in rx.finditer(text):
                name = m.group(1)
                if name.split()[0].lower() in _NAME_STOP:
                    continue
                add(Finding("PERSON", m.start(1), m.end(1), name, score))

        for det in self.extra_detectors:
            found.extend(det(text))

        return self._resolve_overlaps(found)

    @staticmethod
    def _resolve_overlaps(findings: List[Finding]) -> List[Finding]:
        ordered = sorted(findings, key=lambda f: (_PRIORITY.get(f.type, 20), -(f.end - f.start), f.start))
        kept: List[Finding] = []
        for f in ordered:
            if not any(f.start < k.end and k.start < f.end for k in kept):
                kept.append(f)
        return sorted(kept, key=lambda f: f.start)

    # ------------------------------------------------------------------ redaction
    def redact(self, text: str, mode: str = "placeholder",
               mapping: Optional[Dict[str, str]] = None) -> Redaction:
        """mode: placeholder | remove | mask. Pass an existing `mapping` to keep placeholders consistent
        across several strings of the same request."""
        mapping = mapping if mapping is not None else {}
        findings = self.scan(text)
        if not findings:
            return Redaction(text=text, findings=[], mapping=mapping)

        reverse = {v: k for k, v in mapping.items()}
        counters: Dict[str, int] = {}
        for ph in mapping:
            m = re.fullmatch(r"<([A-Z_]+)_(\d+)>", ph)
            if m:
                counters[m.group(1)] = max(counters.get(m.group(1), 0), int(m.group(2)))

        out, pos = [], 0
        for f in findings:
            out.append(text[pos:f.start])
            if mode == "remove":
                out.append(" ")
            elif mode == "mask":
                out.append("[REDACTED]")
            else:
                key = f.text
                ph = reverse.get(key)
                if ph is None:
                    counters[f.type] = counters.get(f.type, 0) + 1
                    ph = f"<{f.type}_{counters[f.type]}>"
                    mapping[ph] = key
                    reverse[key] = ph
                out.append(ph)
            pos = f.end
        out.append(text[pos:])
        result = "".join(out)
        if mode == "remove":
            result = re.sub(r"[ \t]{2,}", " ", result).strip()
        return Redaction(text=result, findings=findings, mapping=mapping)


def restore(text: str, mapping: Dict[str, str]) -> str:
    """Puts original values back in place of placeholders (local display only)."""
    if not mapping:
        return text
    for ph, original in mapping.items():
        text = text.replace(ph, original)
    return text


class StreamRestorer:
    """Restores placeholders in a token stream. A placeholder like <EMAIL_1> can be split across
    tokens, so any trailing partial '<...' is held back until it is complete."""

    _MAX_HOLD = 24

    def __init__(self, mapping: Dict[str, str]):
        self.mapping = mapping
        self._buf = ""

    def feed(self, chunk: str) -> str:
        if not self.mapping:
            return chunk
        self._buf += chunk
        cut = self._buf.rfind("<")
        if cut != -1 and ">" not in self._buf[cut:] and len(self._buf) - cut <= self._MAX_HOLD:
            ready, self._buf = self._buf[:cut], self._buf[cut:]
        else:
            ready, self._buf = self._buf, ""
        return restore(ready, self.mapping)

    def flush(self) -> str:
        ready, self._buf = self._buf, ""
        return restore(ready, self.mapping)


pii_engine = PiiEngine()
