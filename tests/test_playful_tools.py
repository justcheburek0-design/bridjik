import unittest
from pydantic_ai import Agent
from application.services.ai_tools import register_tools


class PlayfulToolsTests(unittest.TestCase):
    def test_removed_detector_and_preserved_tools(self):
        agent = Agent('test')
        register_tools(agent)
        tools = agent._function_toolset.tools
        self.assertNotIn('contradiction_sources', tools)
        for name in ('chat_game', 'search_messages', 'draw_html', 'freeze_replies'):
            self.assertIn(name, tools)
