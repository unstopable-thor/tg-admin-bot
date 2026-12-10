from __future__ import annotations

from datetime import datetime, timedelta

from tgbot.utils.links import domain_allowed, extract_link_infos, find_violations, is_invite_url
from tgbot.utils.text import contains_stopword, normalize_for_match, sanitize_telegram_html, split_plain_text
from tgbot.utils.time import format_duration, next_cron_run, parse_duration


def test_extract_plain_domains_and_urls():
    infos = extract_link_infos("Смотри https://example.com/path и site.ru, а также @username")
    domains = {info.domain for info in infos}
    assert "example.com" in domains
    assert "site.ru" in domains
    assert "@username" not in " ".join(info.url for info in infos)


def test_obfuscated_and_invite_links():
    infos = extract_link_infos("заходи example[.]com и https://t.me/+AbCdEf")
    assert any(info.domain == "example.com" for info in infos)
    assert any(info.is_invite for info in infos)
    assert is_invite_url("https://t.me/joinchat/abc")
    assert is_invite_url("tg://join?invite=abc")
    assert not is_invite_url("https://t.me/username")


def test_allowlist_and_violations():
    assert domain_allowed("sub.example.com", ["example.com"])
    assert domain_allowed("cdn.example.com", ["*.example.com"])
    assert not domain_allowed("evil.com", ["example.com"])
    violations = find_violations(
        "https://evil.com https://t.me/+secret https://good.com",
        [],
        allow_domains=["good.com"],
        block_invites=True,
    )
    assert {item.domain for item in violations} == {"evil.com", "t.me"}


def test_stopwords_normalization_and_regex():
    assert contains_stopword("Привет, РЕКЛАМА тут", ["реклама"]) == "реклама"
    assert contains_stopword("при\u200bвет", ["привет"]) == "привет"
    assert contains_stopword("купи сейчас", ["re:куп\\w+"]) is not None
    assert normalize_for_match("СЛОВО\u200b") == normalize_for_match("слово")


def test_html_sanitizer_strips_scripts_but_keeps_telegram_tags():
    cleaned = sanitize_telegram_html("<b>ok</b><script>alert(1)</script><tg-spoiler>secret</tg-spoiler>")
    assert "<b>ok</b>" in cleaned
    assert "script" not in cleaned
    assert "tg-spoiler" in cleaned
    assert sanitize_telegram_html('<a href="javascript:alert(1)">x</a>') == "<a>x</a>"


def test_split_plain_text():
    chunks = split_plain_text("a" * 9000, 4000)
    assert len(chunks) == 3
    assert all(len(chunk) <= 4000 for chunk in chunks)


def test_duration_parsing():
    assert parse_duration("10m") == timedelta(minutes=10)
    assert parse_duration("2h") == timedelta(hours=2)
    assert parse_duration("7d") == timedelta(days=7)
    assert parse_duration("permanent") is None
    assert parse_duration("0") is None
    assert format_duration(3661) == "1 ч 1 мин"


def test_cron_next_run_timezone():
    base = datetime(2026, 1, 1, 12, 0)
    nxt = next_cron_run("0 10 * * *", "Europe/Moscow", base)
    assert nxt > base
    assert nxt.hour == 7  # 10:00 MSK == 07:00 UTC
