from app.providers.reasoning import ReasoningFilter, clean_reasoning


def run(tokens, **kw):
    f = ReasoningFilter(**kw)
    out = "".join(f.feed(t) for t in tokens)
    return out + f.flush()


def chunks(s, n=3):
    return [s[i:i + n] for i in range(0, len(s), n)]


def test_lone_close_tag_drops_reasoning_when_expected():
    text = "Let me analyze the sources.\nW1 says 26.\n</think>\n# Answer\nv26"
    assert run(chunks(text), expect_reasoning=True).strip() == "# Answer\nv26"


def test_tagged_block_is_removed_even_split_across_tokens():
    text = "Hello <think>secret plan</think>world"
    assert run(chunks(text, 2)) == "Hello world"


def test_plain_answer_passes_through_untouched():
    assert run(chunks("Just an answer with a < sign and <b>html</b>.", 4)) == "Just an answer with a < sign and <b>html</b>."


def test_no_marker_in_expected_mode_released_after_hold_limit():
    text = "x" * 50
    assert run(chunks(text, 5), expect_reasoning=True, hold_limit=20) == text


def test_expected_mode_with_no_reasoning_flushes_at_end():
    assert run(["Short ", "answer"], expect_reasoning=True) == "Short answer"


def test_unterminated_think_is_dropped():
    assert run(["<think>never ends", " and on"]) == ""


def test_clean_reasoning_variants():
    assert clean_reasoning("a\n</think>\nfinal") == "final"
    assert clean_reasoning("<think>x</think>final") == "final"
    assert clean_reasoning("final") == "final"
    assert clean_reasoning("<think>unfinished") == ""
