import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, cast
from unittest.mock import patch

from application.services.creative_play import CreativePlay


class CreativePlayTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory(dir=os.environ.get('TMPDIR'))
        self.addCleanup(self.directory.cleanup)
        self.path = Path(self.directory.name) / 'creative.sqlite3'
        self.play = CreativePlay(self.path)

    def test_private_state_persistence_and_chat_isolation(self):
        self.assertEqual(self.play.get(1), {'ok': True, 'state': '', 'chaos': None})
        for state in ('{"drawing_answer":"кот"}', 'Детектив: виновник — дворецкий'):
            result = self.play.save(1, state)
            self.assertEqual(result, {'ok': True})
            self.assertEqual(CreativePlay(self.path).get(1)['state'], state)
            self.assertEqual(self.play.get(2)['state'], '')
            json.dumps(self.play.get(1))
        self.assertTrue(self.play.save(1, '')['ok'])
        self.assertEqual(self.play.get(1)['state'], '')

    def test_state_bounds_and_invalid_types_preserve_previous_state(self):
        state = 'я' * 20000
        self.assertTrue(self.play.save(1, state)['ok'])
        self.assertEqual(self.play.save(1, state + 'x')['error'], 'state_too_long')
        for invalid in (None, {}, [], 7, b'text'):
            self.assertEqual(self.play.save(1, cast(Any, invalid)), {'ok': False, 'error': 'invalid_state'})
        self.assertEqual(self.play.get(1)['state'], state)

    def test_roll_defaults_and_actual_random_bounds(self):
        result = self.play.roll()
        self.assertTrue(result['ok'])
        self.assertEqual((result['sides'], result['count']), (20, 1))
        for sides in (2, 1000):
            result = self.play.roll(sides, 20)
            self.assertTrue(result['ok'])
            self.assertEqual(len(result['rolls']), 20)
            self.assertTrue(all(1 <= value <= sides for value in result['rolls']))
            self.assertEqual(result['total'], sum(result['rolls']))
            json.dumps(result)

    def test_roll_uses_randbelow_and_inclusive_endpoints(self):
        with patch('application.services.creative_play.secrets.randbelow', side_effect=[0, 999]) as rand:
            result = self.play.roll(1000, 2)
        self.assertEqual(result['rolls'], [1, 1000])
        self.assertEqual(rand.call_args_list, [((1000,),), ((1000,),)])

    def test_roll_rejects_out_of_bounds_and_nonintegers(self):
        for invalid in (1, 1001, 0, -3, True, False, 2.0, '20', None):
            self.assertEqual(self.play.roll(cast(Any, invalid))['error'], 'invalid_sides')
        for invalid in (0, 21, -1, True, 1.0, '1', None):
            self.assertEqual(self.play.roll(20, cast(Any, invalid))['error'], 'invalid_count')

    def test_chaos_options_and_reply_bounds(self):
        for options in (self.play.ROLES, self.play.STYLES, self.play.BELIEFS):
            self.assertGreaterEqual(len(set(options)), 15)
        with patch('application.services.creative_play.secrets.randbelow', side_effect=[0, 3]):
            first = self.play.chaos(1)
            second = self.play.chaos(2)
        self.assertEqual(first['replies'], 2)
        self.assertEqual(second['replies'], 5)
        for result in (first, second):
            self.assertTrue(result['ok'])
            self.assertIn(result['role'], self.play.ROLES)
            self.assertIn(result['style'], self.play.STYLES)
            self.assertIn(result['belief'], self.play.BELIEFS)
            self.assertEqual(result['remaining'], result['replies'])
            json.dumps(result)

    def test_chaos_can_reactivate_immediately_after_reopen(self):
        with patch('application.services.creative_play.time.time', return_value=1000):
            self.assertTrue(self.play.chaos(1)['ok'])
            self.play.consume_chaos(1)
            reopened = CreativePlay(self.path)
            result = reopened.chaos(1)
            self.assertTrue(result['ok'])
            self.assertEqual(reopened.get(1)['chaos']['remaining'], result['replies'])

    def test_consume_expiry_persistence_and_independent_game_state(self):
        self.play.save(1, 'секретный ответ')
        self.assertEqual(self.play.consume_chaos(1), '')
        with patch('application.services.creative_play.time.time', return_value=1000):
            activation = self.play.chaos(1)
            reopened = CreativePlay(self.path)
            self.assertEqual(reopened.get(1)['state'], 'секретный ответ')
            self.assertIsNone(reopened.get(2)['chaos'])
            self.assertEqual(reopened.consume_chaos(2), '')
            for remaining in range(activation['replies'], 0, -1):
                self.assertEqual(reopened.get(1)['chaos']['remaining'], remaining)
                self.assertEqual(reopened.consume_chaos(1), activation['instruction'])
            self.assertEqual(reopened.consume_chaos(1), '')
            self.assertIsNone(reopened.get(1)['chaos'])
            self.assertTrue(reopened.chaos(1)['ok'])
            self.assertEqual(reopened.get(1)['state'], 'секретный ответ')
        with patch('application.services.creative_play.time.time', return_value=1300):
            self.assertTrue(reopened.chaos(1)['ok'])
        before = reopened.get(1)['chaos']
        reopened.save(1, 'новый ответ')
        self.assertEqual(reopened.get(1)['chaos'], before)

    def test_activation_cooldown_does_not_expire_unused_replies(self):
        with patch('application.services.creative_play.time.time', return_value=1000):
            activation = self.play.chaos(1)
        with patch('application.services.creative_play.time.time', return_value=2000):
            self.assertEqual(self.play.consume_chaos(1), activation['instruction'])

    def test_concurrent_activation_and_consumption_are_atomic(self):
        with ThreadPoolExecutor(max_workers=6) as pool:
            activations = list(pool.map(self.play.chaos, [1] * 6))
        successful = [result for result in activations if result['ok']]
        self.assertEqual(len(successful), 6)
        budget = self.play.get(1)['chaos']['replies']
        with ThreadPoolExecutor(max_workers=6) as pool:
            instructions = list(pool.map(self.play.consume_chaos, [1] * 10))
        self.assertEqual(sum(bool(value) for value in instructions), budget)
        self.assertIsNone(self.play.get(1)['chaos'])

    def test_connections_closed_on_success_and_exception(self):
        real_connect = sqlite3.connect
        connections = []

        def connect(*args, **kwargs):
            db = real_connect(*args, **kwargs)
            connections.append(db)
            return db

        with patch('application.services.creative_play.sqlite3.connect', side_effect=connect):
            play = CreativePlay(self.path)
            play.get(1)
            play.save(1, 'answer')
            play.chaos(1)
            play.chaos(1)  # Immediate reactivation must close too.
            play.consume_chaos(1)
            play.consume_chaos(2)  # Empty return must close too.
            with self.assertRaises(sqlite3.OperationalError):
                with play.connect() as db:
                    db.execute('SELECT * FROM nonexistent_creative_table')
        self.assertEqual(len(connections), 8)
        for db in connections:
            with self.assertRaises(sqlite3.ProgrammingError):
                db.execute('SELECT 1')


if __name__ == '__main__':
    unittest.main()
