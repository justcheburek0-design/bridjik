"""Dependency Injection container."""

from __future__ import annotations

from application.services.ai import AIService
from application.services.game import GameService
from application.services.reminders import ReminderService
from application.services.reminder_ai import ReminderAI
from application.services.media import MediaService

# from application.services.rag import RAGService  # RAG disabled
from application.services.strings import StringsService
from application.services.subscription import SubscriptionService
from core.config import Config
from infrastructure.bot import create_bot, create_dispatcher
from infrastructure.telegram_history import TelegramHistory
from infrastructure.search_archive import SearchArchive
from infrastructure.external.gemini import GeminiAPI
from infrastructure.external.mb_api import MineBridgeAPI
from infrastructure.external.mc_api import MinecraftAPI
from infrastructure.external.news_api import NewsAPI
from infrastructure.external.tavily_api import TavilyAPI
from infrastructure.openai_client import create_openai_client
from infrastructure.repositories.chat_logs import ChatLogsRepository
from infrastructure.repositories.freezes import FreezesRepository
from infrastructure.repositories.history import HistoryRepository
from infrastructure.repositories.memories import MemoryRepository
from infrastructure.repositories.stickers import StickersRepository
from presentation.formatters import Formatter
from presentation.keyboards import KeyboardBuilder


class Container:
    """Dependency injection container."""

    def __init__(self):
        # Core
        self.config = Config()
        self.config.validate()

        # Infrastructure
        self.bot = create_bot(self.config.BOT_TOKEN)
        self.dispatcher = create_dispatcher()
        self.openai_client = create_openai_client(
            self.config.OPENAI_API_KEY,
            self.config.OPENAI_BASE_URL,
        )

        # Repositories
        self.history_repo = HistoryRepository(self.config.HISTORY_FILE, self.config.DM_MAX_MESSAGES)
        self.chat_logs_repo = ChatLogsRepository(
            self.config.CHAT_LOGS_FILE, self.config.GROUP_MAX_MESSAGES
        )
        self.freezes_repo = FreezesRepository(self.config.FREEZES_FILE)
        self.stickers_repo = StickersRepository(self.config.STICKERS_FILE)
        self.memory_repo = MemoryRepository(self.config.MEMORIES_FILE)

        # External APIs
        self.mc_api = MinecraftAPI(self.config.MC_SERVER_HOST, self.config.MC_CACHE_TTL)
        self.mb_api = MineBridgeAPI(self.config.MB_HOST)
        self.gemini_api = GeminiAPI(self.config.GOOGLE_API_KEY, self.config.GEMINI_MODEL)
        self.news_api = NewsAPI()
        self.tavily_api = TavilyAPI(self.config.TAVILY_API_KEY)

        self.telegram_history = TelegramHistory(self.config, self.chat_logs_repo)

        self.reminders = ReminderService(self.config.DATA_DIR / "reminders.sqlite3", self.bot)

        # Services
        self.subscription_service = SubscriptionService(self.bot, self.config.CHANNEL)
        self.game_service = GameService(self.memory_repo)
        # self.rag_service = RAGService(self.config, self.mc_api, self.mb_api)  # RAG disabled
        self.rag_service = None
        self.ai_service = AIService(
            client=self.openai_client,
            history_repo=self.history_repo,
            chat_logs_repo=self.chat_logs_repo,
            model=self.config.AI_MODEL,
            mb_api=self.mb_api,
            mc_api=self.mc_api,
            news_api=self.news_api,
            tavily_api=self.tavily_api,
            config=self.config,
            stickers_repo=self.stickers_repo,
            memory_repo=self.memory_repo,
            rag_service=self.rag_service,
        )
        self.search_archive = SearchArchive(self.config.DATA_DIR / "search.sqlite3", self.telegram_history, self.chat_logs_repo)
        from application.services.creative_play import CreativePlay
        from application.services.private_messages import PrivateMessages
        self.ai_service._deps.creative_play = CreativePlay(self.config.DATA_DIR / "creative_play.sqlite3")
        self.ai_service._deps.private_messages = PrivateMessages(self.config.DATA_DIR / "private_messages.sqlite3")
        from application.services.chat_games import ChatGames
        self.ai_service._deps.chat_games = ChatGames(self.config.DATA_DIR / "chat_games.sqlite3")
        from application.services.chat_freezes import ChatFreezes
        self.ai_service._deps.chat_freezes = ChatFreezes(self.config.DATA_DIR / "chat_freezes.sqlite3")
        self.ai_service._deps.search_archive = self.search_archive
        self.ai_service.telegram_history = self.telegram_history
        self.reminders.generate = ReminderAI(self.openai_client, self.config, self.chat_logs_repo, self.telegram_history)
        self.ai_service._deps.reminders = self.reminders
        self.media_service = MediaService(
            self.bot,
            self.config.BOT_TOKEN,
            self.config,
            self.stickers_repo,
            self.memory_repo,
            self.openai_client,
        )
        self.strings_service = StringsService(self.config)

        # Presentation
        self.keyboard_builder = KeyboardBuilder(
            self.config.CHANNEL, self.config.SUPPORT_URL, self.config.DONATE_URL
        )
        self.formatter = Formatter()

    def get_handler_dependencies(self) -> dict:
        """Get dependencies dict for handlers."""
        return {
            "config": self.config,
            "bot": self.bot,
            "subscription_service": self.subscription_service,
            "game_service": self.game_service,
            "ai_service": self.ai_service,
            "media_service": self.media_service,
            # "rag_service": self.rag_service,  # RAG disabled
            "strings_service": self.strings_service,
            "mc_api": self.mc_api,
            "mb_api": self.mb_api,
            "gemini_api": self.gemini_api,
            "news_api": self.news_api,
            "tavily_api": self.tavily_api,
            "keyboard_builder": self.keyboard_builder,
            "formatter": self.formatter,
            "freezes_repo": self.freezes_repo,
            "history_repo": self.history_repo,
            "chat_logs_repo": self.chat_logs_repo,
            "stickers_repo": self.stickers_repo,
            "memory_repo": self.memory_repo,
        }
