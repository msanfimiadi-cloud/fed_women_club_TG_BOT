import asyncio
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.types import Message, Chat, User, CallbackQuery
from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.fsm.storage.base import StorageKey

from admin_bot import bot, partner_confirmation as partner
from admin_bot.keyboards import ENTER_ADMIN, EXIT_ADMIN
from admin_bot.notification_store import NotificationStore


def message(text, user=1):
    return Message(message_id=1, date=datetime.now(timezone.utc),
        chat=Chat(id=user, type='private'), from_user=User(id=user, first_name='Test', is_bot=False), text=text)


@pytest.fixture
def store(tmp_path, monkeypatch):
    result = NotificationStore(tmp_path / 'bot.sqlite3')
    monkeypatch.setattr(bot, '_notification_store', result)
    return result


def buttons(markup):
    return {b.text for row in markup.keyboard for b in row}


def test_switch_clears_forms_and_persists_mode(store, monkeypatch):
    async def run():
        answers = AsyncMock()
        monkeypatch.setattr(Message, 'answer', answers)
        state = FSMContext(MemoryStorage(), StorageKey(bot_id=1, chat_id=1, user_id=1))
        await state.set_state(partner.Flow.amount)
        await state.update_data(token='unfinished')
        handler = AsyncMock()
        settings = SimpleNamespace(telegram_admin_ids={1})
        data = {'state': state, 'settings': settings}
        await bot.AdminModeMiddleware()(handler, message(EXIT_ADMIN), data)
        assert await state.get_state() is None
        assert await state.get_data() == {}
        assert NotificationStore(store._database_path).admin_client_mode(1)
        assert ENTER_ADMIN in buttons(answers.call_args.kwargs['reply_markup'])
        assert not partner.admin_allowed(message(''), settings)
        await bot.start(message('/start'), state, settings)
        assert ENTER_ADMIN in buttons(answers.call_args.kwargs['reply_markup'])
        assert EXIT_ADMIN not in buttons(answers.call_args.kwargs['reply_markup'])
        await bot.AdminModeMiddleware()(handler, message(ENTER_ADMIN), data)
        assert not store.admin_client_mode(1)
        assert EXIT_ADMIN in buttons(answers.call_args.kwargs['reply_markup'])
        handler.assert_not_awaited()
    asyncio.run(run())


@pytest.mark.parametrize('text', [ENTER_ADMIN, EXIT_ADMIN, '/admin'])
def test_non_admin_cannot_switch(store, monkeypatch, text):
    async def run():
        answers = AsyncMock()
        monkeypatch.setattr(Message, 'answer', answers)
        state = AsyncMock()
        await bot.AdminModeMiddleware()(AsyncMock(), message(text, 2),
            {'state': state, 'settings': SimpleNamespace(telegram_admin_ids={1})})
        state.clear.assert_not_awaited()
        assert answers.call_args.args[0] == 'Нет доступа.'
        assert not store.admin_client_mode(2)
    asyncio.run(run())


def test_old_admin_callbacks_blocked_in_client_mode(store, monkeypatch):
    async def run():
        store.set_admin_client_mode(1, True)
        answers = AsyncMock()
        monkeypatch.setattr(CallbackQuery, 'answer', answers)
        callback = CallbackQuery(id='test', from_user=message('').from_user, chat_instance='1', data='partner:delete:yes:1')
        handler = AsyncMock()
        await bot.AdminOnlyMiddleware({1})(handler, callback, {'event_from_user': callback.from_user})
        handler.assert_not_awaited()
        answers.assert_awaited_once()
    asyncio.run(run())


def test_partner_exit_keeps_admin_return_button(store, monkeypatch):
    async def run():
        store.set_admin_client_mode(1, True)
        answers = AsyncMock()
        monkeypatch.setattr(Message, 'answer', answers)
        monkeypatch.setattr(partner, 'api', AsyncMock(return_value={}))
        settings = SimpleNamespace(telegram_admin_ids={1})
        await partner.leave(message(partner.EXIT), AsyncMock(), settings)
        assert ENTER_ADMIN in buttons(answers.call_args.kwargs['reply_markup'])
        assert ENTER_ADMIN in buttons(partner.menu(admin=True))
        assert ENTER_ADMIN not in buttons(partner.menu())
        assert ENTER_ADMIN not in buttons(bot.public_onboarding_keyboard())
    asyncio.run(run())
