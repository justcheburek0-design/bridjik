"""Record incoming private contact, including commands handled before AI."""
from aiogram import BaseMiddleware


class DMContactsMiddleware(BaseMiddleware):
    def __init__(self, repository):
        self.repository = repository

    async def __call__(self, handler, event, data):
        if event.chat.type == 'private' and event.from_user and not event.from_user.is_bot:
            self.repository.observe_incoming(event.from_user.id)
        return await handler(event, data)
