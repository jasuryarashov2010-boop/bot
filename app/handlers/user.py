from __future__ import annotations

import logging
from html import escape
from datetime import datetime, timezone

from aiogram import Router, F, Bot
from aiogram.filters import CommandStart
from aiogram.filters.command import CommandObject
from aiogram.types import Message, CallbackQuery
from sqlalchemy import select

from app.config import settings
from app.db import SessionLocal, Contest, ContestParticipant, ReadingTask, ReadingSubmission, Referral
from app.keyboards import main_menu, back_menu, contests_keyboard, contest_actions, required_channels_keyboard, reading_tasks_keyboard
from app.services.referrals import (
    ensure_user, save_pending_referral, list_active_contests, get_contest,
    get_required_channels, check_membership, register_participant,
    get_or_create_referral_link, get_referral_stats, get_referral_leaderboard,
)
from app.states import UserStates
from aiogram.fsm.context import FSMContext

router = Router(name="user")
log = logging.getLogger(__name__)


def _name(user) -> str:
    return " ".join(x for x in [user.first_name, user.last_name] if x).strip() or "Kitobxon"


@router.message(CommandStart())
async def start_handler(message: Message, command: CommandObject, state: FSMContext):
    if not message.from_user:
        return
    await state.clear()
    await ensure_user(message.from_user)
    payload = command.args or ""
    if payload.startswith("ref_"):
        await save_pending_referral(message.from_user.id, payload[4:])
    if payload.startswith("contest_"):
        try:
            contest_id = int(payload.split("_", 1)[1])
        except ValueError:
            contest_id = 0
        contest = await get_contest(contest_id) if contest_id else None
        if contest:
            async with SessionLocal() as session:
                exists = await session.execute(select(ContestParticipant).where(
                    ContestParticipant.contest_id == contest_id,
                    ContestParticipant.user_id == message.from_user.id,
                ))
                joined = exists.scalar_one_or_none() is not None
            channels = await get_required_channels(contest_id)
            body = (
                f"📚 <b>{escape(contest.title)}</b>\n"
                "━━━━━━━━━━━━━━━━━━\n"
                f"{escape(contest.description or 'Tanlov tafsilotlari bilan tanishing.')}\n\n"
                f"📢 Majburiy kanallar: <b>{len(channels)} ta</b>\n"
                f"📅 Holati: <b>{contest.status}</b>\n\n"
                "Tanlovda qatnashish uchun quyidagi tugmani bosing."
            )
            await message.answer(body, parse_mode="HTML", reply_markup=contest_actions(contest_id, joined))
            return
        await message.answer("⚠️ Ushbu tanlov topilmadi yoki havola eskirgan.", reply_markup=main_menu())
        return
    text = (
        "✨ ASARLAR DUNYOSIGA XUSH KELIBSIZ!\n"
        "━━━━━━━━━━━━━━━━━━\n"
        "📚 Kitoblar, bilim va mutolaa bir manzilda.\n\n"
        "🎯 Tanlovlarda qatnashing\n"
        "📝 Kanal testlarida ishtirok eting\n"
        "👥 Do‘stlaringizni taklif qiling\n"
        "🏆 Natijalaringizni kuzating\n\n"
        "Quyidagi menyudan kerakli bo‘limni tanlang."
    )
    await message.answer(text, reply_markup=main_menu())


@router.callback_query(F.data == "u:home")
async def user_home(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer("✨ ASARLAR DUNYOSI\n━━━━━━━━━━━━━━━━━━\nAsosiy menyu:", reply_markup=main_menu())


@router.callback_query(F.data == "u:contests")
async def user_contests(callback: CallbackQuery):
    await callback.answer()
    contests = await list_active_contests()
    if not contests:
        await callback.message.answer("📚 Hozircha faol tanlov mavjud emas. Yangi tanlovlar haqida kanalimizda xabar beramiz.", reply_markup=back_menu())
        return
    await callback.message.answer("🏆 FAOL TANLOVLAR\n━━━━━━━━━━━━━━━━━━\nQatnashmoqchi bo‘lgan tanlovingizni tanlang:", reply_markup=contests_keyboard(contests))


@router.callback_query(F.data.startswith("u:contest:"))
async def contest_detail(callback: CallbackQuery):
    await callback.answer()
    contest_id = int(callback.data.rsplit(":", 1)[1])
    contest = await get_contest(contest_id)
    if not contest:
        await callback.message.answer("Tanlov topilmadi.")
        return
    async with SessionLocal() as session:
        exists = await session.execute(select(ContestParticipant).where(
            ContestParticipant.contest_id == contest_id,
            ContestParticipant.user_id == callback.from_user.id,
        ))
        joined = exists.scalar_one_or_none() is not None
    channels = await get_required_channels(contest_id)
    text = (
        f"📚 {contest.title}\n━━━━━━━━━━━━━━━━━━\n"
        f"{contest.description or 'Tanlov tafsilotlari tez orada e’lon qilinadi.'}\n\n"
        f"📢 Majburiy kanallar: {len(channels)} ta\n"
        f"📅 Holati: {contest.status}"
    )
    await callback.message.answer(text, reply_markup=contest_actions(contest_id, joined))


async def _verify_and_join(callback: CallbackQuery, contest_id: int):
    channels = await get_required_channels(contest_id)
    missing = []
    for channel in channels:
        try:
            is_member = await check_membership(callback.bot, callback.from_user.id, channel)
        except Exception:
            await callback.message.answer(
                f"⚠️ {channel.title} kanalidagi obunani tekshirib bo‘lmadi. Botning kanal administratori ekanini tekshirish kerak."
            )
            return
        if not is_member:
            missing.append(channel)
    if missing:
        await callback.message.answer(
            "📢 TANLOV SHARTLARI\n━━━━━━━━━━━━━━━━━━\nAvval quyidagi kanallarga obuna bo‘ling, so‘ng tekshiring:",
            reply_markup=required_channels_keyboard(missing, contest_id),
        )
        return
    success, note = await register_participant(callback.from_user.id, contest_id, _name(callback.from_user))
    if not success:
        await callback.message.answer(note)
        return
    await callback.message.answer(
        f"🎉 {note}\n━━━━━━━━━━━━━━━━━━\nEndi shaxsiy taklif havolangizni olishingiz mumkin.",
        reply_markup=main_menu(),
    )


@router.callback_query(F.data.startswith("u:join:"))
async def join_contest(callback: CallbackQuery):
    await callback.answer()
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await _verify_and_join(callback, contest_id)


@router.callback_query(F.data.startswith("u:verify:"))
async def verify_contest(callback: CallbackQuery):
    await callback.answer("Obuna tekshirilmoqda...")
    contest_id = int(callback.data.rsplit(":", 1)[1])
    await _verify_and_join(callback, contest_id)


@router.callback_query(F.data == "u:referrals")
async def referrals_menu(callback: CallbackQuery):
    await callback.answer()
    contests = await list_active_contests()
    if not contests:
        await callback.message.answer("Hozircha faol tanlov yo‘q. Referal havolasi tanlovga biriktiriladi.", reply_markup=back_menu())
        return
    rows = []
    from aiogram.types import InlineKeyboardMarkup, InlineKeyboardButton
    for contest in contests:
        rows.append([InlineKeyboardButton(text=f"🔗 {contest.title[:35]}", callback_data=f"u:refcontest:{contest.id}", style="primary")])
    await callback.message.answer("🔗 Qaysi tanlov uchun havola olmoqchisiz?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))


@router.callback_query(F.data.startswith("u:refcontest:"))
async def referral_link(callback: CallbackQuery):
    await callback.answer()
    contest_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        participant = await session.execute(select(ContestParticipant).where(
            ContestParticipant.contest_id == contest_id,
            ContestParticipant.user_id == callback.from_user.id,
        ))
        if not participant.scalar_one_or_none():
            await callback.message.answer("Avval shu tanlovda ro‘yxatdan o‘ting.", reply_markup=back_menu())
            return
        contest = await session.get(Contest, contest_id)
    me = await callback.bot.get_me()
    link = await get_or_create_referral_link(callback.from_user.id, contest_id, me.username)
    total, top = await get_referral_stats(callback.from_user.id, contest_id)
    place = next((index for index, (uid, _) in enumerate(top, 1) if uid == callback.from_user.id), None)
    place_text = f"{place}-o‘rin" if place else "Hali reytingga kirmagansiz"
    await callback.message.answer(
        f"👥 DO‘STLARNI TAKLIF QILISH\n━━━━━━━━━━━━━━━━━━\n"
        f"📚 Tanlov: {contest.title if contest else 'Tanlov'}\n\n"
        f"🔗 Sizning havolangiz:\n{link}\n\n"
        f"✅ Tasdiqlangan takliflar: {total}\n"
        f"🏆 Reyting: {place_text}\n\n"
        "Do‘stlaringiz ushbu havola orqali kirib, tanlovga ro‘yxatdan o‘tganda taklif hisoblanadi."
    )


@router.callback_query(F.data == "u:leaders")
async def leaders(callback: CallbackQuery):
    await callback.answer()
    rows = await get_referral_leaderboard(limit=10)
    if not rows:
        await callback.message.answer("🏆 Reyting hali shakllanmagan.", reply_markup=back_menu())
        return
    text = ["🏆 TOP KITOBXONLAR — REFERAL REYTINGI", "━━━━━━━━━━━━━━━━━━"]
    for i, (name, count) in enumerate(rows, 1):
        text.append(f"{i}. {name[:28]} — {count} ta taklif")
    await callback.message.answer("\n".join(text), reply_markup=back_menu())


@router.callback_query(F.data == "u:tasks")
async def reading_tasks(callback: CallbackQuery):
    await callback.answer()
    async with SessionLocal() as session:
        result = await session.execute(select(ReadingTask).where(ReadingTask.is_active.is_(True)).order_by(ReadingTask.id.desc()))
        tasks = result.scalars().all()
    if not tasks:
        await callback.message.answer("📖 Hozircha faol kitobxonlik vazifalari yo‘q.", reply_markup=back_menu())
        return
    await callback.message.answer("📖 KITOBXONLIK VAZIFALARI\nTanlang:", reply_markup=reading_tasks_keyboard(tasks))


@router.callback_query(F.data.startswith("u:task:"))
async def task_detail(callback: CallbackQuery, state: FSMContext):
    await callback.answer()
    task_id = int(callback.data.rsplit(":", 1)[1])
    async with SessionLocal() as session:
        task = await session.get(ReadingTask, task_id)
    if not task or not task.is_active:
        await callback.message.answer("Vazifa topilmadi yoki yakunlangan.")
        return
    await state.set_state(UserStates.reading_submission)
    await state.update_data(task_id=task_id)
    await callback.message.answer(
        f"📖 {task.title}\n━━━━━━━━━━━━━━━━━━\n{task.description}\n\n"
        "Javobingizni matn ko‘rinishida yuboring."
    )


@router.message(UserStates.reading_submission)
async def submit_reading_task(message: Message, state: FSMContext):
    if not message.text or len(message.text.strip()) < 20:
        await message.answer("Javob kamida 20 ta belgidan iborat matn bo‘lishi kerak.")
        return
    data = await state.get_data()
    async with SessionLocal() as session:
        task = await session.get(ReadingTask, int(data["task_id"]))
        if not task or not task.is_active:
            await state.clear()
            await message.answer("Bu vazifa faol emas.")
            return
        participant = await session.execute(select(ContestParticipant).where(
            ContestParticipant.contest_id == task.contest_id,
            ContestParticipant.user_id == message.from_user.id,
        ))
        if not participant.scalar_one_or_none():
            await state.clear()
            await message.answer("Ushbu vazifa faqat shu tanlov ishtirokchilari uchun. Avval tanlovga qo‘shiling.")
            return
        existing = await session.execute(select(ReadingSubmission).where(
            ReadingSubmission.task_id == task.id,
            ReadingSubmission.user_id == message.from_user.id,
        ))
        if existing.scalar_one_or_none():
            await state.clear()
            await message.answer("Siz bu vazifaga javobni avval yuborgansiz.")
            return
        session.add(ReadingSubmission(task_id=task.id, user_id=message.from_user.id, content=message.text.strip()))
        await session.commit()
    await state.clear()
    await message.answer("✅ Javobingiz qabul qilindi. Moderator tekshiruvidan so‘ng natija yuboriladi.", reply_markup=main_menu())


@router.callback_query(F.data == "u:help")
async def help_page(callback: CallbackQuery):
    await callback.answer()
    await callback.message.answer(
        "ℹ️ YORDAM VA QOIDALAR\n━━━━━━━━━━━━━━━━━━\n"
        "1. Tanlovga qo‘shilish uchun ko‘rsatilgan kanallarga obuna bo‘ling.\n"
        "2. Referal faqat yangi foydalanuvchi ro‘yxatdan o‘tganda hisoblanadi.\n"
        "3. O‘z-o‘zini taklif qilish va sun’iy faollik taqiqlanadi.\n"
        "4. Kanal quizlari anonim ovozlar asosida umumiy natija beradi.\n"
        "5. G‘oliblar qoidalar va admin tekshiruvi asosida tasdiqlanadi.",
        reply_markup=back_menu(),
    )
