"""Offline HTML rendering in a bounded, disposable browser process."""
import asyncio
import sys

_slots = asyncio.Semaphore(1)


async def render_html(html: str, width: int = 1024, height: int = 1024) -> bytes:
    if not 320 <= width <= 1600 or not 320 <= height <= 1600:
        raise ValueError('Dimensions must be between 320 and 1600 pixels')
    if len(html.encode()) > 200_000:
        raise ValueError('HTML exceeds 200 KB')
    async with _slots:
        process = await asyncio.create_subprocess_exec(
            sys.executable, '-m', 'application.services.html_image', str(width), str(height),
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            output, error = await asyncio.wait_for(process.communicate(html.encode()), 35)
            if process.returncode or not output.startswith(b'\x89PNG\r\n\x1a\n'):
                raise RuntimeError('HTML rendering failed')
            return output
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()


async def _worker():
    from playwright.async_api import async_playwright
    html = sys.stdin.buffer.read(200_001).decode()
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        try:
            context = await browser.new_context(
                java_script_enabled=False, service_workers='block',
                viewport={'width': int(sys.argv[1]), 'height': int(sys.argv[2])},
            )
            await context.route('**/*', lambda route: route.abort())
            page = await context.new_page()
            policy = "default-src 'none'; style-src 'unsafe-inline'; img-src data:; font-src data:; frame-src 'none'; object-src 'none'; base-uri 'none'"
            await page.set_content('<meta http-equiv="Content-Security-Policy" content="' + policy + '">' + html, timeout=15000)
            sys.stdout.buffer.write(await page.screenshot(type='png', animations='disabled', timeout=15000))
        finally:
            await browser.close()


if __name__ == '__main__':
    asyncio.run(_worker())
