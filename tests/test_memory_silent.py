import unittest
from types import SimpleNamespace
from unittest.mock import Mock
from pydantic_ai import Agent
from application.services.ai_tools import register_tools


class SilentMemoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_visible_default_and_silent_for_both_scopes(self):
        agent = Agent('test')
        register_tools(agent)
        function = agent._function_toolset.tools['save_memory'].function
        for scope in ('chat', 'user'):
            for silent in (False, True):
                with self.subTest(scope=scope, silent=silent):
                    repo = Mock()
                    repo.get_chat_memories.return_value = []
                    repo.get_user_memories.return_value = []
                    deps = SimpleNamespace(memory_repo=repo, memory_updates=[],
                                           require_message_context=lambda: (7, 8))
                    kwargs = {'silent': True} if silent else {}
                    result = await function(SimpleNamespace(deps=deps), 'факт', scope=scope, **kwargs)
                    self.assertEqual(deps.memory_updates, [] if silent else ['факт'])
                    if silent:
                        self.assertNotIn('факт', result)
                    method = repo.add_chat_memory if scope == 'chat' else repo.add_user_memory
                    method.assert_called_once()
