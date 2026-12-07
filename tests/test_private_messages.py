import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from pydantic_ai import Agent
from application.services.ai_tools import register_tools
from application.services.chat_freezes import ChatFreezes
from application.services.private_messages import PrivateMessages


class PrivateMessagesTests(unittest.IsolatedAsyncioTestCase):
    async def test_consent_delivery_and_cooldown(self):
        with tempfile.TemporaryDirectory() as d:
            repo = PrivateMessages(Path(d) / 'dm.db')
            identities = ChatFreezes(Path(d) / 'users.db')
            user = NS(id=8, full_name='Саша', username='sasha', is_bot=False)
            identities.observe(-1007, user)
            bot = NS(get_chat_member=AsyncMock(return_value=NS(status='member', user=user)),
                     send_message=AsyncMock(return_value=NS(message_id=10)))
            message = NS(chat=NS(id=-1007, type='supergroup'), bot=bot)
            deps = NS(current_message=message, private_messages=repo, chat_freezes=identities, action_notes=[])
            agent = Agent('test')
            register_tools(agent)
            tool = agent._function_toolset.tools['private_note'].function
            ctx = NS(deps=deps)
            self.assertTrue(repo.allowed(8))
            repo.consent(8, False)
            self.assertEqual(json.loads(await tool(ctx)), [])
            self.assertFalse(json.loads(await tool(ctx, '@sasha', 'Секрет'))['ok'])
            bot.send_message.assert_not_called()
            repo.consent(8, True)
            self.assertTrue(PrivateMessages(Path(d) / 'dm.db').allowed(8))
            self.assertEqual(json.loads(await tool(ctx))[0]['id'], 8)
            self.assertTrue(json.loads(await tool(ctx, '@sasha', 'Секрет'))['ok'])
            bot.send_message.assert_awaited_once_with(8, 'Секрет', parse_mode=None)
            self.assertFalse(json.loads(await tool(ctx, '@sasha', 'Ещё'))['ok'])
            repo.consent(8, False)
            self.assertFalse(repo.allowed(8))
            self.assertEqual(json.loads(await tool(ctx)), [])
            identities.observe(-1008, user)
            self.assertIn('Уточни', await tool(ctx, '@unknown', 'test'))

    async def test_group_cannot_opt_in_and_delivery_failure(self):
        with tempfile.TemporaryDirectory() as d:
            repo = PrivateMessages(Path(d) / 'dm.db')
            self.assertTrue(repo.allowed(8))
            repo.consent(8, False)
            self.assertFalse(repo.reserve(7, 8)['ok'])
            repo.consent(8, True)
            self.assertTrue(repo.reserve(7, 8)['ok'])
            self.assertFalse(repo.reserve(9, 8)['ok'])
            repo.consent(9, True)
            self.assertFalse(repo.reserve(7, 9)['ok'])

    async def test_both_limits_expire_at_30_seconds_and_optout_persists(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'dm.db'
            repo = PrivateMessages(path)
            with patch('application.services.private_messages.time.time', return_value=1000):
                self.assertTrue(repo.reserve(7, 8)['ok'])
            with patch('application.services.private_messages.time.time', return_value=1029.9):
                self.assertFalse(repo.reserve(9, 8)['ok'])
                self.assertFalse(repo.reserve(7, 9)['ok'])
            with patch('application.services.private_messages.time.time', return_value=1030):
                self.assertTrue(repo.reserve(9, 8)['ok'])
                self.assertTrue(repo.reserve(7, 9)['ok'])
            repo.consent(8, False)
            restored = PrivateMessages(path)
            self.assertFalse(restored.allowed(8))
            with patch('application.services.private_messages.time.time', return_value=2000):
                self.assertFalse(restored.reserve(1, 8)['ok'])

