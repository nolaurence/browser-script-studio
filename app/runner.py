import asyncio
import json
import os
import re
import time
import traceback
import uuid
from typing import Any, Dict, List, Optional, Set
from urllib.parse import urlsplit

from browser_use import ActionResult, Agent, Browser, BrowserConfig, Controller
from browser_use.browser.context import BrowserContext, BrowserContextConfig
from browser_use.controller.views import GoToUrlAction
from fastapi import WebSocket
from langchain_core.messages import HumanMessage, SystemMessage
from playwright.async_api import Error as PlaywrightError
from playwright.async_api import Page, TimeoutError as PlaywrightTimeoutError

from .llm_factory import DEFAULT_ENDPOINTS, DEFAULT_MODELS, build_llm
from .storage import DATA_DIR, load_config, save_run_record
from .verification import ChallengeDetector
from .yaml_parser import ParsedScript, ParsedStep, parse_yaml_script


CHROME_CDP_PORT = int(os.getenv("CHROME_CDP_PORT", "9222"))
_JEV_OPEN_URL = re.compile(
    r"^\s*(?:打开|访问|前往|跳转到|(?:open|visit|go\s+to|navigate\s+to)\s+)\s*"
    r"""[<`"'“‘]?(https?://[^\s<>`"'“”‘’，。；！？、\x00-\x1f\x7f]+)""",
    re.IGNORECASE,
)


def _jev_start_url(prompt: str) -> Optional[str]:
    """Bootstrap only explicit, unambiguous navigation; a URL mention isn't a command."""
    match = _JEV_OPEN_URL.match(prompt)
    if not match or re.search(r"https?://", prompt[match.end():], re.IGNORECASE):
        return None
    url = match.group(1)
    if "\\" in url:
        return None
    try:
        address = urlsplit(url)
        if address.hostname and address.username is None:
            return url
    except ValueError:
        pass
    return None


def _llm_response_text(response: Any) -> str:
    content = getattr(response, "content", response)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: List[str] = []
        for block in content:
            if isinstance(block, str):
                parts.append(block)
            elif isinstance(block, dict):
                value = block.get("text", block.get("content"))
                if isinstance(value, str):
                    parts.append(value)
        return "\n".join(parts)
    return str(content or "")


class ScriptRunner:
    # Give automatic checks a moment to redirect before asking for human input.
    verification_grace_seconds = 10.0
    verification_click_grace_seconds = 12.0

    def __init__(self) -> None:
        self._clients: Set[WebSocket] = set()
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._browser_lock = asyncio.Lock()
        self._cookies_file = DATA_DIR / "browser" / "cookies.json"
        self._challenges = ChallengeDetector()
        self._verification_page: Optional[Page] = None

        self._run_task: Optional[asyncio.Task] = None
        self._active_agent: Optional[Agent] = None
        self._stop_requested = False
        self._paused = False
        self._resume_event = asyncio.Event()
        self._resume_event.set()

        self.state: Dict[str, Any] = {
            "status": "idle",  # idle | running | paused | waiting_human | stopping
            "run_id": None,
            "script_name": "",
            "current_step": None,
            "browser_ready": False,
            "current_url": "",
            "waiting_message": "",
            "steps": [],
            "logs": [],
        }

    def add_client(self, ws: WebSocket) -> None:
        self._clients.add(ws)

    def remove_client(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def broadcast(self, event_type: str, payload: Dict[str, Any]) -> None:
        msg = json.dumps({"type": event_type, "data": payload, "ts": time.time()}, ensure_ascii=False)
        dead: List[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_text(msg)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    async def emit_log(self, level: str, message: str, step_index: Optional[int] = None) -> None:
        entry = {
            "ts": time.time(),
            "level": level,
            "message": message,
            "step_index": step_index,
        }
        self.state["logs"].append(entry)
        if len(self.state["logs"]) > 500:
            self.state["logs"] = self.state["logs"][-500:]
        await self.broadcast("log", entry)

    async def broadcast_state(self) -> None:
        await self.broadcast("state", self.get_snapshot())

    def get_snapshot(self) -> Dict[str, Any]:
        return {
            "status": self.state["status"],
            "run_id": self.state["run_id"],
            "script_name": self.state["script_name"],
            "current_step": self.state["current_step"],
            "browser_ready": self.state["browser_ready"],
            "current_url": self.state["current_url"],
            "waiting_message": self.state["waiting_message"],
            "verification_required": self._verification_page is not None,
            "steps": self.state["steps"],
            "logs": self.state["logs"][-120:],
        }

    async def ensure_browser(self) -> BrowserContext:
        async with self._browser_lock:
            if self._browser is not None and self._context is not None:
                try:
                    page = await self._context.get_current_page()
                    if page and not page.is_closed():
                        self.state["browser_ready"] = True
                        self.state["current_url"] = page.url or ""
                        return self._context
                except Exception:
                    pass
                await self._close_browser_unlocked()

            await self.emit_log("info", "正在启动 Chromium 浏览器会话...")
            self._cookies_file.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            # Injected contexts survive Agent.run(). Leave keep_alive off so that
            # an explicit restart/shutdown actually closes Chromium and its driver.
            ctx_cfg = BrowserContextConfig(
                window_width=1440,
                window_height=900,
                no_viewport=True,
                disable_security=False,
                highlight_elements=True,
                cookies_file=str(self._cookies_file),
            )
            browser_cfg = BrowserConfig(
                headless=False,
                disable_security=False,
                chrome_remote_debugging_port=CHROME_CDP_PORT,
                extra_browser_args=[
                    "--no-sandbox",
                    "--disable-dev-shm-usage",
                    "--window-position=0,0",
                    "--window-size=1440,900",
                    "--start-maximized",
                ],
                new_context_config=ctx_cfg,
            )
            self._browser = Browser(config=browser_cfg)
            try:
                self._context = await self._browser.new_context(config=ctx_cfg)
                page = await self._context.get_current_page()
                page.context.on("response", self._challenges.observe_response)
            except Exception:
                await self._close_browser_unlocked()
                await self.broadcast_state()
                raise
            self.state["browser_ready"] = True
            self.state["current_url"] = page.url if page else "about:blank"
            await self.emit_log("success", "Chromium 浏览器已就绪，可在右侧实时画面查看与操作")
            await self.broadcast_state()
            return self._context

    async def _close_browser_unlocked(self) -> None:
        if self._context is not None:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None
        if self._browser is not None:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None
        self.state["browser_ready"] = False
        self.state["current_url"] = ""

    async def shutdown(self) -> None:
        if self._run_task and not self._run_task.done():
            await self.stop()
            try:
                await asyncio.wait_for(self._run_task, timeout=10)
            except asyncio.TimeoutError:
                pass
        async with self._browser_lock:
            await self._close_browser_unlocked()

    async def _reset_browser(self, clear_session: bool) -> None:
        async with self._browser_lock:
            await self._close_browser_unlocked()
            if clear_session:
                self._cookies_file.unlink(missing_ok=True)
            await self.emit_log("info", "已清空浏览器会话" if clear_session else "正在重启浏览器，保留已保存的 Cookie")
            await self.broadcast_state()

    async def restart_browser(self, clear_session: bool = False) -> None:
        if self.state["status"] != "idle" or (self._run_task and not self._run_task.done()):
            raise RuntimeError("任务执行期间无法重启浏览器，请先停止任务")
        await self._reset_browser(clear_session)
        await self.ensure_browser()

    async def _navigate(self, page: Page, url: str, timeout: int) -> None:
        # A stalled verification script can prevent DOMContentLoaded indefinitely.
        # Inspect the main document as soon as its response is committed.
        await page.goto(url, wait_until="commit", timeout=timeout)
        if not await self._is_challenged(page):
            await page.wait_for_load_state("domcontentloaded", timeout=timeout)

    async def _is_challenged(self, page: Page) -> bool:
        try:
            return await self._challenges.is_challenge(page)
        except PlaywrightError:
            if page.is_closed():
                raise RuntimeError("浏览器标签页已关闭，请重新打开目标页面")
            return False

    def _agent_controller(self) -> Controller:
        controller = Controller()

        # Reuse the built-in action's name and schema. Browser Use 0.1.48
        # inspects the concrete parameter types at runtime when dispatching it.
        @controller.action("Navigate to URL in the current tab", param_model=GoToUrlAction)
        async def go_to_url(params: GoToUrlAction, browser: BrowserContext) -> ActionResult:
            page = await browser.get_current_page()
            await self._navigate(page, params.url, timeout=30000)
            return ActionResult(extracted_content=f"Navigated to {page.url}", include_in_memory=True)

        return controller

    async def navigate_browser(self, url: str) -> str:
        if self.state["status"] in ("running", "stopping"):
            raise RuntimeError("请先暂停当前任务，再手动跳转")
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        ctx = await self.ensure_browser()
        page = await ctx.get_current_page()
        await self._navigate(page, url, timeout=30000)
        self.state["current_url"] = page.url or url
        await self.emit_log("info", f"浏览器已打开：{self.state['current_url']}")
        if await self._is_challenged(page):
            await self.emit_log("warn", "检测到 Cloudflare 验证，请直接在实时浏览器中完成验证，无需刷新页面。")
        await self.broadcast_state()
        return self.state["current_url"]

    async def start_run(
        self,
        yaml_text: str,
        variables: Optional[Dict[str, Any]] = None,
        start_step: int = 0,
        end_step: Optional[int] = None,
        script_name: str = "",
        reset_browser: bool = False,
    ) -> Dict[str, Any]:
        if self.state["status"] != "idle" or (self._run_task and not self._run_task.done()):
            raise RuntimeError("当前已有任务正在执行，请先停止或等待完成")

        parsed = parse_yaml_script(yaml_text, override_variables=variables, fallback_name=script_name or "未命名脚本")
        total = len(parsed.steps)
        if start_step < 0 or start_step >= total:
            raise ValueError(f"起始步骤超出范围（共 {total} 步）")
        if end_step is None or end_step >= total:
            end_step = total - 1
        if end_step < start_step:
            raise ValueError("结束步骤不能小于起始步骤")

        # Validate LLM upfront if any selected step needs LLM
        selected = parsed.steps[start_step : end_step + 1]
        needs_llm = any(s.kind == "prompt" and not s.disabled for s in selected)
        cfg = load_config()
        engine = (cfg.get("engine") or "browser_use").strip()
        if engine not in {"browser_use", "jev"}:
            engine = "browser_use"
        cfg["engine"] = engine
        llm = None
        effective_use_vision = bool(cfg.get("use_vision", True))
        if needs_llm and engine == "browser_use":
            llm, effective_use_vision = build_llm(cfg)
        elif needs_llm and engine == "jev" and not (cfg.get("jev_api_key") or "").strip():
            raise ValueError("Jev Ultrafast 需要先在模型配置中填写 TypeSafe API Key")

        run_id = uuid.uuid4().hex[:12]
        self._stop_requested = False
        self._paused = False
        self._verification_page = None
        self._resume_event.set()

        step_states: List[Dict[str, Any]] = []
        for s in parsed.steps:
            in_range = start_step <= s.index <= end_step
            status = "skipped" if (s.disabled or not in_range) else "pending"
            step_states.append(
                {
                    **s.to_dict(),
                    "status": status,  # pending | running | waiting_human | success | failed | skipped | stopped
                    "started_at": None,
                    "finished_at": None,
                    "duration": None,
                    "result": "",
                    "error": "",
                    "actions_count": 0,
                    "thoughts": [],
                    "url_after": "",
                }
            )

        self.state["status"] = "running"
        self.state["run_id"] = run_id
        self.state["script_name"] = parsed.name
        self.state["current_step"] = start_step
        self.state["waiting_message"] = ""
        self.state["steps"] = step_states
        self.state["logs"] = []
        await self.broadcast_state()

        self._run_task = asyncio.create_task(
            self._execute_workflow(
                run_id=run_id,
                parsed=parsed,
                start_step=start_step,
                end_step=end_step,
                llm=llm,
                effective_use_vision=effective_use_vision,
                cfg=cfg,
                reset_browser=reset_browser,
            )
        )
        return {"run_id": run_id, "steps_count": total, "start_step": start_step, "end_step": end_step}

    async def pause(self, message: str = "已暂停，可在右侧实时浏览器中手动操作，完成后点击「继续」") -> None:
        if self.state["status"] not in ("running",):
            return
        self._paused = True
        self._resume_event.clear()
        self.state["status"] = "paused"
        self.state["waiting_message"] = message
        await self.emit_log("warn", message, self.state.get("current_step"))
        await self.broadcast_state()

    async def resume(self) -> None:
        if self.state["status"] not in ("paused", "waiting_human"):
            return
        page = self._verification_page
        if page is not None:
            try:
                ready = await self._challenges.has_cleared(page, timeout=3000)
            except Exception as exc:
                raise RuntimeError("无法确认验证结果，请检查原标签页，或停止后重试") from exc
            if not ready:
                raise RuntimeError("Cloudflare 验证尚未完成或页面仍在加载，请等原标签页打开目标网页后再继续")
            if page is not self._verification_page or self._stop_requested:
                return
            self.state["current_url"] = page.url
            self._verification_page = None
        if self.state["status"] == "waiting_human":
            self.state["steps"][self.state["current_step"]]["status"] = "running"
        self._paused = False
        self.state["status"] = "running"
        self.state["waiting_message"] = ""
        self._resume_event.set()
        await self.emit_log("info", "已恢复执行", self.state.get("current_step"))
        await self.broadcast_state()

    async def stop(self) -> None:
        if self.state["status"] == "idle":
            return
        self._stop_requested = True
        self._paused = False
        self._verification_page = None
        self.state["status"] = "stopping"
        self.state["waiting_message"] = ""
        self._resume_event.set()
        if self._active_agent is not None:
            try:
                self._active_agent.stop()
            except Exception:
                pass
        await self.emit_log("warn", "收到停止指令，正在中止当前任务...", self.state.get("current_step"))
        await self.broadcast_state()

    async def _wait_if_paused(self) -> None:
        while self._paused and not self._stop_requested:
            await self._resume_event.wait()

    async def _wait_for_human(self, message: str, page: Optional[Page] = None) -> None:
        if self._stop_requested:
            return
        index = self.state["current_step"]
        self._verification_page = page
        self._paused = True
        self._resume_event.clear()
        self.state["steps"][index]["status"] = "waiting_human"
        self.state["status"] = "waiting_human"
        self.state["waiting_message"] = message
        await self.emit_log("warn", message, index)
        await self.broadcast_state()
        await self._wait_if_paused()

    async def _check_verification(self, page: Page) -> bool:
        """Try the visible confirmation control, then fall back to human handoff."""
        if self._stop_requested or not await self._is_challenged(page):
            return False
        self.state["current_url"] = page.url
        await self.emit_log("info", "检测到 Cloudflare 安全验证，正在尝试自动处理…", self.state["current_step"])
        await self.broadcast_state()
        deadline = time.monotonic() + self.verification_grace_seconds
        final_deadline = deadline + (
            self.verification_click_grace_seconds * ChallengeDetector.MAX_AUTO_CLICKS
        )
        announced_click = False
        while not self._stop_requested and time.monotonic() < deadline:
            if await self._challenges.has_cleared(page, timeout=250):
                self.state["current_url"] = page.url
                if self._context is not None:
                    await self._context.save_cookies()
                await self.emit_log(
                    "success", "Cloudflare 验证已通过，继续执行。", self.state["current_step"]
                )
                return True
            if await self._challenges.try_interactive(page):
                deadline = min(
                    final_deadline,
                    max(deadline, time.monotonic() + self.verification_click_grace_seconds),
                )
                if not announced_click:
                    announced_click = True
                    await self.emit_log(
                        "info",
                        "已点击 Cloudflare 验证确认框，等待页面放行…",
                        self.state["current_step"],
                    )
                else:
                    await self.emit_log(
                        "info",
                        "Cloudflare 验证页面已刷新，正在重试确认…",
                        self.state["current_step"],
                    )
            remaining = deadline - time.monotonic()
            if remaining > 0:
                await asyncio.sleep(min(0.25, remaining))
        await self._wait_for_human("请在下方浏览器中完成 Cloudflare 验证，等目标网页打开后再继续。", page)
        if not self._stop_requested and self._context:
            await self._context.save_cookies()
        return True

    async def _execute_workflow(
        self,
        run_id: str,
        parsed: ParsedScript,
        start_step: int,
        end_step: int,
        llm: Any,
        effective_use_vision: bool,
        cfg: Dict[str, Any],
        reset_browser: bool,
    ) -> None:
        started_at = time.time()
        overall_status = "success"
        completed_summaries: List[str] = []

        try:
            if reset_browser:
                await self._reset_browser(clear_session=True)

            ctx = await self.ensure_browser()
            mode_desc = (
                f"单步执行（第 {start_step + 1} 步）"
                if start_step == end_step
                else f"连续执行（第 {start_step + 1} ~ {end_step + 1} 步，共 {end_step - start_step + 1} 步）"
            )
            await self.emit_log("info", f"开始执行脚本「{parsed.name}」— {mode_desc}")

            for idx in range(start_step, end_step + 1):
                await self._wait_if_paused()
                if self._stop_requested:
                    overall_status = "stopped"
                    break

                step = parsed.steps[idx]
                st = self.state["steps"][idx]
                if step.disabled:
                    st["status"] = "skipped"
                    await self.emit_log("info", f"跳过已禁用步骤 {idx + 1}：{step.title}", idx)
                    await self.broadcast_state()
                    continue

                self.state["current_step"] = idx
                st["status"] = "running"
                st["started_at"] = time.time()
                await self.emit_log("info", f"▶ 开始第 {idx + 1} 步 [{step.kind}]：{step.title}", idx)
                await self.broadcast_state()

                try:
                    result_text = await self._run_single_step(
                        step=step,
                        total_steps=len(parsed.steps),
                        ctx=ctx,
                        llm=llm,
                        effective_use_vision=effective_use_vision,
                        cfg=cfg,
                        completed_summaries=completed_summaries,
                        step_state=st,
                        variables=parsed.variables,
                    )
                    await self._wait_if_paused()

                    if self._stop_requested:
                        st["status"] = "stopped"
                        st["finished_at"] = time.time()
                        st["duration"] = round(st["finished_at"] - st["started_at"], 2)
                        overall_status = "stopped"
                        await self.emit_log("warn", f"⏹ 第 {idx + 1} 步已中止", idx)
                        await self.broadcast_state()
                        break

                    st["status"] = "success"
                    st["result"] = result_text or "已完成"
                    st["finished_at"] = time.time()
                    st["duration"] = round(st["finished_at"] - st["started_at"], 2)
                    try:
                        page = await ctx.get_current_page()
                        if page and not page.is_closed():
                            st["url_after"] = page.url or ""
                            self.state["current_url"] = st["url_after"]
                    except Exception:
                        pass

                    summary_line = f"第 {idx + 1} 步（{step.title}）结果：{st['result'][:300]}"
                    completed_summaries.append(summary_line)
                    await self.emit_log(
                        "success",
                        f"✓ 第 {idx + 1} 步完成（{st['duration']}s）：{st['result'][:220]}",
                        idx,
                    )
                    await self.broadcast_state()

                except Exception as exc:
                    st["status"] = "failed"
                    st["error"] = str(exc)
                    st["finished_at"] = time.time()
                    st["duration"] = round(st["finished_at"] - st["started_at"], 2)
                    overall_status = "failed"
                    await self.emit_log("error", f"✗ 第 {idx + 1} 步失败：{exc}", idx)
                    await self.broadcast_state()
                    break

        except Exception as exc:
            overall_status = "failed"
            await self.emit_log("error", f"执行异常：{exc}\n{traceback.format_exc(limit=3)}")
        finally:
            self._active_agent = None
            self._verification_page = None
            self._paused = False
            self._resume_event.set()
            if self._context is not None:
                await self._context.save_cookies()
            if overall_status == "stopped":
                for step in self.state["steps"]:
                    if step["status"] == "pending":
                        step["status"] = "stopped"
            finished_at = time.time()
            self.state["status"] = "idle"
            self.state["current_step"] = None
            self.state["waiting_message"] = ""
            await self.emit_log(
                "info",
                f"任务结束（状态：{overall_status}，总耗时 {round(finished_at - started_at, 2)}s）",
            )
            await self.broadcast_state()

            save_run_record(
                {
                    "run_id": run_id,
                    "script_name": parsed.name,
                    "status": overall_status,
                    "started_at": started_at,
                    "finished_at": finished_at,
                    "duration": round(finished_at - started_at, 2),
                    "variables": parsed.variables,
                    "steps": self.state["steps"],
                }
            )

    async def _run_jev_step(
        self,
        step: ParsedStep,
        ctx: BrowserContext,
        cfg: Dict[str, Any],
        variables: Dict[str, Any],
        step_state: Dict[str, Any],
    ) -> str:
        """Run one prompt step through Jev Ultrafast on the current tab."""
        page = await ctx.get_current_page()
        start_url = _jev_start_url(step.prompt) if page.url == "about:blank" else None
        if start_url:
            # Jev only chooses among observed page actions. A blank tab has no
            # action for opening an address, so Studio must open the entry page.
            await self.emit_log("info", "当前标签页为空白页，先打开指令中指定的网址", step.index)
            await self._navigate(page, start_url, timeout=45000)
            self.state["current_url"] = page.url
            step_state["actions_count"] = 1
            step_state["thoughts"].append(
                {"substep": 1, "url": page.url, "goal": "", "eval": "", "actions": ["打开起始网址"]}
            )
            await self.broadcast_state()
        await self._check_verification(page)
        await self._wait_if_paused()
        if self._stop_requested:
            return "已手动停止"
        target_id = await self._page_target_id(page)
        inputs = [
            {"value": str(value), "purpose": f"变量 {name}"}
            for name, value in variables.items()
            if str(value).strip()
        ]
        try:
            max_actions = int(cfg.get("jev_max_actions") or 20)
        except (TypeError, ValueError):
            max_actions = 20
        max_actions = max(1, min(200, max_actions))
        await self.emit_log(
            "info",
            f"使用 Jev Ultrafast 执行本步（最多 {max_actions} 个动作）",
            step.index,
        )

        result = await asyncio.to_thread(
            self._jev_run_task, cfg, target_id, step.prompt, inputs, max_actions
        )
        if result.get("status") != "done":
            reason = result.get("reason") or "Jev 未完成此步骤"
            raise RuntimeError(reason)

        actions = result.get("actions") or []
        step_state["actions_count"] += int(result.get("action_count") or len(actions))
        for index, action in enumerate(actions, len(step_state["thoughts"]) + 1):
            description = action.get("action") or action.get("kind") or ""
            step_state["thoughts"].append(
                {
                    "substep": index,
                    "url": action.get("url", ""),
                    "goal": "",
                    "eval": "",
                    "actions": [description] if description else [],
                }
            )
        page_info = result.get("page") or {}
        url_after = page_info.get("url") or ""
        if url_after:
            self.state["current_url"] = url_after
        text = (page_info.get("text") or "").strip()
        return text[:1000] if text else f"本步已完成 {step_state['actions_count']} 个动作"

    def _jev_run_task(
        self,
        cfg: Dict[str, Any],
        target_id: str,
        goal: str,
        inputs: List[Dict[str, str]],
        max_actions: int,
    ) -> Dict[str, Any]:
        self._configure_jev_env(cfg)
        # Import lazily: browser-harness reads BU_NAME at import time.
        from .jev_ultrafast.runner import run_task

        text_llm: Any = None

        def generate_text(system_prompt: str, user_prompt: str) -> str:
            nonlocal text_llm
            if text_llm is None:
                try:
                    text_llm, _ = build_llm(cfg)
                except ValueError as exc:
                    raise ValueError(f"Jev Ultrafast 需要配置文本模型：{exc}") from exc
            response = text_llm.invoke(
                [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]
            )
            return _llm_response_text(response)

        return run_task(
            None,
            goal,
            target_id=target_id,
            inputs=inputs,
            max_actions=max_actions,
            text_model=generate_text,
        )

    def _configure_jev_env(self, cfg: Dict[str, Any]) -> None:
        # browser-harness resolves the DevTools WebSocket from this HTTP endpoint
        # when its daemon starts, so it survives Chromium restarts.
        os.environ["BU_NAME"] = "studio"
        os.environ["BU_CDP_URL"] = f"http://127.0.0.1:{CHROME_CDP_PORT}"
        os.environ["BH_RECORD"] = "0"
        os.environ["BH_TAB_MARKER"] = "0"
        os.environ["TYPESAFE_API_KEY"] = (cfg.get("jev_api_key") or "").strip()
        os.environ["TYPESAFE_MODEL"] = (cfg.get("jev_model") or "jev-latest").strip()
        provider = (cfg.get("provider") or "openai").strip().lower()
        os.environ["TEXT_MODEL_API_KEY"] = (cfg.get("api_key") or "").strip()
        os.environ["TEXT_MODEL_BASE_URL"] = (
            cfg.get("base_url") or DEFAULT_ENDPOINTS.get(provider, "")
        ).strip()
        os.environ["TEXT_MODEL"] = (
            cfg.get("model_name") or DEFAULT_MODELS.get(provider, "gpt-4o")
        ).strip()

    async def _page_target_id(self, page: Page) -> str:
        session = await page.context.new_cdp_session(page)
        try:
            info = await session.send("Target.getTargetInfo")
            return info["targetInfo"]["targetId"]
        finally:
            await session.detach()

    async def _run_single_step(
        self,
        step: ParsedStep,
        total_steps: int,
        ctx: BrowserContext,
        llm: Any,
        effective_use_vision: bool,
        cfg: Dict[str, Any],
        completed_summaries: List[str],
        step_state: Dict[str, Any],
        variables: Optional[Dict[str, Any]] = None,
    ) -> str:
        if step.kind == "goto":
            page = await ctx.get_current_page()
            await self._navigate(page, step.url, timeout=45000)
            if not await self._is_challenged(page):
                try:
                    await page.wait_for_load_state("networkidle", timeout=2500)
                except PlaywrightTimeoutError:
                    pass
            step_state["actions_count"] = 1
            await self._check_verification(page)
            await self._wait_if_paused()
            if self._stop_requested:
                return "已手动停止"
            title = ""
            try:
                title = await page.title()
            except Exception:
                pass
            return f"已打开 {page.url}" + (f"（{title}）" if title else "")

        if step.kind == "wait":
            remaining = step.wait_seconds
            while remaining > 0 and not self._stop_requested:
                await self._wait_if_paused()
                chunk = min(0.5, remaining)
                await asyncio.sleep(chunk)
                remaining -= chunk
            step_state["actions_count"] = 1
            return f"已等待 {step.wait_seconds:g} 秒"

        if step.kind == "pause":
            await self._wait_for_human(step.prompt)
            return "人工接管已完成，已继续执行"

        if (cfg.get("engine") or "browser_use") == "jev":
            return await self._run_jev_step(
                step=step,
                ctx=ctx,
                cfg=cfg,
                variables=variables or {},
                step_state=step_state,
            )

        # Default: AI prompt step powered by browser-use Agent sharing the persistent browser & context
        # Agent construction itself can invoke the model to verify its API key.
        await self._check_verification(await ctx.get_current_page())
        await self._wait_if_paused()
        if self._stop_requested:
            return "已手动停止"
        step_use_vision = effective_use_vision if step.use_vision is None else step.use_vision
        tool_calling_method = cfg.get("tool_calling_method") or "auto"
        if tool_calling_method == "None":
            tool_calling_method = None

        context_lines = [
            f"你正在执行一个多步浏览器脚本的第 {step.index + 1}/{total_steps} 步。",
            "请直接在当前浏览器标签页中接着完成本步骤的要求；完成后立即调用 done 返回清晰结果，不要关闭浏览器。",
            "如遇人机验证，不要尝试点击、填写或刷新验证控件。人工接管后请重新检查当前页面。",
        ]
        if completed_summaries:
            context_lines.append("前序已完成步骤摘要：\n" + "\n".join(completed_summaries[-6:]))
        message_context = "\n\n".join(context_lines)

        async def _guard_step(_agent: Agent) -> None:
            await self._wait_if_paused()
            if not self._stop_requested:
                await self._check_verification(await ctx.get_current_page())

        async def _interrupt_stale_action() -> bool:
            # browser-use 0.1.48 also checks this between actions in a batch.
            # Discard actions based on a page that changed during intervention.
            was_paused = self._paused
            await self._wait_if_paused()
            if self._stop_requested or was_paused:
                return True
            return await self._check_verification(await ctx.get_current_page())

        async def _on_agent_step(browser_state: Any, agent_output: Any, _next_step: int) -> None:
            # The callback receives the counter after Browser Use increments it.
            step_num = len(step_state["thoughts"]) + 1
            step_state["actions_count"] = step_num
            url = getattr(browser_state, "url", "") or ""
            if url:
                self.state["current_url"] = url
            goal = ""
            eval_text = ""
            actions_desc: List[str] = []
            try:
                cs = getattr(agent_output, "current_state", None)
                if cs is not None:
                    goal = getattr(cs, "next_goal", "") or ""
                    eval_text = getattr(cs, "evaluation_previous_goal", "") or ""
                acts = getattr(agent_output, "action", None) or []
                for a in acts:
                    dumped = a.model_dump(exclude_none=True) if hasattr(a, "model_dump") else {}
                    actions_desc.extend(list(dumped.keys()))
            except Exception:
                pass

            thought_item = {
                "substep": step_num,
                "url": url,
                "goal": goal,
                "eval": eval_text,
                "actions": actions_desc,
            }
            step_state["thoughts"].append(thought_item)
            summary = f"[子步 {step_num}]"
            if goal:
                summary += f" {goal}"
            if actions_desc:
                summary += f" ({', '.join(actions_desc)})"
            await self.emit_log("step", summary, step.index)
            await self.broadcast_state()

        agent = Agent(
            task=step.prompt,
            llm=llm,
            controller=self._agent_controller(),
            browser=self._browser,
            browser_context=ctx,
            use_vision=step_use_vision,
            message_context=message_context,
            register_new_step_callback=_on_agent_step,
            register_external_agent_status_raise_error_callback=_interrupt_stale_action,
            tool_calling_method=tool_calling_method,
            enable_memory=False,
            generate_gif=False,
            max_failures=3,
        )
        self._active_agent = agent
        try:
            history = await agent.run(max_steps=step.max_steps, on_step_start=_guard_step, on_step_end=_guard_step)
        finally:
            self._active_agent = None

        if self._stop_requested:
            return "已手动停止"

        if not history.is_done():
            errors = [error for error in history.errors() if error]
            raise RuntimeError(errors[-1] if errors else "AI 未完成此步骤，请检查页面状态后重试")
        final_res = history.final_result()
        if not final_res:
            final_res = next((text for text in reversed(history.extracted_content()) if text), "")
        if history.is_successful() is False:
            raise RuntimeError(final_res or "AI 报告此步骤未成功完成")

        return final_res or "步骤已执行完毕"
