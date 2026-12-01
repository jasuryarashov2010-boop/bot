from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.services.announcements import (
    build_contest_announcement_html,
    build_contest_start_url,
)


def test_start_url_uses_contest_deep_link():
    assert build_contest_start_url("AsarlarXBot", 42) == "https://t.me/AsarlarXBot?start=contest_42"


def test_start_url_rejects_missing_username_and_invalid_id():
    with pytest.raises(ValueError):
        build_contest_start_url("", 42)
    with pytest.raises(ValueError):
        build_contest_start_url("AsarlarXBot", 0)


def test_announcement_html_escapes_admin_supplied_fields():
    contest = SimpleNamespace(
        id=9,
        title='Kitob <Oq Kema> & "Tanlov"',
        description="Tavsif: <b>HTML</b> & matn",
        starts_at=datetime(2026, 12, 5, 13, 0, tzinfo=timezone.utc),
        ends_at=datetime(2026, 12, 6, 13, 0, tzinfo=timezone.utc),
    )
    text = build_contest_announcement_html(contest, "Asia/Tashkent")
    assert "&lt;Oq Kema&gt;" in text
    assert "&amp;" in text
    assert "<b>HTML</b>" not in text
    assert "<b>🏆 Kitob" in text
    assert "contest" not in text.lower()
