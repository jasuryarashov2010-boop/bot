from __future__ import annotations

import asyncio
import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot
from aiogram.types import Poll
from sqlalchemy import select

from app.db import SessionLocal, QuizRun, QuizQuestion

log = logging.getLogger(__name__)


def _poll_stats(poll: Poll) -> list[dict]:
    return [
        {"text": option.text, "voter_count": option.voter_count}
        for option in poll.options
    ]


async def persist_poll_update(poll: Poll) -> None:
    async with SessionLocal() as session:
        result = await session.execute(select(QuizQuestion).where(QuizQuestion.telegram_poll_id == poll.id))
        question = result.scalar_one_or_none()
        if not question:
            return
        question.total_voters = poll.total_voter_count
        question.poll_stats = _poll_stats(poll)
        question.is_poll_closed = poll.is_closed
        if poll.is_closed:
            question.status = "closed"
            question.closed_at = datetime.now(timezone.utc)
        await session.commit()


async def _send_due_questions(bot: Bot) -> None:
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        result = await session.execute(
            select(QuizQuestion, QuizRun)
            .join(QuizRun, QuizRun.id == QuizQuestion.quiz_run_id)
            .where(QuizQuestion.status == "scheduled", QuizQuestion.scheduled_at <= now, QuizRun.status.in_(["scheduled", "running"]))
            .order_by(QuizQuestion.scheduled_at)
            .limit(1)
        )
        rows = result.all()
        for question, run in rows:
            # If the free web service was asleep, preserve the configured duration and
            # shift later questions so the quiz does not publish several polls at once.
            late_by = max(0, int((now - question.scheduled_at).total_seconds()))
            if late_by > 5:
                question.close_at = now + timedelta(seconds=run.poll_duration_seconds)
                future_result = await session.execute(
                    select(QuizQuestion).where(
                        QuizQuestion.quiz_run_id == run.id,
                        QuizQuestion.question_number > question.question_number,
                        QuizQuestion.status == "scheduled",
                    )
                )
                for future_question in future_result.scalars().all():
                    future_question.scheduled_at += timedelta(seconds=late_by)
                    future_question.close_at += timedelta(seconds=late_by)
            question.status = "sending"
            run.status = "running"
        await session.commit()

    for question, run in rows:
        try:
            if question.question_number == 1:
                async with SessionLocal() as session:
                    fresh_run = await session.get(QuizRun, run.id)
                    needs_intro = bool(fresh_run and not fresh_run.intro_message_id)
                if needs_intro:
                    intro = (
                        "📚 ASARLAR QUIZ BOSHLANDI\n"
                        "━━━━━━━━━━━━━━━━━━\n"
                        f"🏷 {run.title}\n"
                        f"📖 Asar: {run.work_title or 'Adabiy savollar'}\n"
                        f"✍️ Muallif: {run.author or 'Ko‘rsatilmagan'}\n\n"
                        "Quyidagi Telegram Quiz Poll savollariga javob bering. "
                        "Har bir savol belgilangan vaqtda yopiladi.\n"
                        "@asarlarx"
                    )
                    intro_message = await bot.send_message(run.channel_id, intro)
                    async with SessionLocal() as session:
                        fresh_run = await session.get(QuizRun, run.id)
                        if fresh_run and not fresh_run.intro_message_id:
                            fresh_run.intro_message_id = intro_message.message_id
                            await session.commit()
            message = await bot.send_poll(
                chat_id=run.channel_id,
                question=question.question_text,
                options=question.options,
                type="quiz",
                is_anonymous=True,
                correct_option_ids=[question.correct_option_index],
                explanation=question.explanation or None,
                allows_revoting=False,
                hide_results_until_closes=True,
                close_date=int(question.close_at.timestamp()),
            )
            async with SessionLocal() as session:
                row = await session.get(QuizQuestion, question.id)
                if row:
                    row.telegram_poll_id = message.poll.id
                    row.telegram_message_id = message.message_id
                    row.status = "open"
                await session.commit()
            log.info("Quiz poll sent: run=%s question=%s", run.id, question.question_number)
        except Exception as exc:
            log.exception("Quiz poll send failed: run=%s question=%s", run.id, question.question_number)
            async with SessionLocal() as session:
                row = await session.get(QuizQuestion, question.id)
                if row:
                    row.status = "failed"
                    row.last_error = str(exc)[:2000]
                await session.commit()


async def _close_due_questions(bot: Bot) -> None:
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        result = await session.execute(
            select(QuizQuestion, QuizRun)
            .join(QuizRun, QuizRun.id == QuizQuestion.quiz_run_id)
            .where(QuizQuestion.status == "open", QuizQuestion.close_at <= now)
            .order_by(QuizQuestion.close_at)
            .limit(20)
        )
        rows = result.all()

    for question, run in rows:
        try:
            poll = await bot.stop_poll(chat_id=run.channel_id, message_id=question.telegram_message_id)
            async with SessionLocal() as session:
                row = await session.get(QuizQuestion, question.id)
                if row:
                    row.total_voters = poll.total_voter_count
                    row.poll_stats = _poll_stats(poll)
                    row.is_poll_closed = True
                    row.status = "closed"
                    row.closed_at = now
                await session.commit()
        except Exception as exc:
            # Telegram may have auto-closed it at close_date. Keep the latest poll update snapshot.
            log.warning("Could not stop poll %s; checking state: %s", question.telegram_poll_id, exc)
            async with SessionLocal() as session:
                row = await session.get(QuizQuestion, question.id)
                if row:
                    row.status = "closed"
                    row.is_poll_closed = True
                    row.closed_at = now
                await session.commit()


async def _publish_due_results(bot: Bot) -> None:
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        runs_result = await session.execute(
            select(QuizRun).where(
                QuizRun.status.in_(["running", "scheduled"]),
                QuizRun.result_publish_at.is_not(None),
                QuizRun.result_publish_at <= now,
            )
        )
        runs = runs_result.scalars().all()

    for run in runs:
        async with SessionLocal() as session:
            questions_result = await session.execute(
                select(QuizQuestion).where(QuizQuestion.quiz_run_id == run.id).order_by(QuizQuestion.question_number)
            )
            questions = questions_result.scalars().all()
            if not questions or any(q.status not in {"closed", "failed"} for q in questions):
                continue
            completed_run = await session.get(QuizRun, run.id)
            if not completed_run or completed_run.status == "completed":
                continue

            total_votes = sum(q.total_voters for q in questions)
            lines = [
                "🏆 ASARLAR QUIZ — YAKUNIY NATIJALAR",
                "━━━━━━━━━━━━━━━━━━",
                f"📚 Test: {completed_run.title}",
                f"📖 Asar: {completed_run.work_title or 'Ko‘rsatilmagan'}",
                f"📝 Savollar: {len(questions)}",
                f"🗳 Jami ovozlar yig‘indisi: {total_votes}",
                "",
                "📊 SAVOLLAR TAHLILI",
            ]
            for q in questions:
                if q.status == "failed":
                    lines.append(f"\n⚠️ {q.question_number}-savol: texnik xato sababli yuborilmadi.")
                    continue
                stats = q.poll_stats or []
                correct_votes = 0
                if q.correct_option_index < len(stats):
                    correct_votes = int(stats[q.correct_option_index].get("voter_count", 0))
                percent = round((correct_votes / q.total_voters) * 100, 1) if q.total_voters else 0
                lines.append(f"\n{q.question_number}. {q.question_text[:160]}")
                for index, option in enumerate(stats):
                    count = int(option.get("voter_count", 0))
                    mark = "✅" if index == q.correct_option_index else "▫️"
                    lines.append(f"{mark} {option.get('text', '')[:80]} — {count} ta")
                lines.append(f"To‘g‘ri javob ulushi: {percent}%")
                if q.explanation:
                    lines.append(f"💡 Izoh: {q.explanation}")
            lines += ["", "📚 Bilimingizni oshirishda davom eting!", "@asarlarx"]
            # Telegram message limit is 4096 characters. Split long result reports
            # between question blocks instead of cutting a question in half.
            chunks: list[str] = []
            current = ""
            for line in lines:
                candidate = f"{current}\n{line}" if current else line
                if len(candidate) > 3800 and current:
                    chunks.append(current)
                    current = line
                else:
                    current = candidate
            if current:
                chunks.append(current)
            try:
                first_message_id = None
                for chunk in chunks:
                    sent = await bot.send_message(completed_run.channel_id, chunk)
                    first_message_id = first_message_id or sent.message_id
                completed_run.result_message_id = first_message_id
                completed_run.status = "completed"
                completed_run.completed_at = now
                await session.commit()
            except Exception:
                log.exception("Could not publish result for quiz run %s", run.id)
                await session.rollback()


async def _update_contest_statuses() -> None:
    now = datetime.now(timezone.utc)
    async with SessionLocal() as session:
        from app.db import Contest
        scheduled = await session.execute(select(Contest).where(Contest.status == "scheduled", Contest.starts_at <= now))
        for contest in scheduled.scalars().all():
            contest.status = "active"
        active = await session.execute(select(Contest).where(Contest.status == "active", Contest.ends_at <= now))
        for contest in active.scalars().all():
            contest.status = "completed"
        await session.commit()


async def scheduler_loop(bot: Bot, interval_seconds: int = 10) -> None:
    while True:
        try:
            # A crash during send leaves an uncertain state. Do not resend blindly:
            # Telegram might already have accepted the poll. Flag it for admin review.
            async with SessionLocal() as session:
                stale_cutoff = datetime.now(timezone.utc) - timedelta(minutes=15)
                stale_result = await session.execute(
                    select(QuizQuestion).where(
                        QuizQuestion.status == "sending",
                        QuizQuestion.scheduled_at < stale_cutoff,
                    )
                )
                for stale in stale_result.scalars().all():
                    stale.status = "failed"
                    stale.last_error = "Send jarayonida restart bo‘lgan bo‘lishi mumkin; takroriy poll yuborilmadi. Admin tekshiruvi kerak."
                await session.commit()
            await _update_contest_statuses()
            # Close expired polls before sending the next poll. This matters when
            # the admin sets a zero-minute gap: the next question must not overlap.
            await _close_due_questions(bot)
            await _send_due_questions(bot)
            # Recompute result publication after all questions are closed.
            async with SessionLocal() as session:
                runs_result = await session.execute(select(QuizRun).where(QuizRun.status.in_(["scheduled", "running"])))
                runs = runs_result.scalars().all()
                for run in runs:
                    q_result = await session.execute(select(QuizQuestion).where(QuizQuestion.quiz_run_id == run.id))
                    questions = q_result.scalars().all()
                    if questions and all(q.status in {"closed", "failed"} for q in questions):
                        last_close = max((q.closed_at or q.close_at) for q in questions)
                        run.result_publish_at = last_close + timedelta(seconds=run.result_delay_seconds)
                await session.commit()
            await _publish_due_results(bot)
        except asyncio.CancelledError:
            raise
        except Exception:
            log.exception("Scheduler cycle failed")
        await asyncio.sleep(max(3, interval_seconds))
