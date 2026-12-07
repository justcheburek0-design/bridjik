import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from application.services.chat_games import ChatGames


class ChatGamesTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'games.sqlite3'
        self.games = ChatGames(self.path)
        self.now = time.time()
        self.clock = patch('application.services.chat_games.time.time', return_value=self.now)
        self.mock_time = self.clock.start()
        self.addCleanup(self.clock.stop)

    def advance(self, seconds):
        self.now += seconds
        self.mock_time.return_value = self.now

    def test_defaults_have_no_fabricated_timestamps(self):
        state = self.games.status(1, 2)
        self.assertTrue(state['ok'])
        self.assertNotIn('pet', state)
        self.assertNotIn('relationship', state)
        self.assertFalse(state['boss']['active'])
        self.assertIsNone(state['boss']['started_at'])
        self.assertIsNone(state['boss']['updated_at'])
        self.assertIsNone(state['boss']['last_hit_at'])
        self.assertIsNone(state['boss']['defeated_at'])

    def test_persistence_and_scope(self):
        self.games.act(1, 2, 'boss_start')
        self.games.act(1, 2, 'boss_hit', 7)
        restored = ChatGames(self.path)
        self.assertEqual(restored.status(1, 2), self.games.status(1, 2))
        self.assertEqual(restored.status(1, 3)['boss']['hp'], 93)
        self.assertFalse(restored.status(2, 2)['boss']['active'])

    def test_tamagotchi_is_removed(self):
        for action in ('feed', 'pet', 'sleep', 'relationship'):
            self.assertEqual(self.games.act(1, 2, action), {'ok': False, 'error': 'invalid_action'})
        self.assertNotIn('pet', self.games.status(1, 2))

    def test_boss_lifecycle_victory_and_cooldown(self):
        self.assertEqual(self.games.act(1, 2, 'boss_hit', 1)['error'], 'no_active_boss')
        self.assertEqual(self.games.act(1, 2, 'boss_start')['boss']['hp'], 100)
        self.assertEqual(self.games.act(1, 2, 'boss_hit', 20)['boss']['hp'], 80)
        self.assertEqual(self.games.act(1, 3, 'boss_start')['error'], 'boss_active')
        self.assertEqual(self.games.act(1, 2, 'boss_status')['boss']['hp'], 80)
        self.assertEqual(self.games.act(1, 2, 'boss_hit', 20)['boss']['hp'], 60)
        self.assertTrue(self.games.act(1, 3, 'boss_hit', 20)['ok'])
        self.assertTrue(self.games.act(1, 4, 'boss_hit', 20)['ok'])
        self.assertTrue(self.games.act(1, 5, 'boss_hit', 19)['ok'])
        victory = self.games.act(1, 6, 'boss_hit', 20)
        self.assertTrue(victory['victory'])
        self.assertEqual(victory['damage'], 1)
        self.assertEqual(victory['boss']['hp'], 0)
        self.assertFalse(victory['boss']['active'])
        self.assertEqual(victory['boss']['defeated_at'], self.now)
        self.assertEqual(ChatGames(self.path).status(1, 6), self.games.status(1, 6))
        self.assertEqual(self.games.act(1, 7, 'boss_hit', 1)['error'], 'no_active_boss')
        self.assertEqual(self.games.act(1, 7, 'boss_start')['boss']['hp'], 100)
        self.assertTrue(self.games.act(1, 6, 'boss_hit', 1)['ok'])

    def test_invalid_values_do_not_mutate_or_consume_cooldowns(self):
        initial = self.games.status(1, 2)
        for action, values in (
            ('boss_hit', [0, -1, 21, 1.0, True, None, '1']),
            ('boss_start', [1]), ('boss_status', [1]),
        ):
            for value in values:
                with self.subTest(action=action, value=value):
                    self.assertEqual(self.games.act(1, 2, action, value), {
                        'ok': False, 'error': 'invalid_value',
                    })
                    self.assertEqual(self.games.status(1, 2), initial)
        self.assertEqual(self.games.act(1, 2, 'unknown')['error'], 'invalid_action')
        self.assertEqual(self.games.act(1, 2, 'relationship', 0)['error'], 'invalid_action')

    def test_concurrent_actions_cannot_reset_active_boss(self):
        other = ChatGames(self.path)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda games: games.act(1, 2, 'boss_start'),
                                    (self.games, other)))
        self.assertEqual(sum(result['ok'] for result in results), 1)
        self.assertEqual([r['error'] for r in results if not r['ok']], ['boss_active'])
        self.assertEqual(self.games.status(1, 2)['boss']['hp'], 100)


if __name__ == '__main__':
    unittest.main()
