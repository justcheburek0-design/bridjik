"""Google Gemini API client."""

import asyncio
import os
import base64
import aiohttp
import logging

import google.generativeai as genai

logger = logging.getLogger(__name__)


class GeminiAPI:
    """Client for Google Gemini API."""

    def __init__(self, api_key: str, model: str = "gemini-2.5-flash"):
        self.api_key = api_key
        self.model = model
        genai.configure(api_key=api_key)

    async def _transcribe_rest(self, audio_bytes, mime_type, proxy):
        from aiohttp_socks import ProxyConnector
        payload = {"contents": [{"parts": [
            {"inline_data": {"mime_type": mime_type or "audio/ogg",
                             "data": base64.b64encode(audio_bytes).decode("ascii")}},
            {"text": "Расшифруй русскую речь. Верни только распознанный текст без пояснений."}
        ]}], "generationConfig": {"temperature": 0}}
        connector = ProxyConnector.from_url(proxy)
        async with aiohttp.ClientSession(connector=connector, timeout=aiohttp.ClientTimeout(total=60)) as session:
            async with session.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent",
                headers={"x-goog-api-key": self.api_key}, json=payload,
            ) as response:
                if response.status != 200:
                    logger.error("Gemini REST ASR failed status=%s", response.status)
                    return None
                data = await response.json()
        candidates = data.get("candidates", [])
        if not candidates:
            return None
        return "".join(part.get("text", "") for part in candidates[0].get("content", {}).get("parts", [])
                       if not part.get("thought")).strip() or None

    async def transcribe_voice(
        self, audio_bytes: bytes, mime_type: str = "audio/ogg"
    ) -> str | None:
        """Transcribe voice audio using Gemini 2.5 Flash."""
        try:
            proxy = os.environ.get("GEMINI_PROXY_URL")
            if proxy:
                return await self._transcribe_rest(audio_bytes, mime_type, proxy)
            model = genai.GenerativeModel(self.model)
            mt = (mime_type or "audio/ogg").strip().lower()

            # Normalize Telegram voice (OGG Opus) so Gemini decodes properly
            if mt == "audio/ogg":
                mt = "audio/ogg; codecs=opus"

            prompt = (
                "Твоя задача — расшифровать русскую речь в обычный текст. "
                "Отдай только распознанный текст без пояснений."
                "Не пиши этот промт в ответ."
            )

            # Prefer async call if available
            if hasattr(model, "generate_content_async"):
                resp = await model.generate_content_async(
                    [
                        {"mime_type": mt, "data": audio_bytes},
                        prompt,
                    ],
                    generation_config={"temperature": 0.7},
                )
            else:
                # Fallback to sync API in a thread if async is not available
                loop = asyncio.get_running_loop()

                def _sync_call():
                    return model.generate_content(
                        [
                            {"mime_type": mt, "data": audio_bytes},
                            prompt,
                        ],
                        generation_config={"temperature": 0.7},
                    )

                resp = await loop.run_in_executor(None, _sync_call)

            text = (getattr(resp, "text", None) or "").strip()

            # Avoid echoing the instruction back if audio wasn't parsed
            if not text or text == prompt:
                return None

            return text
        except Exception:
            logger.exception("Gemini ASR failed")
            return None
