"""Recognize a top-level Cloudflare challenge and handle its confirmation control."""

from __future__ import annotations

import asyncio
import time
from weakref import WeakKeyDictionary, WeakSet

from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Frame, Locator, Page, Response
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

_CHALLENGE_FRAME_MARKERS = (
    "challenges.cloudflare.com",
    "/cdn-cgi/challenge-platform/",
)

_CONTROL_SELECTORS = (
    'input[type="checkbox"]',
    '[role="checkbox"]',
    'label[for="cb"]',
    ".ctp-checkbox-label",
)

_CONTROL_TEXTS = (
    "Verify you are human",
    "确认您是真人",
    "验证您是人类",
    "验证您是真人",
    "請驗證您是人類",
)

_BUSY_TEXTS = (
    "verifying",
    "checking",
    "正在验证",
    "验证中",
    "正在检查",
    "正在确认",
    "请稍候",
    "請稍候",
    "请稍后",
    "請稍後",
)

_CONTROL_STATE_JS = """function() {
    if (this.disabled || this.checked) return {ready: false};
    const container = this.closest('label') || this.parentElement;
    const labelText = container && container.innerText
        ? container.innerText.trim().slice(0, 500) : '';
    const inputRect = this.getBoundingClientRect();
    const marker = this.nextElementSibling;
    const markerRect = marker && marker.getBoundingClientRect
        ? marker.getBoundingClientRect() : null;
    const target = markerRect || inputRect;
    if (target.width < 16 || target.height < 16) return {ready: false};
    return {
        ready: true,
        x: target.x + target.width / 2,
        y: target.y + target.height / 2,
        labelText: labelText,
    };
}"""


class ChallengeDetector:
    MAX_AUTO_CLICKS = 2
    AUTO_CLICK_COOLDOWN = 8.0
    FRAME_SCAN_INTERVAL = 0.75

    def __init__(self) -> None:
        self._challenged: WeakSet[Page] = WeakSet()
        self._click_counts: WeakKeyDictionary[Page, int] = WeakKeyDictionary()
        self._last_clicks: WeakKeyDictionary[Page, float] = WeakKeyDictionary()
        self._last_scans: WeakKeyDictionary[Page, float] = WeakKeyDictionary()

    def observe_response(self, response: Response) -> None:
        """Track the current document per tab, including agent-driven navigations."""
        if not response.request.is_navigation_request() or 300 <= response.status < 400:
            return
        frame = response.frame
        if frame.parent_frame is not None:
            return
        if response.headers.get("cf-mitigated", "").lower() == "challenge":
            if frame.page not in self._challenged:
                self._click_counts.pop(frame.page, None)
                self._last_clicks.pop(frame.page, None)
                self._last_scans.pop(frame.page, None)
            self._challenged.add(frame.page)
        else:
            self._challenged.discard(frame.page)
            self._click_counts.pop(frame.page, None)
            self._last_clicks.pop(frame.page, None)
            self._last_scans.pop(frame.page, None)

    async def is_challenge(self, page: Page) -> bool:
        for attempt in range(3):
            if page.is_closed():
                raise RuntimeError("浏览器标签页已关闭，请重新打开目标页面")
            try:
                dom_challenge = bool(await page.evaluate(_CHALLENGE_PAGE))
            except PlaywrightError:
                # The execution context can disappear during a redirect.
                if attempt == 2:
                    if page in self._challenged:
                        return True
                    raise
                await asyncio.sleep(0.15)
                continue
            if page in self._challenged:
                # Some challenges clear by replacing the document in place. Once
                # our confirmation click has been accepted, do not keep the page
                # blocked on the response header alone.
                if self._click_counts.get(page, 0) and not dom_challenge:
                    self._challenged.discard(page)
                    return False
                return True
            return dom_challenge
        return False

    async def has_cleared(self, page: Page, timeout: int) -> bool:
        # A normal response replaces the challenge flag before the new document
        # is usable. Do not hand a half-loaded page back to the agent.
        try:
            if await self.is_challenge(page):
                return False
            await page.wait_for_load_state("domcontentloaded", timeout=timeout)
            return not await self.is_challenge(page)
        except PlaywrightTimeoutError:
            return False
        except PlaywrightError:
            # A redirect can briefly destroy the current execution context.
            if page.is_closed():
                raise RuntimeError("浏览器标签页已关闭，请重新打开目标页面")
            return False

    @staticmethod
    def _is_challenge_frame(frame: Frame) -> bool:
        url = (frame.url or "").lower()
        return not url or url == "about:blank" or any(
            marker in url for marker in _CHALLENGE_FRAME_MARKERS
        )

    @staticmethod
    async def _control_is_busy(item: Locator) -> bool:
        try:
            text = await item.evaluate(
                "el => ((el.closest('label') || el.parentElement)?.innerText || '')"
            )
        except PlaywrightError:
            return False
        text = str(text or "").lower()
        return any(marker in text for marker in _BUSY_TEXTS)

    @staticmethod
    async def _click_first_available(frame: Frame, selector: str, check_state: bool = False) -> bool:
        locator = frame.locator(selector)
        try:
            count = await locator.count()
        except PlaywrightError:
            return False
        for index in range(min(count, 3)):
            item: Locator = locator.nth(index)
            try:
                if not await item.is_visible() or not await item.is_enabled():
                    continue
                if check_state and await item.is_checked():
                    continue
                if await ChallengeDetector._control_is_busy(item):
                    continue
                await item.scroll_into_view_if_needed(timeout=500)
                await item.click(timeout=1500)
                return True
            except PlaywrightError:
                continue
        return False

    async def _click_via_cdp(self, frame: Frame, allow_unlabelled: bool) -> bool:
        """Reach Turnstile controls rendered inside a closed shadow root."""
        try:
            session = await frame.page.context.new_cdp_session(frame)
        except PlaywrightError:
            return False
        try:
            await session.send("DOM.enable")
            document = await session.send("DOM.getDocument", {"depth": -1, "pierce": True})
            candidates: list[tuple[int, int]] = []
            stack = [document["root"]]
            while stack:
                node = stack.pop()
                stack.extend(node.get("shadowRoots") or [])
                stack.extend(node.get("children") or [])
                if node.get("contentDocument"):
                    stack.append(node["contentDocument"])
                if (node.get("nodeName") or "").upper() != "INPUT":
                    continue
                raw_attrs = node.get("attributes") or []
                attrs = dict(zip(raw_attrs[::2], raw_attrs[1::2]))
                if (attrs.get("type") or "").lower() != "checkbox":
                    continue
                aria_label = (attrs.get("aria-label") or "").lower()
                labelled = any(text.lower() in aria_label for text in _CONTROL_TEXTS)
                if not labelled and not allow_unlabelled:
                    continue
                backend_id = node.get("backendNodeId")
                if backend_id is not None:
                    candidates.append((2 if labelled else 1, backend_id))

            for _, backend_id in sorted(candidates, reverse=True)[:3]:
                resolved = await session.send("DOM.resolveNode", {"backendNodeId": backend_id})
                object_id = (resolved.get("object") or {}).get("objectId")
                if not object_id:
                    continue

                async def read_state() -> dict:
                    state = await session.send(
                        "Runtime.callFunctionOn",
                        {
                            "objectId": object_id,
                            "functionDeclaration": _CONTROL_STATE_JS,
                            "returnByValue": True,
                        },
                    )
                    return (state.get("result") or {}).get("value") or {}

                click_target = await read_state()
                if not click_target.get("ready"):
                    continue
                label_text = str(click_target.get("labelText") or "").lower()
                if any(marker in label_text for marker in _BUSY_TEXTS):
                    return False
                # The checkbox is animated in shortly before its click handler is
                # ready. Give the widget a beat, then re-check before clicking.
                await asyncio.sleep(0.6)
                if frame.is_detached():
                    return False
                click_target = await read_state()
                if not click_target.get("ready"):
                    continue
                label_text = str(click_target.get("labelText") or "").lower()
                if any(marker in label_text for marker in _BUSY_TEXTS):
                    return False
                if frame == frame.page.main_frame:
                    click_x = float(click_target["x"])
                    click_y = float(click_target["y"])
                else:
                    frame_element = await frame.frame_element()
                    await frame_element.scroll_into_view_if_needed(timeout=500)
                    frame_box = await frame_element.bounding_box()
                    if not frame_box:
                        continue
                    click_x = frame_box["x"] + float(click_target["x"])
                    click_y = frame_box["y"] + float(click_target["y"])
                await frame.page.mouse.move(click_x, click_y)
                await frame.page.mouse.down()
                await asyncio.sleep(0.05)
                await frame.page.mouse.up()
                return True
            return False
        except PlaywrightError:
            return False
        finally:
            try:
                await session.detach()
            except Exception:
                pass

    async def _click_visible_control(self, frame: Frame, allow_unlabelled: bool) -> bool:
        for selector in _CONTROL_SELECTORS:
            if await self._click_first_available(
                frame, selector, check_state="checkbox" in selector
            ):
                return True
        for text in _CONTROL_TEXTS:
            locator = frame.get_by_text(text, exact=False)
            try:
                count = await locator.count()
            except PlaywrightError:
                continue
            for index in range(min(count, 3)):
                item = locator.nth(index)
                try:
                    if not await item.is_visible() or not await item.is_enabled():
                        continue
                    await item.scroll_into_view_if_needed(timeout=500)
                    await item.click(timeout=1500)
                    return True
                except PlaywrightError:
                    continue
        return await self._click_via_cdp(frame, allow_unlabelled)

    async def try_interactive(self, page: Page) -> bool:
        """Click the visible Turnstile confirmation control when Cloudflare renders one."""
        if page.is_closed():
            return False
        attempts = self._click_counts.get(page, 0)
        if attempts >= self.MAX_AUTO_CLICKS:
            return False
        now = time.monotonic()
        if now - self._last_clicks.get(page, 0.0) < self.AUTO_CLICK_COOLDOWN:
            return False
        if now - self._last_scans.get(page, 0.0) < self.FRAME_SCAN_INTERVAL:
            return False
        self._last_scans[page] = now

        frames = [
            (frame, True)
            for frame in page.frames
            if not frame.is_detached() and frame != page.main_frame and self._is_challenge_frame(frame)
        ]
        # Some Cloudflare variants render the widget directly in the challenge
        # document. Checking the main frame last avoids selecting ordinary page
        # controls, while still covering those variants.
        frames.append((page.main_frame, False))
        for frame, allow_unlabelled in frames:
            if frame.is_detached():
                continue
            if await self._click_visible_control(frame, allow_unlabelled):
                self._click_counts[page] = attempts + 1
                self._last_clicks[page] = time.monotonic()
                return True
        return False
