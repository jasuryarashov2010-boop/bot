from aiogram.fsm.state import State, StatesGroup


class AdminStates(StatesGroup):
    contest_title = State()
    contest_description = State()
    contest_start = State()
    contest_end = State()
    channel_contest = State()
    channel_data = State()
    quiz_contest = State()
    quiz_file = State()
    quiz_start = State()
    quiz_duration = State()
    quiz_gap = State()
    quiz_result_delay = State()
    quiz_preview = State()
    reading_contest = State()
    reading_title = State()
    reading_description = State()
    reading_due = State()
    broadcast_text = State()
    broadcast_confirm = State()
    prize_title = State()
    prize_nomination = State()
    prize_position = State()
    prize_quantity = State()
    prize_description = State()


class UserStates(StatesGroup):
    reading_submission = State()
