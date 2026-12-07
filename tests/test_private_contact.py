import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock
from pydantic_ai import Agent
from application.services.private_messages import PrivateMessages
from application.services.chat_freezes import ChatFreezes
from application.services.ai_tools import register_tools
from application.middleware.dm_contacts import DMContactsMiddleware


class ContactTests(unittest.IsolatedAsyncioTestCase):
    async def test_tracking_and_tool_with_legacy_evidence(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / 'dm.db'
            repo = PrivateMessages(path)
            user = NS(id=8, full_name='Саша', username='sasha', is_bot=False)
            event = NS(chat=NS(id=7, type='group'), from_user=user, reply_to_message=None)
            middleware = DMContactsMiddleware(repo)
            handler = AsyncMock()
            await middleware(handler, event, {})
            self.assertFalse(repo.has_written(8))
            ids = ChatFreezes(Path(d) / 'ids.db')
            ids.observe(7, user)
            logs = Mock()
            logs.has_incoming_messages.return_value = False
            ctx = NS(deps=NS(current_message=event, private_messages=repo,
                             chat_freezes=ids, chat_logs_repo=logs))
            agent = Agent('test')
            register_tools(agent)
            tool = agent._function_toolset.tools['check_private_contact'].function
            self.assertEqual(json.loads(await tool(ctx, '@sasha'))['status'], 'unknown')
            logs.has_incoming_messages.return_value = True
            result = await tool(ctx, '@sasha')
            self.assertEqual(json.loads(result)['status'], 'wrote')
            self.assertNotIn('secret', result)
            logs.has_incoming_messages.return_value = False
            event.chat.type = 'private'
            await middleware(handler, event, {})
            self.assertTrue(PrivateMessages(path).has_written(8))
            self.assertEqual(json.loads(await tool(ctx))['status'], 'wrote')
            self.assertIn('Уточни', await tool(ctx, '@unknown'))
            self.assertFalse(json.loads(await tool(ctx))['delivery_guaranteed'])
            logs.get_recent_messages.assert_not_called()
            self.assertNotIn('get_private_messages', agent._function_toolset.tools)
            from presentation.handlers.commands import user as commands
            self.assertFalse(hasattr(commands, 'cmd_dm_consent'))
            self.assertFalse(hasattr(commands, 'cmd_dm_disclosure'))
