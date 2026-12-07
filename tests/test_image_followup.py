import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from application.services.ai import AIService, AIServiceDeps, DEFAULT_ERROR_MESSAGE


class ImageFollowupTests(unittest.IsolatedAsyncioTestCase):
    async def test_failure_after_delivery_preserves_success_and_isolation(self):
        service = AIService.__new__(AIService)
        service.model = 'test'
        service._deps = AIServiceDeps(**{name: None for name in (
            'mb_api', 'mc_api', 'news_api', 'tavily_api', 'stickers_repo',
            'memory_repo', 'chat_logs_repo', 'config')})
        service._build_system_prompt = Mock(return_value='test')
        service._build_message_history = Mock(return_value=[])
        context = SimpleNamespace(user=None, chat=SimpleNamespace(id=7),
                                  prompt='draw', has_image=False)

        async def delivered(*args, deps, **kwargs):
            deps.delivered_images.append(123)
            raise RuntimeError('upstream 502')

        service._agent = SimpleNamespace(run=delivered)
        answer, _, _ = await service.complete(context, 'test')
        self.assertIn('Картинка готова', answer)
        self.assertEqual(service._deps.delivered_images, [])

        async def failed(*args, **kwargs):
            raise RuntimeError('upstream 502')

        service._agent.run = failed
        answer, _, _ = await service.complete(context, 'test')
        self.assertEqual(answer, DEFAULT_ERROR_MESSAGE)
