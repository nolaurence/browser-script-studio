"""Recognize a top-level challenge without interacting with its verification controls."""

from __future__ import annotations

import asyncio
from weakref import WeakSet

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, Response
from playwright.async_api import TimeoutError as PlaywrightTimeoutError


# An ordinary login page can embed Turnstile. Its iframe or script alone does
# not mean Cloudflare has replaced the requested document with a challenge.
_CHALLENGE_PAGE = r"""() => {
    const title = document.title.trim().toLowerCase();
    const challenge = document.querySelector(
        '#challenge-form, #challenge-running, #challenge-stage, #cf-challenge-running'
    );
    if (challenge && (window._cf_chl_opt || document.querySelector(
        'script[src*="/cdn-cgi/challenge-platform/"]'
    ))) return true;
    if (!/^(just a moment|attention required|请稍候|稍等片刻|请稍等)/i.test(title)) return false;
    const text = (document.body?.innerText || '').slice(0, 3000).toLowerCase();
    return Boolean(challenge) || /performing security verification|verifying you are human|verify you are human|checking your browser|正在验证您是否是真人|验证您是真人|正在执行安全验证/.test(text);
}"""


class ChallengeDetector:
    def __init__(self) -> None:
        self._challenged: WeakSet[Page] = WeakSet()

    def observe_response(self, response: Response) -> None:
        """Track the current document per tab, including agent-driven navigations."""
        if not response.request.is_navigation_request() or 300 <= response.status < 400:
            return
        frame = response.frame
        if frame.parent_frame is not None:
            return
        if response.headers.get("cf-mitigated", "").lower() == "challenge":
            self._challenged.add(frame.page)
        else:
            self._challenged.discard(frame.page)

    async def is_challenge(self, page: Page) -> bool:
        for attempt in range(3):
            if page.is_closed():
                raise RuntimeError("浏览器标签页已关闭，请重新打开目标页面")
            if page in self._challenged:
                return True
            try:
                return bool(await page.evaluate(_CHALLENGE_PAGE))
            except PlaywrightError:
                # The execution context can disappear during a redirect.
                if attempt == 2:
                    raise
                await asyncio.sleep(0.15)
        return False

    async def has_cleared(self, page: Page, timeout: int) -> bool:
        # A normal response replaces the challenge flag before the new document
        # is usable. Do not hand a half-loaded page back to the agent.
        if await self.is_challenge(page):
            return False
        try:
            await page.wait_for_load_state("domcontentloaded", timeout=timeout)
        except PlaywrightTimeoutError:
            return False
        return not await self.is_challenge(page)
