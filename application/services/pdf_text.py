"""Bounded PDF text extraction in a disposable process; no OCR."""
import asyncio
import sys


async def extract_pdf(data: bytes) -> str:
    if len(data) > 15 * 1024 * 1024:
        return 'PDF больше 15 МБ: попроси файл меньшего размера.'
    process = await asyncio.create_subprocess_exec(
        sys.executable, '-m', 'application.services.pdf_text',
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        output, _ = await asyncio.wait_for(process.communicate(data), 20)
        if process.returncode:
            return 'Не удалось прочитать PDF: файл повреждён или защищён.'
        return output.decode()
    except asyncio.TimeoutError:
        return 'PDF слишком сложный: извлечение текста превысило 20 секунд.'
    finally:
        if process.returncode is None:
            process.kill()
            await process.wait()


def _worker():
    import io
    import resource
    from pypdf import PdfReader
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024,) * 2)
    reader = PdfReader(io.BytesIO(sys.stdin.buffer.read(15 * 1024 * 1024 + 1)))
    if reader.is_encrypted and not reader.decrypt(''):
        print('PDF защищён паролем. Нужна незашифрованная копия.')
        return
    pieces = []
    count = 0
    for i, page in enumerate(reader.pages):
        if i >= 40 or count >= 24000:
            pieces.append('[Остаток PDF не прочитан: лимит 40 страниц / 24000 символов.]')
            break
        text = (page.extract_text() or '').strip()
        if text:
            remaining = 24000 - count
            pieces.append(f'[Страница {i + 1}]\n' + text[:remaining])
            if len(text) > remaining:
                pieces.append('[Текст страницы обрезан.]')
            count += len(text[:remaining])
    print('\n\n'.join(pieces) if pieces else 'В PDF нет извлекаемого текста. Это может быть скан; OCR не подключён.')


if __name__ == '__main__':
    _worker()
