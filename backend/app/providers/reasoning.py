"""Keeps a model's reasoning out of what the user sees.

Some local models (e.g. Qwen3 / Flint served through Colibri) write their chain of thought before the
answer, either as ``<think>...</think>`` or as plain text that ends with a lone ``</think>``. Users only
want the answer, so every provider stream goes through :class:`ReasoningFilter`:

* ``<think>...</think>`` blocks are dropped wherever they appear.
* ``expect_reasoning=True`` (used for providers that cannot switch thinking off): output is held back until
  the closing ``</think>`` shows up, then only what follows is released. If nothing closes within
  ``hold_limit`` characters the model evidently did not reason, so the held text is released as the answer.
* An unterminated ``<think>`` block at the end of the stream is dropped (the router then treats an empty
  answer as a failure and falls back to the next provider).
"""
import re
from typing import Optional

_TAG = re.compile(r"<(/?)think(?:ing)?>", re.IGNORECASE)
_TAGS = ("<think>", "</think>", "<thinking>", "</thinking>")


class ReasoningFilter:
    def __init__(self, expect_reasoning: bool = False, hold_limit: int = 4000):
        self.mode = "pending" if expect_reasoning else "answer"   # pending | answer | think
        self.hold_limit = hold_limit
        self.buf = ""

    def _split_partial_tag(self, text: str):
        """Don't emit a trailing fragment such as '<thi' that may become a tag with the next token."""
        for k in range(min(len(text), 11), 0, -1):
            tail = text[-k:].lower()
            if any(t.startswith(tail) for t in _TAGS):
                return text[:-k], text[-k:]
        return text, ""

    def feed(self, chunk: str) -> str:
        self.buf += chunk or ""
        out = []
        while True:
            m = _TAG.search(self.buf)
            if m:
                closing = bool(m.group(1))
                before, self.buf = self.buf[:m.start()], self.buf[m.end():]
                if self.mode == "answer":
                    out.append(before)
                    if not closing:
                        self.mode = "think"
                elif self.mode == "think":
                    if closing:
                        self.mode = "answer"
                else:  # pending
                    if closing:
                        self.mode = "answer"      # everything before was reasoning
                    else:
                        out.append(before)        # text before an opening tag is real output
                        self.mode = "think"
                continue
            if self.mode == "answer":
                emit, self.buf = self._split_partial_tag(self.buf)
                out.append(emit)
            elif self.mode == "think":
                self.buf = self._split_partial_tag(self.buf)[1]   # drop reasoning, keep a possible tag start
            elif len(self.buf) > self.hold_limit:
                self.mode = "answer"              # no reasoning marker came: it is the answer
                continue
            break
        return "".join(out)

    def flush(self) -> str:
        buf, self.buf = self.buf, ""
        return "" if self.mode == "think" else buf


def clean_reasoning(text: Optional[str]) -> str:
    """Non-streaming version: the final answer without any reasoning."""
    text = text or ""
    # lone closing tag: everything before the last one is reasoning
    closes = list(re.finditer(r"</think(?:ing)?>", text, re.IGNORECASE))
    if closes and not re.search(r"<think(?:ing)?>", text[:closes[-1].start()], re.IGNORECASE):
        text = text[closes[-1].end():]
    text = re.sub(r"<think(?:ing)?>.*?</think(?:ing)?>", "", text, flags=re.IGNORECASE | re.DOTALL)
    text = re.sub(r"<think(?:ing)?>.*$", "", text, flags=re.IGNORECASE | re.DOTALL)
    return text.strip()
