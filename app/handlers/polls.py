from aiogram import Router
from aiogram.types import Poll

from app.services.scheduler import persist_poll_update

router = Router(name="poll_updates")


@router.poll()
async def poll_state_update(poll: Poll):
    await persist_poll_update(poll)
