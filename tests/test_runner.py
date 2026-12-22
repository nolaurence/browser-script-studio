"""Offline integration tests with a local Chromium and synthetic site responses."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.language_models.fake_chat_models import FakeListChatModel
from playwright.async_api import Route

from tests.helpers import headless_config
from app.runner import ScriptRunner, _jev_start_url
from app.verification import ChallengeDetector


class JevStartUrlTests(unittest.TestCase):
    def test_non_navigation_prompts_do_not_pick_a_start_url(self):
        for goal in (
            "不要打开 https://studio.test/",
            "搜索 https://studio.test/ 相关信息",
            "打开 https://studio.test/ 或 https://other.test/",
            "打开 file:///tmp/example.html",
            "打开 https:///missing-host",
        ):
            with self.subTest(goal=goal):
                self.assertIsNone(_jev_start_url(goal))


async def wait_for_status(runner, status):
    async with asyncio.timeout(12):
        while runner.state["status"] != status:
            if runner._run_task and runner._run_task.done():
                raise AssertionError(runner.state["logs"])
            await asyncio.sleep(0.05)


def model_response(actions):
    return json.dumps(
        {
            "current_state": {"evaluation_previous_goal": "Unknown", "memory": "", "next_goal": "Test"},
            "action": actions,
        }
    )


class BrowserTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        data = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(patch("app.runner.DATA_DIR", Path(data)))
        self.enterContext(patch("app.runner.load_config", return_value={"tool_calling_method": "raw"}))
        self.save_run = self.enterContext(patch("app.runner.save_run_record"))
        self.enterContext(patch("app.runner.BrowserConfig", side_effect=headless_config))
        self.runner = ScriptRunner()
        self.runner.verification_grace_seconds = 0
        self.addAsyncCleanup(self.runner.shutdown)
        self.ctx = await self.runner.ensure_browser()
        self.page = await self.ctx.get_current_page()
        self.visits = []
        await self.page.context.route("https://studio.test/**", self.serve)

    async def serve(self, route: Route):
        url = route.request.url
        self.visits.append(url)
        headers = {"content-type": "text/html"}
        body = "<title>Target</title><p>Ready</p>"
        if url.endswith("/check"):
            headers["cf-mitigated"] = "challenge"
            body = "<title>Review</title><p>Please wait</p>"
        if url.endswith("/interstitial"):
            body = "<title>Just a moment...</title><h1>Performing security verification</h1>"
        if url.endswith("/login"):
            body = '<title>Login</title><iframe src="/check"></iframe>'
        if url.endswith("/interactive"):
            headers["cf-mitigated"] = "challenge"
            body = """
                <title>Just a moment...</title>
                <h1>Performing security verification</h1>
                <iframe src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/if/ov2"></iframe>
                <script>
                  addEventListener('message', (event) => {
                    if (event.data === 'verified') location.href = 'https://studio.test/target';
                  });
                </script>
            """
        if url.endswith("/interactive-closed"):
            headers["cf-mitigated"] = "challenge"
            body = """
                <title>Just a moment...</title>
                <h1>Performing security verification</h1>
                <iframe style="border: 0; width: 300px; height: 65px"
                  src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/if/closed"></iframe>
                <script>
                  addEventListener('message', (event) => {
                    if (event.data === 'verified') {
                      document.title = 'Target';
                      document.body.innerHTML = '<p>Ready</p>';
                    }
                  });
                </script>
            """
        if url.endswith("/verifying"):
            headers["cf-mitigated"] = "challenge"
            body = """
                <title>Just a moment...</title>
                <iframe style="border: 0; width: 300px; height: 65px"
                  src="https://challenges.cloudflare.com/cdn-cgi/challenge-platform/h/g/turnstile/if/verifying"></iframe>
                <script>
                  window.verificationClicks = 0;
                  addEventListener('message', (event) => {
                    if (event.data === 'clicked') window.verificationClicks += 1;
                  });
                </script>
            """
        await route.fulfill(status=403 if "cf-mitigated" in headers else 200, headers=headers, body=body)

    async def finish(self):
        await asyncio.wait_for(self.runner._run_task, 15)
        self.assertEqual(self.runner.state["status"], "idle")
        return self.runner.state["steps"]

    def fake_model(self, *responses):
        model = FakeListChatModel(responses=list(responses))
        self.enterContext(patch("browser_use.agent.service.SKIP_LLM_API_KEY_VERIFICATION", True))
        self.enterContext(patch("app.runner.build_llm", return_value=(model, False)))
        return model

    async def test_challenge_waits_and_rechecks_before_continuing_on_same_page(self):
        await self.runner.start_run("- goto: https://studio.test/check\n- wait: 0.1")
        await wait_for_status(self.runner, "waiting_human")
        state = self.runner.get_snapshot()
        self.assertTrue(state["verification_required"])
        self.assertEqual([step["status"] for step in state["steps"]], ["waiting_human", "pending"])
        with self.assertRaisesRegex(RuntimeError, "尚未完成"):
            await self.runner.resume()
        self.assertEqual(self.runner.state["status"], "waiting_human")
        with self.assertRaisesRegex(RuntimeError, "重启浏览器"):
            await self.runner.restart_browser()
        # Cloudflare may serve the original URL again after the user verifies.
        await self.page.route(
            "https://studio.test/check",
            lambda route: route.fulfill(content_type="text/html", body="<title>Target</title>"),
            times=1,
        )
        await self.page.reload()
        await self.runner.resume()
        steps = await self.finish()
        self.assertEqual([step["status"] for step in steps], ["success", "success"])
        self.assertIn("Target", steps[0]["result"])
        self.assertEqual(steps[0]["url_after"], "https://studio.test/check")
        self.assertIs(await self.ctx.get_current_page(), self.page)
        self.assertEqual(self.visits.count("https://studio.test/check"), 1)
        self.assertFalse(self.runner.get_snapshot()["verification_required"])

    async def test_dom_fallback_stop_and_explicit_pause(self):
        await self.runner.start_run("- goto: https://studio.test/interstitial\n- wait: 0.1")
        await wait_for_status(self.runner, "waiting_human")
        await self.runner.stop()
        self.assertEqual([step["status"] for step in await self.finish()], ["stopped", "stopped"])
        self.assertFalse(self.runner.get_snapshot()["verification_required"])
        await self.runner.start_run("- pause: 手动接管")
        await wait_for_status(self.runner, "waiting_human")
        self.assertFalse(self.runner.get_snapshot()["verification_required"])
        await self.runner.resume()
        self.assertEqual((await self.finish())[0]["status"], "success")

    async def test_widget_on_an_ordinary_page_does_not_block_a_run(self):
        await self.runner.start_run("- goto: https://studio.test/login")
        self.assertEqual((await self.finish())[0]["status"], "success")
        self.assertIn("https://studio.test/check", self.visits)
        await self.page.set_content("<title>Just a moment...</title><p>Normal page</p>")
        self.assertFalse(await self.runner._challenges.is_challenge(self.page))

    async def test_interactive_challenge_is_confirmed_automatically(self):
        async def serve_widget(route: Route):
            await route.fulfill(
                content_type="text/html",
                body="""
                    <label>
                      <input type="checkbox" id="cb"
                        onclick="parent.postMessage('verified', '*')">
                      Verify you are human
                    </label>
                """,
            )

        await self.page.context.route("https://challenges.cloudflare.com/**", serve_widget)
        self.runner.verification_grace_seconds = 8
        await self.runner.start_run("- goto: https://studio.test/interactive\n- wait: 0.1")
        steps = await self.finish()
        self.assertEqual([step["status"] for step in steps], ["success", "success"])
        self.assertIn("Target", steps[0]["result"])
        self.assertEqual(steps[0]["url_after"], "https://studio.test/target")
        self.assertFalse(self.runner.get_snapshot()["verification_required"])
        self.assertTrue(any("已点击 Cloudflare 验证确认框" in log["message"] for log in self.runner.state["logs"]))

    async def test_closed_shadow_challenge_is_clicked_automatically(self):
        async def serve_closed_widget(route: Route):
            await route.fulfill(
                content_type="text/html",
                body="""
                    <style>body { margin: 0; }</style>
                    <div id="host"></div>
                    <script>
                      const root = document.getElementById('host').attachShadow({ mode: 'closed' });
                      root.innerHTML = `
                        <label style="display: inline-flex; gap: 8px; padding: 20px">
                          <input type="checkbox" aria-label="Verify you are human">
                          <span style="display: block; width: 24px; height: 24px; border: 2px solid #333"></span>
                          <span>Verify you are human</span>
                        </label>
                      `;
                      root.querySelector('input').addEventListener('click', () => {
                        parent.postMessage('verified', '*');
                      });
                    </script>
                """,
            )

        await self.page.context.route("https://challenges.cloudflare.com/**/closed", serve_closed_widget)
        self.runner.verification_grace_seconds = 8
        await self.runner.start_run("- goto: https://studio.test/interactive-closed\n- wait: 0.1")
        steps = await self.finish()
        self.assertEqual([step["status"] for step in steps], ["success", "success"])
        self.assertIn("Target", steps[0]["result"])
        self.assertEqual(steps[0]["url_after"], "https://studio.test/interactive-closed")

    async def test_verifying_challenge_is_not_clicked_again(self):
        async def serve_verifying_widget(route: Route):
            await route.fulfill(
                content_type="text/html",
                body="""
                    <style>body { margin: 0; }</style>
                    <div id="host"></div>
                    <script>
                      const root = document.getElementById('host').attachShadow({ mode: 'closed' });
                      root.innerHTML = `
                        <label style="display: inline-flex; gap: 8px; padding: 20px">
                          <input type="checkbox" aria-label="Verify you are human">
                          <span style="display: block; width: 24px; height: 24px; border: 2px solid #333"></span>
                          <span class="label-text">Verify you are human</span>
                        </label>
                      `;
                      root.querySelector('input').addEventListener('click', (event) => {
                        event.preventDefault();
                        root.querySelector('.label-text').textContent = 'Verifying...';
                        parent.postMessage('clicked', '*');
                      });
                    </script>
                """,
            )

        await self.page.context.route("https://challenges.cloudflare.com/**/verifying", serve_verifying_widget)
        detector = ChallengeDetector()
        detector.AUTO_CLICK_COOLDOWN = 0
        detector.FRAME_SCAN_INTERVAL = 0
        await self.page.goto("https://studio.test/verifying", wait_until="domcontentloaded")
        async with asyncio.timeout(5):
            while not await detector.try_interactive(self.page):
                await asyncio.sleep(0.05)
            while await self.page.evaluate("window.verificationClicks") < 1:
                await asyncio.sleep(0.05)

        self.assertFalse(await detector.try_interactive(self.page))
        await asyncio.sleep(0.2)
        self.assertEqual(await self.page.evaluate("window.verificationClicks"), 1)
        self.assertEqual(detector._click_counts.get(self.page), 1)

    async def simulate_stalled_challenge(self):
        release = asyncio.Event()

        async def stalled_script(route):
            await release.wait()
            await route.fulfill(content_type="text/javascript", body="")

        await self.page.route("https://studio.test/slow.js", stalled_script)
        await self.page.route(
            "https://studio.test/slow",
            lambda route: route.fulfill(
                status=403,
                headers={"cf-mitigated": "challenge"},
                content_type="text/html",
                body='<script src="/slow.js"></script>',
            ),
        )
        return release

    async def test_challenge_header_is_seen_before_a_stalled_script_finishes(self):
        release = await self.simulate_stalled_challenge()
        try:
            await self.runner.start_run("- goto: https://studio.test/slow")
            await asyncio.wait_for(wait_for_status(self.runner, "waiting_human"), 3)
            with self.assertRaisesRegex(RuntimeError, "尚未完成"):
                await self.runner.resume()
            await self.runner.stop()
            self.assertEqual((await self.finish())[0]["status"], "stopped")
        finally:
            release.set()
            await self.page.wait_for_load_state("domcontentloaded", timeout=3000)

    async def test_agent_navigation_handles_stalled_verification_before_load(self):
        release = await self.simulate_stalled_challenge()
        model = self.fake_model(
            model_response([{"go_to_url": {"url": "https://studio.test/slow"}}]),
            model_response([{"done": {"text": "Ready", "success": True}}]),
        )
        try:
            await self.runner.start_run("- prompt: Test\n  max_steps: 3")
            await wait_for_status(self.runner, "waiting_human")
            self.assertEqual(model.i, 1)
            self.assertEqual(self.runner.state["steps"][0]["thoughts"][0]["substep"], 1)
        finally:
            release.set()
            await self.page.wait_for_load_state("domcontentloaded", timeout=3000)
        await self.page.goto("https://studio.test/target")
        await self.runner.resume()
        steps = await self.finish()
        self.assertEqual(steps[0]["result"], "Ready")
        self.assertEqual(steps[0]["actions_count"], 2)

    async def test_automatic_redirect_needs_no_handoff(self):
        async def load_script(route):
            await asyncio.sleep(0.65)
            await route.fulfill(content_type="text/javascript", body="")

        await self.page.route("https://studio.test/init.js", load_script)
        await self.page.route(
            "https://studio.test/target",
            lambda route: route.fulfill(
                content_type="text/html",
                body='<script src="/init.js"></script><title>Target</title>',
            ),
        )
        self.runner.verification_grace_seconds = 3
        await self.runner.start_run("- goto: https://studio.test/check")
        async with asyncio.timeout(5):
            while not any("Cloudflare" in entry["message"] for entry in self.runner.state["logs"]):
                await asyncio.sleep(0.05)
        await self.page.goto("https://studio.test/target", wait_until="commit")
        steps = await self.finish()
        self.assertIn("Target", steps[0]["result"])
        self.assertFalse(any(log["level"] == "warn" for log in self.runner.state["logs"]))

    async def test_unsuccessful_agent_result_does_not_advance_workflow(self):
        self.fake_model(model_response([{"done": {"text": "Login failed", "success": False}}]))
        await self.runner.start_run("- prompt: Test\n  max_steps: 3\n- goto: https://studio.test/after")
        steps = await self.finish()
        self.assertEqual(steps[0]["status"], "failed")
        self.assertIn("Login failed", steps[0]["error"])
        self.assertNotIn("https://studio.test/after", self.visits)

    async def test_agent_drops_remaining_actions_after_verification(self):
        navigation = model_response(
            [
                {"go_to_url": {"url": "https://studio.test/check"}},
                {"go_to_url": {"url": "https://studio.test/stale"}},
            ]
        )
        done = model_response([{"done": {"text": "Verified", "success": True}}])
        model = self.fake_model(navigation, done)
        await self.runner.start_run("- prompt: Test\n  max_steps: 3")
        await wait_for_status(self.runner, "waiting_human")
        self.assertEqual(model.i, 1)
        await self.page.goto("https://studio.test/target")
        await self.runner.resume()
        steps = await self.finish()
        self.assertEqual(steps[0]["result"], "Verified", self.runner.state["logs"])
        self.assertNotIn("https://studio.test/stale", self.visits)
        self.assertIs(await self.ctx.get_current_page(), self.page)

    async def test_open_challenge_stops_before_constructing_agent(self):
        await self.runner.navigate_browser("https://studio.test/check")
        agent = self.enterContext(patch("app.runner.Agent"))
        self.enterContext(patch("app.runner.build_llm", return_value=(object(), False)))
        await self.runner.start_run("- Inspect the current page")
        await wait_for_status(self.runner, "waiting_human")
        await self.runner.stop()
        self.assertEqual((await self.finish())[0]["status"], "stopped")
        agent.assert_not_called()

    async def test_jev_opens_explicit_url_from_blank_before_checking_the_page(self):
        self.assertEqual(self.page.url, "about:blank")
        self.enterContext(patch("app.runner.load_config", return_value={"engine": "jev", "jev_api_key": "test"}))
        goal = "打开 https://studio.test/target?lang=zh#intro 并确认页面正常加载"
        target_id = await self.runner._page_target_id(self.page)
        pages_seen = []

        def run_jev(_cfg, current_target_id, _goal, _inputs, _max_actions):
            pages_seen.append((current_target_id, tuple(self.visits)))
            return {"status": "done", "page": {"text": "Ready"}}

        jev = self.enterContext(patch.object(self.runner, "_jev_run_task", side_effect=run_jev))
        await self.runner.start_run(f"- {goal}\n- 检查当前页面是否包含帮助链接 https://studio.test/help")
        steps = await self.finish()

        self.assertEqual([s["status"] for s in steps], ["success", "success"])
        self.assertEqual([s["actions_count"] for s in steps], [1, 0])
        self.assertEqual(steps[0]["result"], "Ready")
        self.assertEqual(steps[0]["url_after"], "https://studio.test/target?lang=zh#intro")
        self.assertEqual(pages_seen, [(target_id, ("https://studio.test/target?lang=zh",))] * 2)
        self.assertEqual(jev.call_args_list[0].args[2], goal)

    async def test_jev_opening_prompt_waits_for_human_verification_before_handoff(self):
        self.enterContext(patch("app.runner.load_config", return_value={"engine": "jev", "jev_api_key": "test"}))
        jev = self.enterContext(patch.object(self.runner, "_jev_run_task", return_value={"status": "done"}))
        await self.runner.start_run("- Visit https://studio.test/check and inspect the page")
        await wait_for_status(self.runner, "waiting_human")
        jev.assert_not_called()
        await self.page.goto("https://studio.test/target")
        await self.runner.resume()

        self.assertEqual((await self.finish())[0]["status"], "success")
        jev.assert_called_once()

    async def test_restart_persists_cookies_and_explicit_reset_clears_them(self):
        await self.page.context.add_cookies(
            [{"name": "example", "value": "test", "url": "https://studio.test"}]
        )
        await self.runner.restart_browser()
        self.assertTrue(self.page.is_closed())
        page = await (await self.runner.ensure_browser()).get_current_page()
        self.assertEqual([c["name"] for c in await page.context.cookies()], ["example"])
        await self.runner.restart_browser(clear_session=True)
        page = await (await self.runner.ensure_browser()).get_current_page()
        self.assertEqual(await page.context.cookies(), [])
