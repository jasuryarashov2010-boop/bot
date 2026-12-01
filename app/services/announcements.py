from __future__ import annotations

from datetime import datetime, timezone
from html import escape
from zoneinfo import ZoneInfo


def _format_local(value: datetime | None, timezone_name: str) -> str:
    if value is None:
        return "Admin tomonidan belgilanmagan"
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(ZoneInfo(timezone_name)).strftime("%d.%m.%Y · %H:%M")


def build_contest_start_url(bot_username: str, contest_id: int) -> str:
    username = (bot_username or "").strip().lstrip("@").strip()
    if not username:
        raise ValueError("BOT_USERNAME sozlanmagan yoki bot username mavjud emas.")
    if contest_id <= 0:
        raise ValueError("Tanlov identifikatori noto‘g‘ri.")
    # Telegram start payload: A-Z, a-z, 0-9, _ and -, max 64 chars.
    return f"https://t.me/{username}?start=contest_{contest_id}"


def build_contest_announcement_html(contest, timezone_name: str = "Asia/Tashkent") -> str:
    title = escape((contest.title or "Yangi tanlov").strip())
    raw_description = (contest.description or "").strip()
    if len(raw_description) > 3200:
        raw_description = raw_description[:3197].rstrip() + "…"
    description = escape(raw_description)
    start_at = _format_local(contest.starts_at, timezone_name)
    end_at = _format_local(contest.ends_at, timezone_name)

    parts = [
        "<b>📚 ASARLAR DUNYOSI</b>",
        "━━━━━━━━━━━━━━━━━━",
        "<b>✨ YANGI TANLOV E’LON QILINADI!</b>",
        "",
        f"<b>🏆 {title}</b>",
    ]
    if description:
        parts.extend(["", description])
    parts.extend([
        "",
        f"<b>🗓 Boshlanish:</b> <code>{escape(start_at)}</code>",
        f"<b>⏳ Yakunlanish:</b> <code>{escape(end_at)}</code>",
        f"<b>🆔 Tanlov raqami:</b> <code>#{contest.id}</code>",
        "",
        "<i>Tanlov shartlari bilan tanishing va qatnashish uchun quyidagi tugmani bosing.</i>",
        "",
        "<b>📖 Mutolaa qiling. Bilimingizni sinang. G‘olib bo‘ling!</b>",
        "<code>@asarlarx</code>",
    ])
    return "\n".join(parts)
