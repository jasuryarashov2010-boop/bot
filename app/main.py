from __future__ import annotations

import asyncio
import hmac
import json
import logging
from contextlib import suppress

from aiohttp import web
from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.redis import RedisStorage
from aiogram.types import Update
from redis.asyncio import Redis

from app.config import settings
from app.db import init_db, engine
from app.handlers.user import router as user_router
from app.handlers.admin import router as admin_router
from app.handlers.polls import router as poll_router
from app.services.scheduler import scheduler_loop


logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
log = logging.getLogger("asarlar-bot")


async def create_dispatcher() -> tuple[Bot, Dispatcher, Redis]:
    redis = Redis.from_url(settings.redis_url, decode_responses=False, health_check_interval=30)
    await redis.ping()
    storage = RedisStorage(redis=redis)
    bot = Bot(token=settings.bot_token)
    dp = Dispatcher(storage=storage)
    dp.include_router(user_router)
    dp.include_router(admin_router)
    dp.include_router(poll_router)
    return bot, dp, redis


async def run_polling(bot: Bot, dp: Dispatcher) -> None:
    scheduler_task = asyncio.create_task(scheduler_loop(bot, settings.scheduler_interval))
    try:
        await dp.start_polling(bot, allowed_updates=["message", "callback_query", "poll"])
    finally:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task


async def run_webhook(bot: Bot, dp: Dispatcher) -> None:
    if not settings.public_base_url:
        raise RuntimeError("WEBHOOK_URL yoki RENDER_EXTERNAL_URL sozlanmagan.")
    if not settings.webhook_secret or len(settings.webhook_secret) < 16:
        raise RuntimeError("WEBHOOK_SECRET kamida 16 belgidan iborat bo‘lishi kerak.")

    path = f"/telegram/{settings.webhook_secret}"
    expected_secret = settings.webhook_secret

    async def health(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "service": "asarlar-dunyosi-bot"})

    async def webhook(request: web.Request) -> web.Response:
        supplied = request.headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(supplied, expected_secret):
            return web.json_response({"ok": False, "error": "unauthorized"}, status=401)
        try:
            data = await request.json()
            update = Update.model_validate(data, context={"bot": bot})
            await dp.feed_update(bot, update)
            return web.json_response({"ok": True})
        except Exception:
            log.exception("Webhook update processing failed")
            # A 5xx response lets Telegram retry the update. Critical handlers use
            # database uniqueness constraints to make repeated actions safe.
            return web.json_response({"ok": False, "error": "processing_failed"}, status=500)

    app = web.Application(client_max_size=2 * 1024 * 1024)
    app.router.add_get("/healthz", health)
    app.router.add_post(path, webhook)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, host="0.0.0.0", port=settings.port)
    await site.start()

    webhook_url = f"{settings.public_base_url}{path}"
    await bot.set_webhook(
        url=webhook_url,
        secret_token=expected_secret,
        allowed_updates=["message", "callback_query", "poll"],
        drop_pending_updates=False,
    )
    log.info("Webhook service started at %s/healthz", settings.public_base_url)

    scheduler_task = asyncio.create_task(scheduler_loop(bot, settings.scheduler_interval))
    try:
        await asyncio.Event().wait()
    finally:
        scheduler_task.cancel()
        with suppress(asyncio.CancelledError):
            await scheduler_task
        await runner.cleanup()


async def main() -> None:
    if not settings.admin_ids:
        raise RuntimeError("ADMIN_IDS yoki OWNER_ID sozlanmagan. Admin Telegram ID sini kiriting.")
    await init_db()
    bot, dp, redis = await create_dispatcher()
    try:
        if settings.app_mode.lower() == "polling":
            await run_polling(bot, dp)
        else:
            await run_webhook(bot, dp)
    finally:
        await bot.session.close()
        await redis.aclose()
        await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
