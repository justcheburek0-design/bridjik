import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from application.services.media import MediaService


class RichDeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def test_ordinary_answer_uses_rich_without_heading(self):
        message = SimpleNamespace(bot=object())
        placeholder = SimpleNamespace(delete=AsyncMock())
        text = '**Бриджик на максималках**\n\n> Цитата\n\n- Получить сообщение'
        with patch('application.services.rich_messages.send_rich', new=AsyncMock(return_value={'message_id': 10})) as send:
            result = await MediaService.long_text(object(), placeholder, message, text)
        send.assert_awaited_once_with(message.bot, message, text)
        placeholder.delete.assert_awaited_once()
        self.assertEqual(result, [(10, text)])
