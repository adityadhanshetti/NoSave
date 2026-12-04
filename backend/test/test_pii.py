import pytest
from app.security.pii import (
    pii_engine, luhn_valid, verhoeff_valid, verhoeff_check_digit, iban_valid, ssn_valid,
    restore, StreamRestorer,
)
from app.security.egress import is_local_url, sanitize_search_query, redact_messages, assert_destination_allowed, EgressBlocked
from app.core.config import settings


def types(text):
    return {f.type for f in pii_engine.scan(text)}


def test_checksums():
    assert luhn_valid("4111111111111111")
    assert not luhn_valid("4111111111111112")
    base = "23456789012"
    num = base + verhoeff_check_digit(base)
    assert verhoeff_valid(num) and not verhoeff_valid(num[:-1] + str((int(num[-1]) + 1) % 10))
    assert iban_valid("GB82 WEST 1234 5698 7654 32")
    assert not iban_valid("GB82 WEST 1234 5698 7654 33")
    assert not ssn_valid("000-12-3456") and not ssn_valid("666-12-3456") and ssn_valid("123-45-6789")


def test_email_phone_card_ssn():
    t = "mail john.doe@example.com or call +1 (415) 555-2671, card 4111 1111 1111 1111, ssn 123-45-6789"
    found = types(t)
    assert {"EMAIL", "PHONE", "CREDIT_CARD", "SSN"} <= found


def test_aadhaar_pan_iban_keys():
    base = "23456789012"
    aadhaar = base + verhoeff_check_digit(base)
    assert "AADHAAR" in types(f"my aadhaar is {aadhaar}")
    assert "PAN" in types("PAN ABCDE1234F filed")
    assert "IBAN" in types("pay to GB82 WEST 1234 5698 7654 32 please")
    assert "API_KEY" in types("key sk-abcdefghijklmnopqrstuvwx1234567890")
    assert "API_KEY" in types("token ghp_abcdefghijklmnopqrstuvwxyz0123456789")
    assert "PASSWORD" in types("password: hunter2hunter2")
    assert "PRIVATE_KEY" in types("-----BEGIN RSA PRIVATE KEY-----\nMIIabc\n-----END RSA PRIVATE KEY-----")
    assert "URL_CREDENTIALS" in types("postgres://admin:s3cret@db.example.com/x")


def test_person_name_cues():
    assert "PERSON" in types("My name is Priya Sharma and I need help")
    assert "PERSON" in types("Please email Dr. Alan Turing about it")


@pytest.mark.parametrize("text", [
    "What is the capital of France?",
    "Explain Python decorators and generators",
    "The 2024 revenue was 1,234,567 dollars in Q3",
    "Version 3.11.4 released on 2023-05-07",
    "Latest news about the Mumbai Indians",
    "Order 12345678 shipped",
])
def test_no_false_positives(text):
    assert pii_engine.scan(text) == []


def test_invalid_card_not_flagged():
    assert "CREDIT_CARD" not in types("number 4111 1111 1111 1112")


def test_redaction_modes_and_restore():
    t = "Email a@b.com then c@d.org and again a@b.com"
    ph = pii_engine.redact(t)
    assert "a@b.com" not in ph.text and ph.text.count("<EMAIL_1>") == 2 and "<EMAIL_2>" in ph.text
    assert restore(ph.text, ph.mapping) == t
    assert "[REDACTED]" in pii_engine.redact(t, mode="mask").text
    rem = pii_engine.redact(t, mode="remove").text
    assert "@" not in rem and "Email" in rem


def test_stream_restorer_split_tokens():
    mapping = {"<EMAIL_1>": "a@b.com"}
    r = StreamRestorer(mapping)
    out = "".join(r.feed(p) for p in ["Send to <EM", "AIL_", "1> now <", "b> ok"]) + r.flush()
    assert out == "Send to a@b.com now <b> ok"


def test_critical_flag_and_summary():
    r = pii_engine.redact("card 4111 1111 1111 1111 and a@b.com")
    assert r.has_critical and r.summary()["CREDIT_CARD"] == 1 and r.summary()["EMAIL"] == 1


def test_is_local_url():
    for u in ["http://127.0.0.1:8100/v1", "http://localhost:11434", "http://[::1]:8000", "http://host.docker.internal:1"]:
        assert is_local_url(u), u
    for u in ["http://192.168.1.5:11434", "https://api.openai.com/v1", "http://10.0.0.2"]:
        assert not is_local_url(u), u


def test_remote_blocked_unless_opted_in(monkeypatch):
    with pytest.raises(EgressBlocked):
        assert_destination_allowed("https://example.com/v1")
    monkeypatch.setattr(settings, "ALLOW_REMOTE_LLM", True)
    assert_destination_allowed("https://example.com/v1")


def test_sanitize_query_and_redact_messages():
    r = sanitize_search_query("weather for john@x.com in Paris")
    assert "john" not in r.text and "Paris" in r.text
    msgs, sp, mapping = redact_messages([{"role": "user", "content": "hi, mail a@b.com"}], "sys for a@b.com")
    assert "a@b.com" not in msgs[0]["content"] and "a@b.com" not in sp and mapping
