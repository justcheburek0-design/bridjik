import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from pydantic_ai import Agent
from application.services.ai_tools import register_tools
from application.services.chat_freezes import ChatFreezes


class ChatFreezeTests(unittest.IsolatedAsyncioTestCase):
    async def test_scope_persistence_identity_tool_and_unfreeze(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'freeze.sqlite3'
            repo = ChatFreezes(path)
            user = SimpleNamespace(id=8, full_name='Саша', username='sasha', is_bot=False)
            repo.observe(7, user)
            agent = Agent('test')
            register_tools(agent)
            tool = agent._function_toolset.tools['freeze_replies'].function
            message = SimpleNamespace(chat=SimpleNamespace(id=7), from_user=user,
                                      reply_to_message=None, bot=SimpleNamespace(
                                          get_chat_member=AsyncMock(return_value=SimpleNamespace(status='member', user=user))))
            deps = SimpleNamespace(current_message=message, chat_freezes=repo, action_notes=[])
            ctx = SimpleNamespace(deps=deps)
            await tool(ctx, target='@sasha', minutes=30)
            self.assertTrue(repo.frozen(7, 8))
            self.assertFalse(repo.frozen(9, 8))
            self.assertTrue(ChatFreezes(path).frozen(7, 8))
            self.assertIn('30 мин', deps.action_notes[0])
            self.assertIn('/unfreeze', deps.action_notes[0])
            await tool(ctx, target='Саша', unfreeze=True)
            self.assertFalse(repo.frozen(7, 8))
            self.assertIn('🔥', deps.action_notes[-1])
            from presentation.handlers.commands.user import cmd_unfreeze
            from unittest.mock import Mock
            repo.set(7, 8, 5)
            message.answer = AsyncMock()
            legacy = Mock()
            await cmd_unfreeze(message, SimpleNamespace(_deps=deps), legacy)
            self.assertFalse(repo.frozen(7, 8))
            legacy.clear_freeze.assert_called_once_with(8)
            message.answer.assert_awaited_once_with('🔥 Ответы разморожены')
            repo.observe(7, SimpleNamespace(id=9, full_name='Саша', username='other', is_bot=False))
            result = await tool(ctx, target='Саша')
            self.assertIn('Уточни', result)
            self.assertFalse(repo.frozen(7, 9))
            await tool(ctx, target='@other', minutes=120, offended=True)
            self.assertTrue(repo.frozen(7, 8))
            self.assertFalse(repo.frozen(7, 9))
            self.assertIn('30 мин', deps.action_notes[-1])
            await tool(ctx, minutes=5, offended=True, peace_phrase='Бриджик, мир')
            self.assertFalse(repo.reconcile(9, 8, 'Бриджик, мир'))
            self.assertFalse(repo.reconcile(7, 9, 'Бриджик, мир'))
            self.assertFalse(repo.reconcile(7, 8, 'нет'))
            self.assertTrue(ChatFreezes(path).reconcile(7, 8, 'БРИДЖИК, МИР'))
            self.assertFalse(repo.frozen(7, 8))
            self.assertFalse(repo.reconcile(7, 8, 'Бриджик, мир'))
            repo.set(7, 8, 1)
            with patch('application.services.chat_freezes.time.time', return_value=10**12):
                self.assertFalse(repo.frozen(7, 8))
