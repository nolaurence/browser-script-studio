from __future__ import annotations

import asyncio
import json
import time
import traceback
import uuid
from typing import Any, Dict, List, Optional, Set
from fastapi import WebSocket

from browser_use import Agent, Browser, BrowserConfig
from browser_use.browser.context import BrowserContext, BrowserContextConfig

from .llm_factory import build_llm
from .storage import load_config, save_run_record
from .yaml_parser import ParsedScript, ParsedStep, parse_yaml_script


class ScriptRunner:
    def __init__(self) -> None:
        self._clients: Set[WebSocket] = set()
        self._browser: Optional[Browser] = None
        self._context: Optional[BrowserContext] = None
        self._browser_lock = asyncio.Lock()

        self._run_task: Optional[asyncio.Task] = None
        self._active_agent: Optional[Agent] = None
        self._stop_requested = False
        self._paused = False
        self._waiting_human_message: str = ""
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
                    await self._close_browser_unlocked()

            await self.emit_log("info", "正在启动 Chromium 浏览器会话...")
            ctx_cfg = BrowserContextConfig(
                window_width=1440,
                window_height=900,
                no_viewport=False,
                disable_security=True,
                highlight_elements=True,
                _force_keep_context_alive=True,
            )
            browser_cfg = BrowserConfig(
                headless=False,
                disable_security=True,
                _force_keep_browser_alive=True,
                chrome_remote_debugging_port=9222,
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
            self._context = await self._browser.new_context(config=ctx_cfg)
            page = await self._context.get_current_page()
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

    async def restart_browser(self) -> None:
        if self._run_task and not self._run_task.done():
            await self.stop()
            try:
                await asyncio.wait_for(self._run_task, timeout=10)
            except Exception:
                pass
        async with self._browser_lock:
            await self.emit_log("info", "正在重启 Chromium 浏览器（清空会话与 Cookie）...")
            await self._close_browser_unlocked()
        await self.ensure_browser()

    async def navigate_browser(self, url: str) -> str:
        url = url.strip()
        if not url.startswith(("http://", "https://")):
            url = "https://" + url
        ctx = await self.ensure_browser()
        page = await ctx.get_current_page()
        await page.goto(url, wait_until="domcontentloaded", timeout=30000)
        self.state["current_url"] = page.url or url
        await self.emit_log("info", f"浏览器已打开：{self.state['current_url']}")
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
        if self._run_task and not self._run_task.done():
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
        llm = None
        effective_use_vision = bool(cfg.get("use_vision", True))
        if needs_llm:
            llm, effective_use_vision = build_llm(cfg)

        run_id = uuid.uuid4().hex[:12]
        self._stop_requested = False
        self._paused = False
        self._waiting_human_message = ""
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
        if self._active_agent is not None:
            try:
                self._active_agent.pause()
            except Exception:
                pass
        await self.emit_log("warn", message, self.state.get("current_step"))
        await self.broadcast_state()

    async def resume(self) -> None:
        if self.state["status"] not in ("paused", "waiting_human"):
            return
        self._paused = False
        self.state["status"] = "running"
        self.state["waiting_message"] = ""
        if self._active_agent is not None:
            try:
                self._active_agent.resume()
            except Exception:
                pass
        self._resume_event.set()
        await self.emit_log("info", "已恢复执行", self.state.get("current_step"))
        await self.broadcast_state()

    async def stop(self) -> None:
        if self.state["status"] == "idle":
            return
        self._stop_requested = True
        self._paused = False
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
                async with self._browser_lock:
                    await self._close_browser_unlocked()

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
                    for rest in range(idx, end_step + 1):
                        if self.state["steps"][rest]["status"] == "pending":
                            self.state["steps"][rest]["status"] = "stopped"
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
                    )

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
            self._paused = False
            self._resume_event.set()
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
    ) -> str:
        if step.kind == "goto":
            page = await ctx.get_current_page()
            await page.goto(step.url, wait_until="domcontentloaded", timeout=45000)
            try:
                await page.wait_for_load_state("networkidle", timeout=5000)
            except Exception:
                pass
            step_state["actions_count"] = 1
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
            self._paused = True
            self._resume_event.clear()
            step_state["status"] = "waiting_human"
            self.state["status"] = "waiting_human"
            self.state["waiting_message"] = step.prompt
            await self.emit_log("warn", f"⏸ 人工接管点：{step.prompt}", step.index)
            await self.broadcast_state()
            while self._paused and not self._stop_requested:
                await self._resume_event.wait()
            if not self._stop_requested:
                step_state["status"] = "running"
                self.state["status"] = "running"
                self.state["waiting_message"] = ""
                await self.broadcast_state()
            return "人工接管已完成，已继续执行"

        # Default: AI prompt step powered by browser-use Agent sharing the persistent browser & context
        step_use_vision = effective_use_vision if step.use_vision is None else step.use_vision
        tool_calling_method = cfg.get("tool_calling_method") or "auto"
        if tool_calling_method == "None":
            tool_calling_method = None

        context_lines = [
            f"你正在执行一个多步浏览器脚本的第 {step.index + 1}/{total_steps} 步。",
            "请直接在当前浏览器标签页中接着完成本步骤的要求；完成后立即调用 done 返回清晰结果，不要关闭浏览器。",
        ]
        if completed_summaries:
            context_lines.append("前序已完成步骤摘要：\n" + "\n".join(completed_summaries[-6:]))
        message_context = "\n\n".join(context_lines)

        async def _on_agent_step(browser_state: Any, agent_output: Any, step_num: int) -> None:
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
            browser=self._browser,
            browser_context=ctx,
            use_vision=step_use_vision,
            message_context=message_context,
            register_new_step_callback=_on_agent_step,
            tool_calling_method=tool_calling_method,
            enable_memory=False,
            generate_gif=False,
            max_failures=3,
        )
        self._active_agent = agent
        try:
            history = await agent.run(max_steps=step.max_steps)
        finally:
            self._active_agent = None

        if self._stop_requested:
            return "已手动停止"

        final_res = ""
        try:
            final_res = history.final_result() or ""
        except Exception:
            pass
        if not final_res:
            try:
                extracted = [str(x) for x in (history.extracted_content() or []) if x]
                if extracted:
                    final_res = extracted[-1]
            except Exception:
                pass

        errors = []
        try:
            errors = [str(e) for e in (history.errors() or []) if e]
        except Exception:
            pass

        is_done = False
        try:
            is_done = bool(history.is_done())
        except Exception:
            pass

        if not is_done and errors and not final_res:
            raise RuntimeError(errors[-1])

        return final_res or "步骤已执行完毕"
