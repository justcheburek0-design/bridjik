import unittest
from application.services.rich_messages import use_rich


class RichMessageTests(unittest.TestCase):
    def test_structured_and_plain(self):
        self.assertTrue(use_rich('## Итоги\nТекст'))
        self.assertTrue(use_rich('| План | Дата |\n| --- | --- |'))
        self.assertTrue(use_rich(':::details Источник\nЦитата\n:::'))
        self.assertFalse(use_rich('Привет!'))
        self.assertFalse(use_rich('## Заголовок\n' + 'x' * 30000))
