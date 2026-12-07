import unittest
from types import SimpleNamespace as NS
from utils.forward_context import forward_context


class ForwardTests(unittest.TestCase):
    def test_normal_hidden_user_and_channel(self):
        self.assertIn('не указал', forward_context(NS(forward_origin=None)))
        for origin, expected in [
            (NS(type='hidden_user', sender_user_name='Скрытый'), 'Скрытый'),
            (NS(type='user', sender_user=NS(full_name='Саша')), 'Саша'),
            (NS(type='channel', chat=NS(title='Канал', id=-1007), message_id=18), '18'),
            (NS(type='chat', sender_chat=NS(title='Группа', id=-7)), 'Группа'),
        ]:
            result = forward_context(NS(forward_origin=origin))
            self.assertIn('Пересылка: да', result)
            self.assertIn(expected, result)
