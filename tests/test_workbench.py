"""Exercise Umi's production output against the real FastAPI and WebSocket routes."""

import asyncio
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import uvicorn
from fastapi import FastAPI, WebSocket
from fastapi.responses import HTMLResponse
from playwright.async_api import async_playwright, expect

from tests.helpers import headless_config
from app import main, storage
from app.runner import ScriptRunner


def make_test_server():
    # A tiny viewer upstream lets us verify the same-origin relay without X11.
    server = FastAPI(lifespan=main.lifespan)

    @server.get("/viewer/vnc.html")
    async def viewer():
        return HTMLResponse("""
            <p>Connecting</p>
            <script>
              const path = new URLSearchParams(location.search).get('path');
              const ws = new WebSocket('ws://' + location.host + path, ['binary']);
              ws.onopen = () => ws.send(new Uint8Array([42]));
              ws.onmessage = async ({data}) => {
                if (new Uint8Array(await data.arrayBuffer())[0] === 42) {
                  document.querySelector('p').textContent = 'Connected';
                }
              };
            </script>
        """)

    @server.websocket("/viewer/socket")
    async def viewer_socket(ws: WebSocket):
        await ws.accept(subprotocol="binary")
        await ws.send_bytes(await ws.receive_bytes())
        await ws.receive()

    server.mount("/", main.app)
    return server


@unittest.skipUnless((main.STATIC_DIR / "index.html").is_file(), "Build web/ before running UI tests")
class WorkbenchTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        data = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, OPENAI_API_KEY="", DEEPSEEK_API_KEY=""))
        self.enterContext(
            patch.multiple(
                storage,
                DATA_DIR=data,
                SCRIPTS_DIR=data / "scripts",
                RUNS_DIR=data / "runs",
                CONFIG_FILE=data / "config.json",
            )
        )
        self.enterContext(patch("app.runner.DATA_DIR", data))
        self.enterContext(patch("app.runner.BrowserConfig", side_effect=headless_config))
        self.runner = ScriptRunner()
        self.runner.verification_grace_seconds = 0
        sock = self.enterContext(socket.socket())
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        self.origin = f"http://127.0.0.1:{port}"
        self.enterContext(
            patch.multiple(
                main,
                runner=self.runner,
                NOVNC_HTTP_BASE=f"{self.origin}/viewer",
                NOVNC_WS_URL=f"ws://127.0.0.1:{port}/viewer/socket",
                VNC_PASSWORD="test-viewer",
            )
        )
        server = uvicorn.Server(uvicorn.Config(make_test_server(), log_level="error"))
        task = asyncio.create_task(server.serve(sockets=[sock]))

        async def shutdown():
            server.should_exit = True
            await asyncio.wait_for(task, 15)

        self.addAsyncCleanup(shutdown)
        async with asyncio.timeout(10):
            while not server.started:
                if task.done():
                    await task
                await asyncio.sleep(0.05)

        playwright = await self.enterAsyncContext(async_playwright())
        browser = await playwright.chromium.launch()
        self.addAsyncCleanup(browser.close)
        context = await browser.new_context(color_scheme="light")
        self.addAsyncCleanup(context.close)
        self.page = await context.new_page()
        self.errors = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.set_default_timeout(8000)
        await self.page.goto(self.origin)
        self.run_button = self.page.get_by_role("button", name="运行全部")
        self.editor = self.page.get_by_label("YAML 脚本", exact=True)
        await expect(self.run_button).to_be_enabled()

    async def test_theme_layout_and_editing(self):
        page = self.page
        root = page.locator("html")
        await expect(root).to_have_attribute("data-theme", "light")
        for element in (self.run_button, page.locator(".brand-logo"), page.locator(".ant-tabs-ink-bar")):
            await expect(element).to_have_css("background-color", "rgb(22, 119, 255)")
        light = await self.editor.evaluate("node => getComputedStyle(node).color")
        await page.emulate_media(color_scheme="dark")
        await expect(root).to_have_attribute("data-theme", "dark")
        for element in (self.run_button, page.locator(".brand-logo"), page.locator(".ant-tabs-ink-bar")):
            await expect(element).to_have_css("background-color", "rgb(22, 104, 220)")
        self.assertNotEqual(light, await self.editor.evaluate("node => getComputedStyle(node).color"))
        await page.get_by_role("button", name="新建").click()
        await self.editor.fill("- wait: 0.5")
        await page.get_by_role("button", name="切换到浅色模式").click()
        await expect(self.editor).to_have_value("- wait: 0.5")
        await self.editor.press("Control+s")
        await expect(page.get_by_text("脚本已保存")).to_be_visible()
        await page.reload()
        await expect(root).to_have_attribute("data-theme", "light")
        await expect(self.editor).to_have_value("- wait: 0.5")
        other_tab = await page.context.new_page()
        await other_tab.goto(self.origin)
        await other_tab.get_by_role("button", name="切换到深色模式").click()
        await expect(root).to_have_attribute("data-theme", "dark")
        await expect(self.editor).to_have_value("- wait: 0.5")
        await other_tab.close()
        await page.get_by_role("button", name="脚本库").click()
        await page.get_by_role("menuitem", name="示例：GitHub 仓库检索与登录接管").click()
        await page.get_by_label("变量 repo").fill("test-project")
        await expect(page.locator(".step-title").filter(has_text="test-project")).to_be_visible()
        for width in (390, 1024, 1440):
            await page.set_viewport_size({"width": width, "height": 850})
            await page.wait_for_function("""() => [...document.querySelectorAll('.toolbar, .studio-header')]
                .every(el => el.scrollWidth <= el.clientWidth + 1)""")
            self.assertEqual(await page.evaluate("document.body.scrollWidth"), width)
        self.assertEqual(self.errors, [])

    async def test_verification_handoff_over_websocket(self):
        context = await self.runner.ensure_browser()
        tab = await context.get_current_page()
        await tab.route(
            "https://studio.test/check",
            lambda route: route.fulfill(
                status=403,
                headers={"cf-mitigated": "challenge"},
                content_type="text/html",
                body="Verification",
            ),
        )
        await tab.route(
            "https://studio.test/done",
            lambda route: route.fulfill(
                content_type="text/html",
                body="<title>Ready</title>",
            ),
        )
        await self.editor.fill("- goto: https://studio.test/check\n- wait: 0.1")
        await self.editor.press("Control+s")
        await expect(self.page.get_by_text("脚本已保存")).to_be_visible()
        await self.run_button.click()
        page = self.page
        verify = page.get_by_role("button", name="验证完成，继续")
        await expect(verify).to_be_visible()
        await expect(page.get_by_role("button", name="重启浏览器")).to_be_disabled()
        await expect(page.frame_locator("iframe").locator("p")).to_have_text("Connected")
        frame = page.frames[-1]
        await page.get_by_role("button", name="切换到深色模式").click()
        await expect(page.locator("html")).to_have_attribute("data-theme", "dark")
        self.assertFalse(frame.is_detached())
        async with page.expect_response("**/api/resume") as response:
            await verify.click()
        self.assertEqual((await response.value).status, 409)
        await expect(verify).to_be_visible()
        run_id = self.runner.state["run_id"]
        await page.reload()
        await expect(verify).to_be_visible()
        await expect(page.frame_locator("iframe").locator("p")).to_have_text("Connected")
        self.assertEqual(self.runner.state["run_id"], run_id)
        self.assertIs(await context.get_current_page(), tab)
        await tab.goto("https://studio.test/done")
        await verify.click()
        await expect(self.run_button).to_be_enabled()
        await expect(page.locator(".step-success")).to_have_count(2)
        await page.get_by_role("tab", name="运行历史").click()
        await page.locator(".history-row").first.click()
        await expect(page.locator(".code-pre").first).to_contain_text("Ready")
        self.assertEqual(self.errors, [])
