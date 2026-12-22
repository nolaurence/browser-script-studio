from __future__ import annotations

import asyncio
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
import websockets
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .llm_factory import DEFAULT_ENDPOINTS, DEFAULT_MODELS
from .runner import ScriptRunner
from .storage import (
    delete_script,
    init_storage,
    list_runs,
    list_scripts,
    load_config,
    public_config,
    save_script,
    update_config,
)
from .yaml_parser import parse_yaml_script

NOVNC_HTTP_BASE = os.getenv("NOVNC_HTTP_BASE", "http://127.0.0.1:6080")
NOVNC_WS_URL = os.getenv("NOVNC_WS_URL", "ws://127.0.0.1:6080/websockify")
VNC_PASSWORD = os.getenv("VNC_PASSWORD", "youvncpassword")
STATIC_DIR = Path(__file__).parent / "static"

runner = ScriptRunner()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_storage()
    try:
        yield
    finally:
        await runner.shutdown()


app = FastAPI(title="Browser Script Studio", version="1.0.0", lifespan=lifespan)

if STATIC_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(STATIC_DIR)), name="assets")


class ParseRequest(BaseModel):
    yaml: str
    variables: Optional[Dict[str, Any]] = None
    name: Optional[str] = None


class SaveScriptRequest(BaseModel):
    id: Optional[str] = None
    name: str
    yaml: str


class RunRequest(BaseModel):
    yaml: str
    variables: Optional[Dict[str, Any]] = None
    start_step: int = 0
    end_step: Optional[int] = None
    script_name: str = ""
    reset_browser: bool = False


class NavigateRequest(BaseModel):
    url: str


class RestartRequest(BaseModel):
    clear_session: bool = False


class ConfigRequest(BaseModel):
    engine: str = "browser_use"
    provider: str = "openai"
    model_name: str = "gpt-4o"
    base_url: str = ""
    api_key: str = ""
    clear_api_key: bool = False
    jev_api_key: str = ""
    clear_jev_api_key: bool = False
    jev_model: str = "jev-latest"
    jev_max_actions: int = 20
    temperature: float = 0.0
    use_vision: bool = True
    default_max_steps: int = 15
    tool_calling_method: str = "auto"


@app.get("/", response_class=HTMLResponse)
async def index() -> HTMLResponse:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    return HTMLResponse(content=html)


@app.get("/api/health")
async def health() -> Dict[str, Any]:
    return {
        "ok": True,
        "status": runner.state["status"],
        "browser_ready": runner.state["browser_ready"],
        "vnc_password": VNC_PASSWORD,
    }


@app.get("/api/state")
async def get_state() -> Dict[str, Any]:
    return runner.get_snapshot()


@app.get("/api/config")
async def api_get_config() -> Dict[str, Any]:
    cfg = load_config()
    return {
        "config": public_config(cfg),
        "has_api_key": bool(cfg.get("api_key")) or cfg.get("provider") == "ollama",
        "has_jev_api_key": bool(cfg.get("jev_api_key")),
        "defaults": {
            "endpoints": DEFAULT_ENDPOINTS,
            "models": DEFAULT_MODELS,
        },
        "vnc_password": VNC_PASSWORD,
    }


@app.put("/api/config")
async def api_save_config(req: ConfigRequest) -> Dict[str, Any]:
    saved = update_config(req.model_dump(exclude_unset=True))
    return {
        "config": public_config(saved),
        "has_api_key": bool(saved.get("api_key")) or saved.get("provider") == "ollama",
        "has_jev_api_key": bool(saved.get("jev_api_key")),
    }


@app.get("/api/scripts")
async def api_list_scripts() -> Dict[str, Any]:
    return {"scripts": list_scripts()}


@app.post("/api/scripts")
async def api_save_script(req: SaveScriptRequest) -> Dict[str, Any]:
    saved = save_script(name=req.name, yaml_content=req.yaml, script_id=req.id)
    return {"script": saved}


@app.delete("/api/scripts/{script_id}")
async def api_delete_script(script_id: str) -> Dict[str, Any]:
    ok = delete_script(script_id)
    if not ok:
        raise HTTPException(status_code=404, detail="脚本不存在")
    return {"deleted": True}


@app.post("/api/parse")
async def api_parse(req: ParseRequest) -> Dict[str, Any]:
    try:
        parsed = parse_yaml_script(
            req.yaml,
            override_variables=req.variables,
            fallback_name=req.name or "未命名脚本",
        )
        return {"ok": True, "parsed": parsed.to_dict()}
    except ValueError as e:
        return {"ok": False, "error": str(e)}


@app.post("/api/run")
async def api_run(req: RunRequest) -> Dict[str, Any]:
    try:
        result = await runner.start_run(
            yaml_text=req.yaml,
            variables=req.variables,
            start_step=req.start_step,
            end_step=req.end_step,
            script_name=req.script_name,
            reset_browser=req.reset_browser,
        )
        return {"ok": True, **result}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/api/pause")
async def api_pause() -> Dict[str, Any]:
    await runner.pause()
    return {"ok": True}


@app.post("/api/resume")
async def api_resume() -> Dict[str, Any]:
    try:
        await runner.resume()
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True}


@app.post("/api/stop")
async def api_stop() -> Dict[str, Any]:
    await runner.stop()
    return {"ok": True}


@app.post("/api/browser/start")
async def api_browser_start() -> Dict[str, Any]:
    await runner.ensure_browser()
    return {"ok": True, "current_url": runner.state["current_url"]}


@app.post("/api/browser/restart")
async def api_browser_restart(req: Optional[RestartRequest] = None) -> Dict[str, Any]:
    try:
        await runner.restart_browser(clear_session=req.clear_session if req else False)
    except RuntimeError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"ok": True, "current_url": runner.state["current_url"]}


@app.post("/api/browser/navigate")
async def api_browser_navigate(req: NavigateRequest) -> Dict[str, Any]:
    try:
        url = await runner.navigate_browser(req.url)
        return {"ok": True, "current_url": url}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.get("/api/runs")
async def api_runs() -> Dict[str, Any]:
    return {"runs": list_runs(limit=25)}


@app.websocket("/ws")
async def ws_events(ws: WebSocket) -> None:
    await ws.accept()
    runner.add_client(ws)
    try:
        await ws.send_json({"type": "state", "data": runner.get_snapshot()})
        while True:
            msg = await ws.receive_text()
            if msg == "ping":
                await ws.send_text('{"type":"pong"}')
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        runner.remove_client(ws)


# Same-origin proxy for noVNC HTTP assets and WebSocket so the UI only needs port 7788
@app.websocket("/vnc/websockify")
async def proxy_vnc_ws(client_ws: WebSocket) -> None:
    subprotocols = []
    proto_header = client_ws.headers.get("sec-websocket-protocol", "")
    if proto_header:
        subprotocols = [p.strip() for p in proto_header.split(",") if p.strip()]
    accepted_proto = subprotocols[0] if subprotocols else None
    await client_ws.accept(subprotocol=accepted_proto)

    try:
        async with websockets.connect(
            NOVNC_WS_URL,
            subprotocols=[accepted_proto] if accepted_proto else None,
            max_size=None,
        ) as upstream_ws:
            async def client_to_upstream() -> None:
                while True:
                    msg = await client_ws.receive()
                    if msg["type"] == "websocket.disconnect":
                        break
                    if msg.get("bytes") is not None:
                        await upstream_ws.send(msg["bytes"])
                    elif msg.get("text") is not None:
                        await upstream_ws.send(msg["text"])

            async def upstream_to_client() -> None:
                async for data in upstream_ws:
                    if isinstance(data, bytes):
                        await client_ws.send_bytes(data)
                    else:
                        await client_ws.send_text(data)

            relays = {asyncio.create_task(client_to_upstream()), asyncio.create_task(upstream_to_client())}
            try:
                await asyncio.wait(relays, return_when=asyncio.FIRST_COMPLETED)
            finally:
                for task in relays:
                    task.cancel()
                await asyncio.gather(*relays, return_exceptions=True)
    except Exception:
        pass
    finally:
        try:
            await client_ws.close()
        except Exception:
            pass


@app.get("/vnc/{path:path}")
async def proxy_vnc_http(path: str, request: Request) -> Response:
    target = f"{NOVNC_HTTP_BASE}/{path}"
    if request.url.query:
        target += f"?{request.url.query}"
    async with httpx.AsyncClient(timeout=15.0) as client:
        resp = await client.get(target)
    excluded = {"content-encoding", "transfer-encoding", "connection"}
    headers = {k: v for k, v in resp.headers.items() if k.lower() not in excluded}
    return Response(content=resp.content, status_code=resp.status_code, headers=headers)
