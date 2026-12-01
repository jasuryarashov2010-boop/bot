from __future__ import annotations

import secrets
from datetime import datetime, timezone

from sqlalchemy import select, func
from sqlalchemy.exc import IntegrityError

from app.db import SessionLocal, User, Contest, ContestParticipant, ContestChannel, ReferralCode, Referral


def new_code() -> str:
    return secrets.token_urlsafe(9).replace("-", "a").replace("_", "b")[:12]


async def ensure_user(telegram_user) -> User:
    async with SessionLocal() as session:
        user = await session.get(User, telegram_user.id)
        now = datetime.now(timezone.utc)
        if user is None:
            user = User(
                telegram_id=telegram_user.id,
                username=telegram_user.username,
                first_name=telegram_user.first_name or "",
                last_name=telegram_user.last_name,
                created_at=now,
                last_seen_at=now,
            )
            session.add(user)
        else:
            user.username = telegram_user.username
            user.first_name = telegram_user.first_name or ""
            user.last_name = telegram_user.last_name
            user.last_seen_at = now
        await session.commit()
        return user


async def save_pending_referral(user_id: int, code: str) -> None:
    async with SessionLocal() as session:
        user = await session.get(User, user_id)
        if user and not user.pending_referral_code:
            exists = await session.get(ReferralCode, code)
            if exists and exists.referrer_user_id != user_id:
                user.pending_referral_code = code
                await session.commit()


async def list_active_contests():
    async with SessionLocal() as session:
        result = await session.execute(
            select(Contest).where(Contest.status.in_(["active", "scheduled"])).order_by(Contest.created_at.desc())
        )
        return result.scalars().all()


async def get_contest(contest_id: int):
    async with SessionLocal() as session:
        return await session.get(Contest, contest_id)


async def get_required_channels(contest_id: int):
    async with SessionLocal() as session:
        result = await session.execute(
            select(ContestChannel).where(ContestChannel.contest_id == contest_id, ContestChannel.is_required.is_(True))
        )
        return result.scalars().all()


async def register_participant(user_id: int, contest_id: int, display_name: str) -> tuple[bool, str]:
    async with SessionLocal() as session:
        contest = await session.get(Contest, contest_id)
        if not contest or contest.status not in {"active", "scheduled"}:
            return False, "Bu tanlov hozirda ro‘yxatdan o‘tish uchun ochiq emas."
        now = datetime.now(timezone.utc)
        # Scheduled contests accept early registration; starts_at is the event/test
        # start, not the registration opening time. Registration closes at ends_at.
        if contest.ends_at and now > contest.ends_at:
            contest.status = "completed"
            await session.commit()
            return False, "Tanlov yakunlangan. Ishtirokingiz uchun rahmat!"
        existing = await session.execute(
            select(ContestParticipant).where(
                ContestParticipant.contest_id == contest_id,
                ContestParticipant.user_id == user_id,
            )
        )
        if existing.scalar_one_or_none():
            return True, "Siz ushbu tanlovda avval ro‘yxatdan o‘tgansiz."

        participant = ContestParticipant(contest_id=contest_id, user_id=user_id, display_name=display_name)
        session.add(participant)
        user = await session.get(User, user_id)
        if user and user.pending_referral_code:
            referral_code = await session.get(ReferralCode, user.pending_referral_code)
            if referral_code and referral_code.contest_id == contest_id and referral_code.referrer_user_id != user_id:
                referrer_participant = await session.execute(
                    select(ContestParticipant).where(
                        ContestParticipant.contest_id == contest_id,
                        ContestParticipant.user_id == referral_code.referrer_user_id,
                    )
                )
                if referrer_participant.scalar_one_or_none():
                    session.add(Referral(
                        contest_id=contest_id,
                        referrer_user_id=referral_code.referrer_user_id,
                        referred_user_id=user_id,
                        status="qualified",
                        qualified_at=datetime.now(timezone.utc),
                    ))
            user.pending_referral_code = None
        try:
            await session.commit()
            return True, "Tabriklaymiz! Siz tanlov ishtirokchisiga aylandingiz."
        except IntegrityError:
            await session.rollback()
            return True, "Siz ushbu tanlovda avval ro‘yxatdan o‘tgansiz."


async def get_or_create_referral_link(user_id: int, contest_id: int, bot_username: str) -> str:
    async with SessionLocal() as session:
        result = await session.execute(
            select(ReferralCode).where(
                ReferralCode.contest_id == contest_id,
                ReferralCode.referrer_user_id == user_id,
            )
        )
        row = result.scalar_one_or_none()
        if row is None:
            row = ReferralCode(code=new_code(), contest_id=contest_id, referrer_user_id=user_id)
            session.add(row)
            await session.commit()
        return f"https://t.me/{bot_username}?start=ref_{row.code}"


async def get_referral_stats(user_id: int, contest_id: int) -> tuple[int, list[tuple[int, int]]]:
    async with SessionLocal() as session:
        count_result = await session.execute(
            select(func.count(Referral.id)).where(
                Referral.contest_id == contest_id,
                Referral.referrer_user_id == user_id,
                Referral.status == "qualified",
            )
        )
        total = int(count_result.scalar_one() or 0)
        top_result = await session.execute(
            select(Referral.referrer_user_id, func.count(Referral.id).label("cnt"))
            .where(Referral.contest_id == contest_id, Referral.status == "qualified")
            .group_by(Referral.referrer_user_id)
            .order_by(func.count(Referral.id).desc())
            .limit(100)
        )
        top = [(int(uid), int(cnt)) for uid, cnt in top_result.all()]
        return total, top


async def get_referral_leaderboard(contest_id: int | None = None, limit: int = 10):
    async with SessionLocal() as session:
        query = select(Referral.referrer_user_id, func.count(Referral.id).label("cnt"))
        query = query.where(Referral.status == "qualified")
        if contest_id is not None:
            query = query.where(Referral.contest_id == contest_id)
        query = query.group_by(Referral.referrer_user_id).order_by(func.count(Referral.id).desc()).limit(limit)
        rows = (await session.execute(query)).all()
        output = []
        for user_id, count in rows:
            user = await session.get(User, user_id)
            name = user.first_name if user else f"ID {user_id}"
            output.append((name, int(count)))
        return output


async def check_membership(bot, user_id: int, channel) -> bool:
    try:
        member = await bot.get_chat_member(channel.chat_id, user_id)
        status = getattr(member, "status", "")
        if status in {"creator", "administrator", "member"}:
            return True
        if status == "restricted":
            return bool(getattr(member, "is_member", False))
        return False
    except Exception:
        # API error is not treated as proof that the user is unsubscribed.
        raise
