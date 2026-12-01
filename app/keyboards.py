from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📚 Faol tanlovlar", callback_data="u:contests", style="primary")],
        [InlineKeyboardButton(text="👥 Do‘stlarni taklif qilish", callback_data="u:referrals", style="success")],
        [InlineKeyboardButton(text="🏆 TOP targ‘ibotchilar", callback_data="u:leaders", style="primary")],
        [InlineKeyboardButton(text="📖 Kitobxonlik vazifalari", callback_data="u:tasks", style="primary")],
        [InlineKeyboardButton(text="ℹ️ Yordam va qoidalar", callback_data="u:help", style="primary")],
    ])


def back_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="⬅️ Asosiy menyu", callback_data="u:home", style="primary")]
    ])


FORTY = 40


def contests_keyboard(contests) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📘 {c.title[:FORTY]}", callback_data=f"u:contest:{c.id}", style="primary")] for c in contests]
    rows.append([InlineKeyboardButton(text="⬅️ Menyu", callback_data="u:home", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def contest_actions(contest_id: int, joined: bool = False) -> InlineKeyboardMarkup:
    rows = []
    if not joined:
        rows.append([InlineKeyboardButton(text="✅ Tanlovda qatnashish", callback_data=f"u:join:{contest_id}", style="success")])
    rows.append([InlineKeyboardButton(text="⬅️ Tanlovlar", callback_data="u:contests", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def required_channels_keyboard(channels, contest_id: int) -> InlineKeyboardMarkup:
    rows = []
    for ch in channels:
        rows.append([InlineKeyboardButton(text=f"📢 {ch.title[:35]}", url=ch.invite_url, style="primary")])
    rows.append([InlineKeyboardButton(text="🔄 Obunani tekshirish", callback_data=f"u:verify:{contest_id}", style="success")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def admin_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📊 Umumiy statistika", callback_data="a:stats", style="primary")],
        [InlineKeyboardButton(text="📚 Tanlovlar", callback_data="a:contests", style="primary"), InlineKeyboardButton(text="➕ Yangi tanlov", callback_data="a:newcontest", style="success")],
        [InlineKeyboardButton(text="📣 Tanlov e’lonlari", callback_data="a:announcements", style="success")],
        [InlineKeyboardButton(text="📢 Majburiy kanallar", callback_data="a:channels", style="primary")],
        [InlineKeyboardButton(text="📝 TXT Quiz yuklash", callback_data="a:quiz", style="success")],
        [InlineKeyboardButton(text="📄 TXT namunasini olish", callback_data="a:quiztemplate", style="primary")],
        [InlineKeyboardButton(text="📅 Quiz jadvali", callback_data="a:quizruns", style="primary")],
        [InlineKeyboardButton(text="📖 Kitobxonlik vazifasi", callback_data="a:reading", style="primary")],
        [InlineKeyboardButton(text="🧐 Topshiriqlarni tekshirish", callback_data="a:submissions", style="primary")],
        [InlineKeyboardButton(text="🎁 Sovrinlar", callback_data="a:prizes", style="success")],
        [InlineKeyboardButton(text="🏆 Referal reytingi", callback_data="a:leaders", style="primary")],
        [InlineKeyboardButton(text="📣 Xabar yuborish", callback_data="a:broadcast", style="primary")],
    ])


def admin_contests_keyboard(contests, prefix="a:contest") -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📘 #{c.id} {c.title[:30]}", callback_data=f"{prefix}:{c.id}", style="primary")] for c in contests]
    rows.append([InlineKeyboardButton(text="⬅️ Admin panel", callback_data="a:home", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def confirm_quiz_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Jadvalga qo‘shish", callback_data="a:quiz_confirm", style="success")],
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="a:cancel", style="danger")],
    ])


def quiz_contests_keyboard(contests) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📚 #{c.id} {c.title[:30]}", callback_data=f"a:quiz_contest:{c.id}", style="primary")] for c in contests]
    rows.append([InlineKeyboardButton(text="Tanlovsiz davom etish", callback_data="a:quiz_contest:0", style="success")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def reading_tasks_keyboard(tasks) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=f"📖 {t.title[:35]}", callback_data=f"u:task:{t.id}", style="primary")] for t in tasks]
    rows.append([InlineKeyboardButton(text="⬅️ Menyu", callback_data="u:home", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def contest_announcement_actions(contest_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👁 E’lonni ko‘rish", callback_data=f"a:announce_preview:{contest_id}", style="primary")],
        [InlineKeyboardButton(text="📣 E’lonlar ro‘yxati", callback_data="a:announcements", style="success")],
        [InlineKeyboardButton(text="👑 Admin panel", callback_data="a:home", style="primary")],
    ])


def contest_announcement_preview_keyboard(contest_id: int, start_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 TANLOVDA QATNASHISH", url=start_url, style="success")],
        [InlineKeyboardButton(text="✅ Kanalga yuborishni tasdiqlash", callback_data=f"a:announce_publish:{contest_id}", style="primary")],
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="a:cancel", style="danger")],
    ])


def contest_announcement_public_keyboard(start_url: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🏆 TANLOVDA QATNASHISH", url=start_url, style="success")],
    ])


def announcement_contests_keyboard(contests, statuses: dict[int, str]) -> InlineKeyboardMarkup:
    rows = []
    for contest in contests:
        status = statuses.get(contest.id, "not_sent")
        marker = {"published": "✅", "publishing": "⏳", "failed": "⚠️"}.get(status, "📝")
        rows.append([InlineKeyboardButton(
            text=f"{marker} #{contest.id} {contest.title[:30]}",
            callback_data=f"a:announce_preview:{contest.id}",
            style="primary",
        )])
    rows.append([InlineKeyboardButton(text="⬅️ Admin panel", callback_data="a:home", style="primary")])
    return InlineKeyboardMarkup(inline_keyboard=rows)
