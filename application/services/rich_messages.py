"""Rich Bot API transport independent of the installed aiogram schema."""
import logging
from html import escape
import re

import aiohttp

log = logging.getLogger(__name__)


def use_rich(text: str) -> bool:
    return len(text) <= 30000 and bool(re.search(
        r'(?m)^#{1,6} |^\|.+\|\s*$|^> |^:::details|<details[ >]', text))


def normalize_details(text: str) -> str:
    # Compatibility with the previously advertised unsupported directive.
    def replace(match):
        title, body = match.group(1), match.group(2)
        return '<details><summary>' + escape(title) + '</summary>\n' + escape(body) + '\n</details>'
    return re.sub(r'(?m)^:::details[^\S\n]*([^\n]*)\n([\s\S]*?)^:::[^\S\n]*(?=\n|$)', replace, text)


def normalize_buttons(text: str) -> str:
    """Translate legacy URL keyboards into actual rich button blocks in place."""
    def replace(match):
        rows = []
        for row in match.group(1).split(';'):
            buttons = []
            for entry in row.split(','):
                label, separator, url = entry.partition('|')
                label, url = label.strip(), url.strip()
                if separator and label and url.lower().startswith(('https://', 'http://', 'tg://')):
                    buttons.append('<tg-button type="url" url="' + escape(url, quote=True) + '">' + escape(label) + '</tg-button>')
            if buttons:
                rows.append('<tg-button-row>' + ''.join(buttons) + '</tg-button-row>')
        return '\n\n' + '\n'.join(rows) + '\n\n' if rows else match.group(0)
    return re.sub(r'\[kb:([^\]]+)\]', replace, text, flags=re.IGNORECASE)


async def send_rich(bot, message, text: str):
    """Return a raw Message dict, or None on a definite API rejection.

    Transport errors propagate: retrying as a plain message could duplicate a
    successfully delivered message whose response was lost.
    """
    payload = {
        'chat_id': message.chat.id,
        'rich_message': {'markdown': normalize_buttons(normalize_details(text))},
        'reply_parameters': {'message_id': message.message_id,
                             'allow_sending_without_reply': True},
    }
    if message.message_thread_id:
        payload['message_thread_id'] = message.message_thread_id
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=40)) as session:
        async with session.post(
            f'https://api.telegram.org/bot{bot.token}/sendRichMessage', json=payload
        ) as response:
            data = await response.json()
            if data.get('ok'):
                return data['result']
            log.warning('rich_message.rejected code=%s', data.get('error_code'))
            if data.get('error_code') == 429 or response.status >= 500:
                raise RuntimeError('Rich message temporarily unavailable')
            return None
