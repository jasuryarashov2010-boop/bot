from __future__ import annotations

import io
import logging
from html import escape
from contextlib import suppress
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from aiogram import Router, F
from aiogram.filters import Command
from aiogram.types import Message, CallbackQuery, Document
from aiogram.enums import ParseMode
from aiogram.fsm.context import FSMContext
from sqlalchemy import select, func

from app.config import settings
from app.db import (
    SessionLocal, User, Contest, ContestAnnouncement, ContestChannel, ContestParticipant, Referral,
    QuizRun, QuizQuestion, ReadingTask, ReadingSubmission, AdminAuditLog,
)
from app.keyboards import (
    admin_menu, admin_contests_keyboard, quiz_contests_keyboard, confirm_quiz_keyboard,
    contest_announcement_actions, contest_announcement_preview_keyboard,
    contest_announcement_public_keyboard, announcement_contests_keyboard,
)
from app.services.announcements import build_contest_announcement_html, build_contest_start_url
from app.services.quiz_parser import parse_quiz_text, QuizFileError
from app.states import AdminStates

router = Router(name="admin")
log = logging.getLogger(__name__)


def is_admin(user_id: int) -> bool:
    return user_id in settings.admin_ids


def local_to_utc(value: str) -> datetime:
    parsed = datetime.strptime(value.strip(), "%Y-%m-%d %H:%M")
    local = parsed.replace(tzinfo=ZoneInfo(settings.timezone))
    return local.astimezone(timezone.utc)


async def audit(admin_id: int, action: str, details: str = "") -> None:
    async with SessionLocal() as session:
        session.add(AdminAuditLog(admin_id=admin_id, action=action, details=details[:4000]))
        await session.commit()


@router.message(Command("cancel"))
async def cancel_command(message: Message, state: FSMContext):
    await state.clear()
    if is_admin(message.from_user.id):
        await message.answer("❎ Joriy amal bekor qilindi.", reply_markup=admin_menu())
    else:
        await message.answer("Joriy amal bekor qilindi.")


@router.message(Command("admin"))
async def admin_command(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        await message.answer("⛔ Ushbu bo‘lim faqat administratorlar uchun.")
        return
    await state.clear()
    await message.answer(
        "👑 ASARLAR DUNYOSI — BOSHQARUV MARKAZI\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Barcha tanlovlar, referallar va kanal quizlarini shu yerdan boshqaring.",
        reply_markup=admin_menu(),
    )


@router.callback_query(F.data == "a:home")
async def admin_home(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    await callback.message.answer("👑 ADMIN PANEL\n━━━━━━━━━━━━━━━━━━\nKerakli bo‘limni tanlang:", reply_markup=admin_menu())


@router.callback_query(F.data == "a:cancel")
async def cancel_admin_flow(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await state.clear()
    await callback.answer("Jarayon bekor qilindi")
    await callback.message.answer("❎ Jarayon bekor qilindi.", reply_markup=admin_menu())


@router.callback_query(F.data == "a:stats")
async def admin_stats(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        users = int((await session.execute(select(func.count(User.telegram_id)))).scalar_one() or 0)
        contests = int((await session.execute(select(func.count(Contest.id)))).scalar_one() or 0)
        participants = int((await session.execute(select(func.count(ContestParticipant.id)))).scalar_one() or 0)
        referrals = int((await session.execute(select(func.count(Referral.id)).where(Referral.status == "qualified"))).scalar_one() or 0)
        quizzes = int((await session.execute(select(func.count(QuizRun.id)))).scalar_one() or 0)
    await callback.message.answer(
        "📊 UMUMIY STATISTIKA\n━━━━━━━━━━━━━━━━━━\n"
        f"👥 Foydalanuvchilar: {users}\n"
        f"🏆 Tanlovlar: {contests}\n"
        f"✅ Tanlov ishtiroklari: {participants}\n"
        f"🔗 Tasdiqlangan referallar: {referrals}\n"
        f"📝 Kanal quizlari: {quizzes}",
        reply_markup=admin_menu(),
    )


@router.callback_query(F.data == "a:contests")
async def admin_contests(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(select(Contest).order_by(Contest.id.desc()).limit(30))
        contests = result.scalars().all()
    if not contests:
        await callback.message.answer("Hozircha tanlov yaratilmagan.", reply_markup=admin_menu())
        return
    await callback.message.answer("📚 TANLOVLAR RO‘YXATI", reply_markup=admin_contests_keyboard(contests))


@router.callback_query(F.data == "a:newcontest")
async def new_contest_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    await state.set_state(AdminStates.contest_title)
    await callback.message.answer("📚 YANGI TANLOV\n━━━━━━━━━━━━━━━━━━\nTanlov nomini yuboring:")


@router.message(AdminStates.contest_title)
async def new_contest_title(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    title = (message.text or "").strip()
    if not 3 <= len(title) <= 160:
        await message.answer("Nom 3–160 belgi oralig‘ida bo‘lishi kerak. Qayta yuboring:")
        return
    await state.update_data(contest_title=title)
    await state.set_state(AdminStates.contest_description)
    await message.answer("Tanlov tavsifini yuboring. Bo‘sh qoldirish uchun `-` yuboring:")


@router.message(AdminStates.contest_description)
async def new_contest_description(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    description = (message.text or "").strip()
    if description != "-" and len(description) > 3200:
        await message.answer("Tanlov tavsifi 3200 belgidan oshmasin. Qisqartirib qayta yuboring:")
        return
    await state.update_data(contest_description="" if description == "-" else description)
    await state.set_state(AdminStates.contest_start)
    await message.answer("Boshlanish vaqtini yuboring: YYYY-MM-DD HH:MM\nMasalan: 2026-12-15 10:00")


@router.message(AdminStates.contest_start)
async def new_contest_start_time(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        start_at = local_to_utc(message.text or "")
    except ValueError:
        await message.answer("Sana formati noto‘g‘ri. YYYY-MM-DD HH:MM ko‘rinishida yuboring:")
        return
    await state.update_data(contest_start=start_at.isoformat())
    await state.set_state(AdminStates.contest_end)
    await message.answer("Tugash vaqtini yuboring: YYYY-MM-DD HH:MM")


@router.message(AdminStates.contest_end)
async def new_contest_end_time(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        end_at = local_to_utc(message.text or "")
    except ValueError:
        await message.answer("Sana formati noto‘g‘ri. YYYY-MM-DD HH:MM ko‘rinishida yuboring:")
        return
    data = await state.get_data()
    start_at = datetime.fromisoformat(data["contest_start"])
    if end_at <= start_at:
        await message.answer("Tugash vaqti boshlanish vaqtidan keyin bo‘lishi kerak. Qayta kiriting:")
        return
    status = "active" if start_at <= datetime.now(timezone.utc) else "scheduled"
    async with SessionLocal() as session:
        contest = Contest(
            title=data["contest_title"],
            description=data.get("contest_description", ""),
            status=status,
            starts_at=start_at,
            ends_at=end_at,
            created_by=message.from_user.id,
        )
        session.add(contest)
        await session.flush()
        contest_id = contest.id
        session.add(ContestAnnouncement(
            contest_id=contest_id,
            channel_id=settings.effective_announcement_channel_id or 0,
            status="draft",
            post_html="",
            button_url="",
            published_by=message.from_user.id,
        ))
        await session.commit()
        await session.refresh(contest)
    await audit(message.from_user.id, "contest_created", f"contest_id={contest_id}")
    await state.clear()
    await message.answer(
        f"✅ <b>TANLOV MUVAFFAQIYATLI YARATILDI</b>\n"
        f"━━━━━━━━━━━━━━━━━━\n"
        f"📚 <b>{escape(data['contest_title'])}</b>\n"
        f"🆔 ID: <code>#{contest_id}</code>\n"
        f"📌 Holat: <b>{status}</b>\n\n"
        "Endi tanlovni kanalga chiroyli e’lon sifatida chiqarishingiz mumkin. "
        "Avval e’lon ko‘rinishini tekshiring, keyin yuborishni tasdiqlang.",
        parse_mode=ParseMode.HTML,
        reply_markup=contest_announcement_actions(contest_id),
    )


@router.callback_query(F.data == "a:channels")
async def channels_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(select(Contest).order_by(Contest.id.desc()).limit(30))
        contests = result.scalars().all()
    if not contests:
        await callback.message.answer("Avval tanlov yarating.")
        return
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = [[InlineKeyboardButton(text=f"📘 #{c.id} {c.title[:30]}", callback_data=f"a:channelcontest:{c.id}", style="primary")] for c in contests]
    await callback.message.answer("Qaysi tanlovga majburiy kanal qo‘shamiz?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("a:channelcontest:"))
async def channel_contest_select(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await state.clear()
    await state.update_data(channel_contest_id=contest_id)
    await state.set_state(AdminStates.channel_data)
    await callback.answer()
    await callback.message.answer(
        "📢 KANALNI BIRIKTIRISH\n━━━━━━━━━━━━━━━━━━\n"
        "Quyidagi formatda yuboring:\n\n"
        "CHAT_ID | INVITE_URL | KANAL_NOMI\n\n"
        "Misol:\n-1001234567890 | https://t.me/kitoblar | Kitoblar kanali\n\n"
        "Bot kanal administratorlaridan biri bo‘lishi shart."
    )


@router.message(AdminStates.channel_data)
async def channel_data_receive(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    parts = [p.strip() for p in (message.text or "").split("|", 2)]
    if len(parts) != 3:
        await message.answer("Format noto‘g‘ri. CHAT_ID | INVITE_URL | KANAL_NOMI ko‘rinishida yuboring.")
        return
    try:
        chat_id = int(parts[0])
    except ValueError:
        await message.answer("CHAT_ID son ko‘rinishida bo‘lishi kerak.")
        return
    invite_url, title = parts[1], parts[2]
    if not invite_url.startswith("https://t.me/") or not title:
        await message.answer("Taklif havolasi https://t.me/ bilan boshlanishi va kanal nomi bo‘lishi kerak.")
        return
    try:
        me = await message.bot.get_me()
        member = await message.bot.get_chat_member(chat_id, me.id)
        if member.status not in {"administrator", "creator"}:
            await message.answer("Bot bu kanalda administrator emas. Avval botni administrator qiling.")
            return
    except Exception as exc:
        await message.answer(f"Kanalni tekshirib bo‘lmadi: {str(exc)[:250]}")
        return
    data = await state.get_data()
    contest_id = int(data["channel_contest_id"])
    async with SessionLocal() as session:
        exists = await session.execute(select(ContestChannel).where(
            ContestChannel.contest_id == contest_id,
            ContestChannel.chat_id == chat_id,
        ))
        if exists.scalar_one_or_none():
            await message.answer("Bu kanal tanlovga avval biriktirilgan.")
            return
        session.add(ContestChannel(contest_id=contest_id, chat_id=chat_id, title=title, invite_url=invite_url, is_required=True))
        await session.commit()
    await audit(message.from_user.id, "required_channel_added", f"contest_id={contest_id}; chat_id={chat_id}")
    await state.clear()
    await message.answer(f"✅ {title} kanali tanlovga majburiy obuna sifatida qo‘shildi.", reply_markup=admin_menu())


@router.callback_query(F.data == "a:quiz")
async def quiz_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    if not settings.quiz_channel_id:
        await callback.message.answer("⚠️ QUIZ_CHANNEL_ID sozlanmagan. Render Environment Variables bo‘limiga kanal ID sini kiriting.")
        return
    try:
        me = await callback.bot.get_me()
        member = await callback.bot.get_chat_member(settings.quiz_channel_id, me.id)
        if member.status not in {"administrator", "creator"} or (member.status == "administrator" and not getattr(member, "can_post_messages", False)):
            await callback.message.answer("⚠️ Bot QUIZ_CHANNEL_ID kanalida post joylash huquqiga ega administrator bo‘lishi kerak.")
            return
    except Exception as exc:
        await callback.message.answer(f"⚠️ Quiz kanalini tekshirib bo‘lmadi: {str(exc)[:250]}")
        return
    await state.clear()
    async with SessionLocal() as session:
        result = await session.execute(select(Contest).where(Contest.status.in_(["active", "scheduled"])).order_by(Contest.id.desc()))
        contests = result.scalars().all()
    await callback.message.answer("📝 QUIZ UCHUN TANLOVNI TANLANG:", reply_markup=quiz_contests_keyboard(contests))


@router.callback_query(F.data.startswith("a:quiz_contest:"))
async def quiz_contest_select(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await state.clear()
    await state.update_data(quiz_contest_id=contest_id or None)
    await state.set_state(AdminStates.quiz_file)
    await callback.answer()
    await callback.message.answer(
        "📄 TXT FAYLNI YUBORING\n━━━━━━━━━━━━━━━━━━\n"
        "Fayl UTF-8 kodlangan .txt formatida bo‘lsin.\n"
        "Har savolda matn, A–L variantlari, TOGRI_JAVOB va ixtiyoriy IZOH bo‘lishi kerak.\n\n"
        "Fayl namunasi loyiha papkasidagi sample_quiz.txt faylida mavjud."
    )


@router.message(AdminStates.quiz_file, F.document)
async def quiz_file_receive(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    document: Document = message.document
    filename = document.file_name or ""
    if not filename.lower().endswith(".txt"):
        await message.answer("❌ Faqat .txt fayl qabul qilinadi.")
        return
    if document.file_size and document.file_size > settings.max_txt_bytes:
        await message.answer("❌ Fayl hajmi juda katta. 1 MB dan kichik TXT yuboring.")
        return
    buffer = io.BytesIO()
    await message.bot.download(document.file_id, destination=buffer)
    raw = buffer.getvalue()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        await message.answer("❌ Fayl UTF-8 formatida emas. Uni UTF-8 qilib qayta saqlang.")
        return
    try:
        parsed = parse_quiz_text(text, max_questions=100)
    except QuizFileError as exc:
        await message.answer(f"❌ TXT faylda xato topildi:\n\n{exc}\n\nFaylni tuzatib qayta yuboring.")
        return

    parsed_data = {
        "title": parsed.title,
        "work_title": parsed.work_title,
        "author": parsed.author,
        "questions": [
            {
                "number": q.number,
                "question": q.question,
                "options": q.options,
                "correct_index": q.correct_index,
                "explanation": q.explanation,
            }
            for q in parsed.questions
        ],
    }
    await state.update_data(quiz_data=parsed_data, uploaded_file_name=filename)
    await state.set_state(AdminStates.quiz_start)
    preview = [
        "✅ TXT FAYL MUVAFFAQIYATLI O‘QILDI",
        "━━━━━━━━━━━━━━━━━━",
        f"📚 Test: {parsed.title}",
        f"📖 Asar: {parsed.work_title or 'Ko‘rsatilmagan'}",
        f"✍️ Muallif: {parsed.author or 'Ko‘rsatilmagan'}",
        f"📝 Savollar: {len(parsed.questions)} ta",
        "",
        "Birinchi savol:",
        parsed.questions[0].question,
    ]
    for idx, option in enumerate(parsed.questions[0].options):
        preview.append(f"{chr(65 + idx)}) {option}")
    preview.append(f"✅ To‘g‘ri javob: {chr(65 + parsed.questions[0].correct_index)}")
    await message.answer("\n".join(preview))
    await message.answer("⏰ Test boshlanish vaqtini yuboring: YYYY-MM-DD HH:MM\nVaqt mintaqasi: Asia/Tashkent")


@router.message(AdminStates.quiz_file)
async def quiz_file_wrong(message: Message):
    await message.answer("Iltimos, testni .txt hujjat sifatida yuboring.")


@router.message(AdminStates.quiz_start)
async def quiz_start_datetime(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        starts_at = local_to_utc(message.text or "")
    except ValueError:
        await message.answer("Sana formati noto‘g‘ri. YYYY-MM-DD HH:MM ko‘rinishida yuboring:")
        return
    if starts_at < datetime.now(timezone.utc) + timedelta(seconds=60):
        await message.answer("Boshlanish vaqti kamida 1 daqiqa kelajakda bo‘lishi kerak.")
        return
    await state.update_data(quiz_starts_at=starts_at.isoformat())
    await state.set_state(AdminStates.quiz_duration)
    await message.answer("⏳ Har bir savol necha daqiqa ochiq tursin? 1 dan 1440 gacha butun son yuboring:")


@router.message(AdminStates.quiz_duration)
async def quiz_duration(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        minutes = int((message.text or "").strip())
    except ValueError:
        minutes = 0
    if not 1 <= minutes <= 1440:
        await message.answer("1 dan 1440 gacha butun son kiriting.")
        return
    await state.update_data(quiz_duration_seconds=minutes * 60)
    await state.set_state(AdminStates.quiz_gap)
    await message.answer("⏱ Savollar orasidagi tanaffus necha daqiqa bo‘lsin? 0–1440 oralig‘ida kiriting:")


@router.message(AdminStates.quiz_gap)
async def quiz_gap(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        minutes = int((message.text or "").strip())
    except ValueError:
        minutes = -1
    if not 0 <= minutes <= 1440:
        await message.answer("0 dan 1440 gacha butun son kiriting.")
        return
    await state.update_data(quiz_gap_seconds=minutes * 60)
    await state.set_state(AdminStates.quiz_result_delay)
    await message.answer("🏁 Test yakunidan keyin natija necha daqiqada e’lon qilinsin? 0–1440:")


@router.message(AdminStates.quiz_result_delay)
async def quiz_result_delay(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        minutes = int((message.text or "").strip())
    except ValueError:
        minutes = -1
    if not 0 <= minutes <= 1440:
        await message.answer("0 dan 1440 gacha butun son kiriting.")
        return
    await state.update_data(quiz_result_delay_seconds=minutes * 60)
    data = await state.get_data()
    parsed = data["quiz_data"]
    starts_at = datetime.fromisoformat(data["quiz_starts_at"])
    duration = data["quiz_duration_seconds"]
    gap = data["quiz_gap_seconds"]
    final_close = starts_at + timedelta(seconds=(len(parsed["questions"]) - 1) * (duration + gap) + duration)
    result_at = final_close + timedelta(seconds=data["quiz_result_delay_seconds"])
    await state.set_state(AdminStates.quiz_preview)
    await message.answer(
        "📋 QUIZ JADVALI — TASDIQLASH\n━━━━━━━━━━━━━━━━━━\n"
        f"📚 Test: {parsed['title']}\n"
        f"📖 Asar: {parsed['work_title'] or 'Ko‘rsatilmagan'}\n"
        f"📝 Savollar: {len(parsed['questions'])}\n"
        f"📢 Kanal ID: {settings.quiz_channel_id}\n"
        f"🕰 Boshlanish: {starts_at.astimezone(ZoneInfo(settings.timezone)).strftime('%Y-%m-%d %H:%M')}\n"
        f"⏳ Har savol: {duration // 60} daqiqa\n"
        f"⏱ Oraliq: {gap // 60} daqiqa\n"
        f"🏁 Taxminiy yakun: {final_close.astimezone(ZoneInfo(settings.timezone)).strftime('%H:%M')}\n"
        f"📊 Natija: {result_at.astimezone(ZoneInfo(settings.timezone)).strftime('%H:%M')}\n\n"
        "Barcha savollar TXT fayldan tekshirildi. Tasdiqlaysizmi?",
        reply_markup=confirm_quiz_keyboard(),
    )


@router.callback_query(F.data == "a:quiz_confirm")
async def quiz_confirm(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    if await state.get_state() != AdminStates.quiz_preview.state:
        await callback.answer("Tasdiqlash sessiyasi topilmadi", show_alert=True)
        return
    data = await state.get_data()
    parsed = data["quiz_data"]
    starts_at = datetime.fromisoformat(data["quiz_starts_at"])
    duration = int(data["quiz_duration_seconds"])
    gap = int(data["quiz_gap_seconds"])
    delay = int(data["quiz_result_delay_seconds"])
    last_close = starts_at + timedelta(seconds=(len(parsed["questions"]) - 1) * (duration + gap) + duration)
    async with SessionLocal() as session:
        run = QuizRun(
            contest_id=data.get("quiz_contest_id"),
            title=parsed["title"],
            work_title=parsed.get("work_title", ""),
            author=parsed.get("author", ""),
            channel_id=settings.quiz_channel_id,
            status="scheduled",
            starts_at=starts_at,
            poll_duration_seconds=duration,
            gap_seconds=gap,
            result_delay_seconds=delay,
            result_publish_at=last_close + timedelta(seconds=delay),
            created_by=callback.from_user.id,
        )
        session.add(run)
        await session.flush()
        for index, item in enumerate(parsed["questions"]):
            scheduled_at = starts_at + timedelta(seconds=index * (duration + gap))
            session.add(QuizQuestion(
                quiz_run_id=run.id,
                question_number=item["number"],
                question_text=item["question"],
                options=item["options"],
                correct_option_index=item["correct_index"],
                explanation=item.get("explanation", ""),
                scheduled_at=scheduled_at,
                close_at=scheduled_at + timedelta(seconds=duration),
                status="scheduled",
            ))
        run_id = run.id
        await session.commit()
    await audit(callback.from_user.id, "quiz_scheduled", f"quiz_run_id={run_id}; file={data.get('uploaded_file_name')}")
    await state.clear()
    await callback.answer("Quiz rejalashtirildi")
    await callback.message.answer(
        f"✅ QUIZ REJALASHTIRILDI\n━━━━━━━━━━━━━━━━━━\n"
        f"🆔 Quiz ID: {run_id}\n📚 {parsed['title']}\n📝 {len(parsed['questions'])} ta savol\n\n"
        "Bot belgilangan vaqtda savollarni kanalga poll shaklida chiqaradi va natijalarni avtomatik e’lon qiladi.",
        reply_markup=admin_menu(),
    )


@router.callback_query(F.data == "a:reading")
async def reading_task_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(select(Contest).where(Contest.status.in_(["active", "scheduled"])).order_by(Contest.id.desc()))
        contests = result.scalars().all()
    if not contests:
        await callback.message.answer("Avval tanlov yarating.")
        return
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text=f"#{c.id} {c.title[:30]}", callback_data=f"a:readingcontest:{c.id}", style="primary")] for c in contests
    ])
    await callback.message.answer("Kitobxonlik vazifasini qaysi tanlovga biriktiramiz?", reply_markup=kb)


@router.callback_query(F.data.startswith("a:readingcontest:"))
async def reading_contest_select(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await state.clear()
    await state.update_data(reading_contest_id=contest_id)
    await state.set_state(AdminStates.reading_title)
    await callback.answer()
    await callback.message.answer("📖 Vazifa nomini yuboring:")


@router.message(AdminStates.reading_title)
async def reading_title(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    title = (message.text or "").strip()
    if not 3 <= len(title) <= 160:
        await message.answer("Vazifa nomi 3–160 belgi bo‘lsin.")
        return
    await state.update_data(reading_title=title)
    await state.set_state(AdminStates.reading_description)
    await message.answer("Vazifa shartlarini yuboring:")


@router.message(AdminStates.reading_description)
async def reading_description(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    description = (message.text or "").strip()
    if len(description) < 10:
        await message.answer("Tavsif kamida 10 ta belgidan iborat bo‘lsin.")
        return
    await state.update_data(reading_description=description)
    await state.set_state(AdminStates.reading_due)
    await message.answer("Topshirish muddati: YYYY-MM-DD HH:MM yoki `-` (muddatsiz):")


@router.message(AdminStates.reading_due)
async def reading_due(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    raw = (message.text or "").strip()
    due = None
    if raw != "-":
        try:
            due = local_to_utc(raw)
        except ValueError:
            await message.answer("Sana formati noto‘g‘ri. YYYY-MM-DD HH:MM yoki - kiriting.")
            return
    data = await state.get_data()
    async with SessionLocal() as session:
        task = ReadingTask(
            contest_id=data["reading_contest_id"],
            title=data["reading_title"],
            description=data["reading_description"],
            due_at=due,
            created_by=message.from_user.id,
        )
        session.add(task)
        await session.commit()
    await state.clear()
    await message.answer("✅ Kitobxonlik vazifasi yaratildi.", reply_markup=admin_menu())


@router.callback_query(F.data == "a:leaders")
async def admin_leaders(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(
            select(Referral.referrer_user_id, func.count(Referral.id).label("cnt"))
            .where(Referral.status == "qualified")
            .group_by(Referral.referrer_user_id)
            .order_by(func.count(Referral.id).desc())
            .limit(20)
        )
        rows = result.all()
        output = ["🏆 REFERAL REYTINGI", "━━━━━━━━━━━━━━━━━━"]
        for i, (uid, count) in enumerate(rows, 1):
            user = await session.get(User, uid)
            output.append(f"{i}. {(user.first_name if user else str(uid))[:25]} — {count}")
    await callback.message.answer("\n".join(output) if len(output) > 2 else "Reyting hali shakllanmagan.")


@router.callback_query(F.data == "a:broadcast")
async def broadcast_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    await state.clear()
    await state.set_state(AdminStates.broadcast_text)
    await callback.message.answer("📣 Yuboriladigan xabar matnini yuboring. Xabar barcha bloklamagan foydalanuvchilarga ketadi.")


@router.message(AdminStates.broadcast_text)
async def broadcast_receive(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    text = (message.text or "").strip()
    if not text:
        await message.answer("Matn bo‘sh bo‘lmasligi kerak.")
        return
    if len(text) > 4000:
        await message.answer("Xabar 4000 belgidan oshmasligi kerak.")
        return
    await state.update_data(broadcast_text=text)
    await state.set_state(AdminStates.broadcast_confirm)
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📨 Ha, yuborish", callback_data="a:broadcast_send", style="success")],
        [InlineKeyboardButton(text="❌ Bekor qilish", callback_data="a:cancel", style="danger")],
    ])
    async with SessionLocal() as session:
        count = int((await session.execute(select(func.count(User.telegram_id)).where(User.is_blocked.is_(False)))).scalar_one() or 0)
    await message.answer(f"📣 XABAR PREVIEW\n━━━━━━━━━━━━━━━━━━\n{text}\n\n👥 Qabul qiluvchilar: taxminan {count} ta\nYuborishni tasdiqlaysizmi?", reply_markup=kb)


@router.callback_query(F.data == "a:broadcast_send")
async def broadcast_send(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    if await state.get_state() != AdminStates.broadcast_confirm.state:
        await callback.answer("Tasdiqlash sessiyasi topilmadi", show_alert=True)
        return
    data = await state.get_data()
    text = data.get("broadcast_text", "")
    async with SessionLocal() as session:
        result = await session.execute(select(User.telegram_id).where(User.is_blocked.is_(False)))
        user_ids = [row[0] for row in result.all()]
    sent = 0
    failed = 0
    await callback.answer("Xabar yuborish boshlandi")
    await callback.message.answer(f"📨 Xabar {len(user_ids)} ta foydalanuvchiga yuborilmoqda...")
    import asyncio
    from aiogram.exceptions import TelegramForbiddenError
    for user_id in user_ids:
        try:
            await callback.bot.send_message(user_id, text)
            sent += 1
        except TelegramForbiddenError:
            failed += 1
            async with SessionLocal() as session:
                user = await session.get(User, user_id)
                if user:
                    user.is_blocked = True
                    await session.commit()
        except Exception:
            failed += 1
            log.exception("Broadcast delivery failed for user %s", user_id)
        await asyncio.sleep(0.05)
    await state.clear()
    await audit(callback.from_user.id, "broadcast_sent", f"sent={sent}; failed={failed}")
    await callback.message.answer(f"✅ Xabar yuborish yakunlandi.\nYetkazildi: {sent}\nXato: {failed}", reply_markup=admin_menu())


@router.callback_query(F.data.startswith("a:contest:"))
async def contest_admin_detail(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await callback.answer()
    async with SessionLocal() as session:
        contest = await session.get(Contest, contest_id)
        channels = (await session.execute(select(ContestChannel).where(ContestChannel.contest_id == contest_id))).scalars().all()
        participants = int((await session.execute(select(func.count(ContestParticipant.id)).where(ContestParticipant.contest_id == contest_id))).scalar_one() or 0)
    if not contest:
        await callback.message.answer("Tanlov topilmadi.")
        return
    await callback.message.answer(
        f"📚 {contest.title}\n━━━━━━━━━━━━━━━━━━\n"
        f"🆔 ID: {contest.id}\n📌 Holat: {contest.status}\n"
        f"👥 Ishtirokchilar: {participants}\n📢 Majburiy kanallar: {len(channels)}"
    )


@router.callback_query(F.data == "a:submissions")
async def submissions_queue(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    async with SessionLocal() as session:
        result = await session.execute(
            select(ReadingSubmission).where(ReadingSubmission.status == "pending").order_by(ReadingSubmission.created_at).limit(15)
        )
        submissions = result.scalars().all()
    if not submissions:
        await callback.message.answer("🧐 Tekshirish uchun yangi topshiriq yo‘q.", reply_markup=admin_menu())
        return
    rows = []
    for item in submissions:
        rows.append([InlineKeyboardButton(text=f"📖 Topshiriq #{item.id} · user {item.user_id}", callback_data=f"a:submission:{item.id}", style="primary")])
    await callback.message.answer("🧐 KUTILAYOTGAN TOPSHIRIQLAR", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("a:submission:"))
async def submission_detail(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    submission_id = int(callback.data.rsplit(":", 1)[1])
    await callback.answer()
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    async with SessionLocal() as session:
        submission = await session.get(ReadingSubmission, submission_id)
        if not submission:
            await callback.message.answer("Topshiriq topilmadi.")
            return
        task = await session.get(ReadingTask, submission.task_id)
        user = await session.get(User, submission.user_id)
        display_name = user.first_name if user else str(submission.user_id)
        content = submission.content
    buttons = []
    for start in (0, 5, 10):
        row = [InlineKeyboardButton(text=f"{score}/10", callback_data=f"a:score:{submission_id}:{score}", style="success") for score in range(start, min(start + 5, 11))]
        buttons.append(row)
    buttons.append([InlineKeyboardButton(text="❌ Rad etish", callback_data=f"a:reject:{submission_id}", style="danger")])
    await callback.message.answer(
        f"📖 TOPSHIRIQ #{submission_id}\n━━━━━━━━━━━━━━━━━━\n"
        f"👤 Ishtirokchi: {display_name} ({submission.user_id})\n"
        f"📚 Vazifa: {task.title if task else 'Noma’lum'}\n\n"
        f"{content[:3500]}\n\nBallni tanlang (0–10):",
        reply_markup=InlineKeyboardMarkup(inline_keyboard=buttons),
    )


@router.callback_query(F.data.startswith("a:score:"))
async def submission_score(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    _, _, submission_id_raw, score_raw = callback.data.split(":")
    submission_id, score = int(submission_id_raw), int(score_raw)
    if not 0 <= score <= 10:
        await callback.answer("Ball noto‘g‘ri", show_alert=True)
        return
    async with SessionLocal() as session:
        submission = await session.get(ReadingSubmission, submission_id)
        if not submission or submission.status != "pending":
            await callback.answer("Topshiriq allaqachon tekshirilgan", show_alert=True)
            return
        submission.status = "approved"
        submission.score = score
        submission.reviewer_id = callback.from_user.id
        submission.reviewed_at = datetime.now(timezone.utc)
        user_id = submission.user_id
        await session.commit()
    await audit(callback.from_user.id, "reading_submission_scored", f"submission_id={submission_id}; score={score}")
    try:
        await callback.bot.send_message(user_id, f"📖 Topshirig‘ingiz tekshirildi.\n🏅 Natija: {score}/10")
    except Exception:
        log.warning("Could not notify user %s about reading score", user_id)
    await callback.answer("Ball saqlandi")
    await callback.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data.startswith("a:reject:"))
async def submission_reject(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    submission_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        submission = await session.get(ReadingSubmission, submission_id)
        if not submission or submission.status != "pending":
            await callback.answer("Topshiriq allaqachon tekshirilgan", show_alert=True)
            return
        submission.status = "rejected"
        submission.reviewer_id = callback.from_user.id
        submission.reviewed_at = datetime.now(timezone.utc)
        user_id = submission.user_id
        await session.commit()
    await audit(callback.from_user.id, "reading_submission_rejected", f"submission_id={submission_id}")
    try:
        await callback.bot.send_message(user_id, "📖 Topshirig‘ingiz moderator tomonidan qabul qilinmadi. Keyingi vazifalarda yana ishtirok etishingiz mumkin.")
    except Exception:
        log.warning("Could not notify user %s about rejection", user_id)
    await callback.answer("Topshiriq rad etildi")
    await callback.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data == "a:prizes")
async def prizes_start(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(select(Contest).order_by(Contest.id.desc()).limit(30))
        contests = result.scalars().all()
    if not contests:
        await callback.message.answer("Avval tanlov yarating.")
        return
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    rows = [[InlineKeyboardButton(text=f"🎁 #{c.id} {c.title[:30]}", callback_data=f"a:prizecontest:{c.id}", style="primary")] for c in contests]
    await callback.message.answer("Qaysi tanlov uchun sovrin belgilaymiz?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("a:prizecontest:"))
async def prize_contest_select(callback: CallbackQuery, state: FSMContext):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await state.clear()
    await state.update_data(prize_contest_id=contest_id)
    await state.set_state(AdminStates.prize_title)
    await callback.answer()
    await callback.message.answer("🎁 Sovrin nomini yuboring:")


@router.message(AdminStates.prize_title)
async def prize_title(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    title = (message.text or "").strip()
    if not 2 <= len(title) <= 160:
        await message.answer("Sovrin nomi 2–160 belgi bo‘lishi kerak.")
        return
    await state.update_data(prize_title=title)
    await state.set_state(AdminStates.prize_nomination)
    await message.answer("Nominatsiyani tanlang va yuboring: referral / quiz / reading / overall")


@router.message(AdminStates.prize_nomination)
async def prize_nomination(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    nomination = (message.text or "").strip().lower()
    if nomination not in {"referral", "quiz", "reading", "overall"}:
        await message.answer("Faqat referral, quiz, reading yoki overall qiymatlaridan birini yuboring.")
        return
    await state.update_data(prize_nomination=nomination)
    await state.set_state(AdminStates.prize_position)
    await message.answer("Sovrin qaysi o‘rin uchun? Masalan: 1")


@router.message(AdminStates.prize_position)
async def prize_position(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        position = int((message.text or "").strip())
    except ValueError:
        position = 0
    if not 1 <= position <= 1000:
        await message.answer("O‘rin 1–1000 oralig‘ida butun son bo‘lishi kerak.")
        return
    await state.update_data(prize_position=position)
    await state.set_state(AdminStates.prize_quantity)
    await message.answer("Ushbu sovrindan nechta beriladi? Masalan: 1")


@router.message(AdminStates.prize_quantity)
async def prize_quantity(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    try:
        quantity = int((message.text or "").strip())
    except ValueError:
        quantity = 0
    if not 1 <= quantity <= 1000:
        await message.answer("Sovrin soni 1–1000 oralig‘ida bo‘lishi kerak.")
        return
    await state.update_data(prize_quantity=quantity)
    await state.set_state(AdminStates.prize_description)
    await message.answer("Sovrin tavsifini yuboring. Bo‘sh bo‘lsa `-` yuboring:")


@router.message(AdminStates.prize_description)
async def prize_description(message: Message, state: FSMContext):
    if not is_admin(message.from_user.id):
        return
    data = await state.get_data()
    description = (message.text or "").strip()
    async with SessionLocal() as session:
        from app.db import Prize
        exists = await session.execute(select(Prize).where(
            Prize.contest_id == data["prize_contest_id"],
            Prize.nomination == data["prize_nomination"],
            Prize.position == data["prize_position"],
        ))
        if exists.scalar_one_or_none():
            await message.answer("Bu nominatsiya va o‘rin uchun sovrin avval yaratilgan. Avvalgi sovrinni yangilash keyingi versiyada qo‘shiladi.")
            await state.clear()
            return
        prize = Prize(
            contest_id=data["prize_contest_id"],
            nomination=data["prize_nomination"],
            position=data["prize_position"],
            title=data["prize_title"],
            description="" if description == "-" else description,
            quantity=data["prize_quantity"],
            created_by=message.from_user.id,
        )
        session.add(prize)
        await session.commit()
    await audit(message.from_user.id, "prize_created", f"contest_id={data['prize_contest_id']}; nomination={data['prize_nomination']}; position={data['prize_position']}")
    await state.clear()
    await message.answer("✅ Sovrin tanlovga qo‘shildi.", reply_markup=admin_menu())


@router.callback_query(F.data == "a:quiztemplate")
async def quiz_template_download(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    from aiogram.types import BufferedInputFile
    template = (
        "TEST: Kitob nomi — test\n"
        "ASAR: Kitob nomi\n"
        "MUALLIF: Muallif ismi\n\n"
        "SAVOL 1:\n"
        "Savol matnini shu yerga yozing?\n\n"
        "A) Birinchi variant\n"
        "B) Ikkinchi variant\n"
        "C) Uchinchi variant\n"
        "D) To‘rtinchi variant\n\n"
        "TOGRI_JAVOB: A\n"
        "IZOH: To‘g‘ri javob haqida qisqa izoh.\n\n"
        "---\n\n"
        "SAVOL 2:\n"
        "Ikkinchi savol matni?\n\n"
        "A) Birinchi variant\n"
        "B) Ikkinchi variant\n"
        "C) Uchinchi variant\n"
        "D) To‘rtinchi variant\n\n"
        "TOGRI_JAVOB: B\n"
        "IZOH: Ixtiyoriy izoh.\n"
    )
    file = BufferedInputFile(template.encode("utf-8"), filename="asarlar_quiz_namuna.txt")
    await callback.answer()
    await callback.message.answer_document(file, caption="📄 ASARLAR QUIZ — TXT SHABLONI\nFaylni to‘ldirib, Quiz yuklash bo‘limiga yuboring.")


@router.callback_query(F.data == "a:quizruns")
async def quiz_runs_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    async with SessionLocal() as session:
        result = await session.execute(select(QuizRun).order_by(QuizRun.id.desc()).limit(20))
        runs = result.scalars().all()
    if not runs:
        await callback.message.answer("Hozircha rejalashtirilgan quiz yo‘q.", reply_markup=admin_menu())
        return
    rows = []
    for run in runs:
        rows.append([InlineKeyboardButton(text=f"📝 #{run.id} {run.title[:28]} · {run.status}", callback_data=f"a:quizrun:{run.id}", style="primary")])
    await callback.message.answer("📅 QUIZ JADVALI", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("a:quizrun:"))
async def quiz_run_detail(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    run_id = int(callback.data.rsplit(":", 1)[1])
    await callback.answer()
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    async with SessionLocal() as session:
        run = await session.get(QuizRun, run_id)
        result = await session.execute(select(QuizQuestion).where(QuizQuestion.quiz_run_id == run_id).order_by(QuizQuestion.question_number))
        questions = result.scalars().all()
    if not run:
        await callback.message.answer("Quiz topilmadi.")
        return
    sent = sum(1 for q in questions if q.telegram_poll_id)
    text = (f"📝 QUIZ #{run.id}\n━━━━━━━━━━━━━━━━━━\n"
            f"📚 {run.title}\n📌 Holat: {run.status}\n"
            f"🗳 Savollar: {len(questions)}\n📤 Yuborilgan pollar: {sent}\n"
            f"⏰ Boshlanish: {run.starts_at.astimezone(ZoneInfo(settings.timezone)).strftime('%Y-%m-%d %H:%M')}")
    rows = []
    if run.status == "scheduled":
        rows.append([InlineKeyboardButton(text="❌ Rejani bekor qilish", callback_data=f"a:quizcancel:{run.id}", style="danger")])
    await callback.message.answer(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows) if rows else None)


@router.callback_query(F.data.startswith("a:quizcancel:"))
async def quiz_run_cancel(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    run_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        run = await session.get(QuizRun, run_id)
        if not run or run.status != "scheduled":
            await callback.answer("Faqat boshlanmagan quiz rejasini bekor qilish mumkin.", show_alert=True)
            return
        run.status = "cancelled"
        result = await session.execute(select(QuizQuestion).where(QuizQuestion.quiz_run_id == run_id, QuizQuestion.status == "scheduled"))
        for question in result.scalars().all():
            question.status = "cancelled"
        await session.commit()
    await audit(callback.from_user.id, "quiz_cancelled", f"quiz_run_id={run_id}")
    await callback.answer("Quiz rejasi bekor qilindi")
    await callback.message.edit_reply_markup(reply_markup=None)


@router.callback_query(F.data == "a:announcements")
async def admin_announcement_list(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    await callback.answer()
    async with SessionLocal() as session:
        contest_result = await session.execute(
            select(Contest).order_by(Contest.id.desc()).limit(30)
        )
        contests = contest_result.scalars().all()
        announcement_result = await session.execute(select(ContestAnnouncement))
        announcements = announcement_result.scalars().all()
    if not contests:
        await callback.message.answer("Hozircha tanlov yaratilmagan.", reply_markup=admin_menu())
        return
    statuses = {item.contest_id: item.status for item in announcements}
    await callback.message.answer(
        "📣 <b>TANLOV E’LONLARI</b>\n━━━━━━━━━━━━━━━━━━\n"
        "E’lon ko‘rinishini tekshirish yoki kanalga yuborish uchun tanlovni tanlang.",
        parse_mode=ParseMode.HTML,
        reply_markup=announcement_contests_keyboard(contests, statuses),
    )


async def _get_announcement_channel(bot):
    channel_id = settings.effective_announcement_channel_id
    if not channel_id:
        raise RuntimeError(
            "CONTEST_ANNOUNCE_CHANNEL_ID yoki MAIN_CHANNEL_ID Render Environment Variables bo‘limida sozlanmagan."
        )
    me = await bot.get_me()
    member = await bot.get_chat_member(channel_id, me.id)
    if member.status not in {"administrator", "creator"}:
        raise RuntimeError("Bot e’lon kanalida administrator emas.")
    if member.status == "administrator" and not getattr(member, "can_post_messages", False):
        raise RuntimeError("Botga e’lon kanalida post joylash huquqini bering.")
    return channel_id, me


@router.callback_query(F.data.startswith("a:announce_preview:"))
async def contest_announcement_preview(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await callback.answer()
    async with SessionLocal() as session:
        contest = await session.get(Contest, contest_id)
        announcement_result = await session.execute(
            select(ContestAnnouncement).where(ContestAnnouncement.contest_id == contest_id)
        )
        announcement = announcement_result.scalar_one_or_none()
        if contest and announcement is None:
            announcement = ContestAnnouncement(
                contest_id=contest_id,
                channel_id=settings.effective_announcement_channel_id or 0,
                status="draft",
                post_html="",
                button_url="",
            )
            session.add(announcement)
            await session.commit()
    if not contest:
        await callback.message.answer("Tanlov topilmadi.")
        return
    if announcement and announcement.status == "published":
        await callback.message.answer(
            f"✅ Bu tanlov uchun e’lon allaqachon kanalga yuborilgan.\n"
            f"📨 Xabar ID: <code>{announcement.message_id}</code>\n"
            f"📅 Yuborilgan: {announcement.published_at}",
            parse_mode=ParseMode.HTML,
            reply_markup=contest_announcement_actions(contest_id),
        )
        return
    try:
        channel_id, me = await _get_announcement_channel(callback.bot)
        start_url = build_contest_start_url(me.username or settings.bot_username, contest_id)
    except Exception as exc:
        await callback.message.answer(
            f"⚠️ <b>E’lonni tayyorlab bo‘lmadi</b>\n\n{escape(str(exc))}",
            parse_mode=ParseMode.HTML,
            reply_markup=contest_announcement_actions(contest_id),
        )
        return
    body = build_contest_announcement_html(contest, settings.timezone)
    await callback.message.answer(
        "👁 <b>KANAL UCHUN E’LON PREVYUSI</b>\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "Quyidagi xabar kanalga aynan shu ko‘rinishda yuboriladi. "
        "Yuborishdan oldin matn va tugmani tekshiring.\n\n"
        + body,
        parse_mode=ParseMode.HTML,
        reply_markup=contest_announcement_preview_keyboard(contest_id, start_url),
        disable_web_page_preview=True,
    )


@router.callback_query(F.data.startswith("a:announce_publish:"))
async def contest_announcement_publish(callback: CallbackQuery):
    if not is_admin(callback.from_user.id):
        await callback.answer("Ruxsat yo‘q", show_alert=True)
        return
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await callback.answer("E’lon tayyorlanmoqda...")
    async with SessionLocal() as session:
        contest = await session.get(Contest, contest_id)
        announcement_result = await session.execute(
            select(ContestAnnouncement)
            .where(ContestAnnouncement.contest_id == contest_id)
            .with_for_update()
        )
        announcement = announcement_result.scalar_one_or_none()
        if not contest:
            await callback.message.answer("Tanlov topilmadi.")
            return
        if announcement and announcement.status == "published":
            await callback.message.answer("Bu tanlov e’loni avval yuborilgan. Takroriy post chiqarilmadi.")
            return
        if announcement and announcement.status == "publishing":
            await callback.message.answer(
                "⏳ E’lon yuborish jarayoni allaqachon boshlangan. Takroriy post yuborilmadi. "
                "Kanalni tekshirib, natijani admin paneldan ko‘ring."
            )
            return
        try:
            channel_id, me = await _get_announcement_channel(callback.bot)
            start_url = build_contest_start_url(me.username or settings.bot_username, contest_id)
        except Exception as exc:
            await callback.message.answer(f"⚠️ Kanal sozlamasi yoki bot huquqi xatosi: {escape(str(exc))}")
            return
        post_html = build_contest_announcement_html(contest, settings.timezone)
        if announcement is None:
            announcement = ContestAnnouncement(
                contest_id=contest_id,
                channel_id=channel_id,
                status="publishing",
                post_html=post_html,
                button_url=start_url,
                published_by=callback.from_user.id,
            )
            session.add(announcement)
        else:
            announcement.channel_id = channel_id
            announcement.status = "publishing"
            announcement.post_html = post_html
            announcement.button_url = start_url
            announcement.published_by = callback.from_user.id
            announcement.last_error = None
        await session.commit()

    try:
        sent = await callback.bot.send_message(
            chat_id=channel_id,
            text=post_html,
            parse_mode=ParseMode.HTML,
            reply_markup=contest_announcement_public_keyboard(start_url),
            disable_web_page_preview=True,
        )
    except Exception as exc:
        log.exception("Contest announcement failed: contest_id=%s", contest_id)
        async with SessionLocal() as session:
            row_result = await session.execute(
                select(ContestAnnouncement).where(ContestAnnouncement.contest_id == contest_id)
            )
            row = row_result.scalar_one_or_none()
            if row:
                row.status = "failed"
                row.last_error = str(exc)[:3000]
                await session.commit()
        await callback.message.answer(
            "❌ <b>E’lon kanalga yuborilmadi.</b>\n"
            f"Sabab: <code>{escape(str(exc)[:500])}</code>\n\n"
            "Kanal ID, botning administrator huquqi va kanal sozlamalarini tekshiring. "
            "Xatolik Telegram serveriga xabar yetgan-yetmaganini aniq bildirmasa, qayta yuborishdan oldin kanalni tekshiring.",
            parse_mode=ParseMode.HTML,
        )
        return

    async with SessionLocal() as session:
        row_result = await session.execute(
            select(ContestAnnouncement).where(ContestAnnouncement.contest_id == contest_id)
        )
        row = row_result.scalar_one_or_none()
        if row:
            row.status = "published"
            row.message_id = sent.message_id
            row.published_at = datetime.now(timezone.utc)
            row.last_error = None
            await session.commit()
    await audit(callback.from_user.id, "contest_announcement_published", f"contest_id={contest_id}; channel_id={channel_id}; message_id={sent.message_id}")
    with suppress(Exception):
        await callback.message.edit_reply_markup(reply_markup=None)
    await callback.message.answer(
        "✅ <b>TANLOV E’LONI KANALGA MUVAFFAQIYATLI YUBORILDI!</b>\n"
        f"📚 Tanlov: <b>{escape(contest.title)}</b>\n"
        f"📨 Xabar ID: <code>{sent.message_id}</code>",
        parse_mode=ParseMode.HTML,
        reply_markup=contest_announcement_actions(contest_id),
    )


@router.callback_query()
async def admin_unknown_callback(callback: CallbackQuery):
    # Guard unknown admin namespace callbacks; user callbacks are handled by user router.
    if callback.data and callback.data.startswith("a:"):
        await callback.answer("Bu bo‘lim hozircha mavjud emas.", show_alert=True)
