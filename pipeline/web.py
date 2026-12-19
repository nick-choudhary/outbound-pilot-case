"""Read a page as text. Plain HTTP first; a headless browser for pages that need JavaScript.

The browser is optional. Without Playwright installed, JavaScript pages stay unread and the
company is held, never passed.
"""
import asyncio

from verify_fit import USER_AGENT, allowed, fetch, to_text

RENDER_TIMEOUT_MS = 25_000
SETTLE_MS = 1_500
IDLE_TIMEOUT_MS = 12_000


def static_text(url):
    """Return (final_url, text), or (url, "") when the page cannot be read."""
    status, body, final_url = fetch(url)
    return (final_url, to_text(body)) if status == 200 else (url, "")


def browser_available():
    try:
        import playwright.async_api  # noqa: F401
        return True
    except ImportError:
        return False


async def _render_all(urls, workers):
    from playwright.async_api import async_playwright
    results = {}
    gate = asyncio.Semaphore(workers)
    async with async_playwright() as play:
        browser = await play.chromium.launch()
        context = await browser.new_context(user_agent=USER_AGENT)

        async def one(url):
            async with gate:
                page = await context.new_page()
                try:
                    response = await page.goto(url, wait_until="domcontentloaded", timeout=RENDER_TIMEOUT_MS)
                    if response is None or response.status >= 400:
                        return
                    try:  # trust centers load their content after the page itself
                        await page.wait_for_load_state("networkidle", timeout=IDLE_TIMEOUT_MS)
                    except Exception:
                        pass
                    await page.wait_for_timeout(SETTLE_MS)
                    # inner_text keeps one line per visible element, which the badge rules rely on.
                    results[url] = (page.url, await page.inner_text("body", timeout=RENDER_TIMEOUT_MS))
                except Exception:
                    pass  # an unreadable page is the same as no page: the company is held
                finally:
                    await page.close()

        await asyncio.gather(*(one(url) for url in urls))
        await browser.close()
    return results


def render(urls, workers=6):
    """Render pages in a headless browser. Returns {url: (final_url, visible_text)} for pages that loaded."""
    urls = [url for url in dict.fromkeys(urls) if allowed(url)]
    if not urls or not browser_available():
        return {}
    return asyncio.run(_render_all(urls, workers))
