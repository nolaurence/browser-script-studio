from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Dict, List, Optional

DATA_DIR = Path(os.getenv("STUDIO_DATA_DIR", "/app/data"))
SCRIPTS_DIR = DATA_DIR / "scripts"
RUNS_DIR = DATA_DIR / "runs"
CONFIG_FILE = DATA_DIR / "config.json"

DEFAULT_CONFIG: Dict[str, Any] = {
    "engine": "browser_use",
    "provider": "openai",
    "model_name": "gpt-4o",
    "base_url": "https://api.openai.com/v1",
    "api_key": "",
    "jev_api_key": "",
    "jev_model": "jev-latest",
    "jev_max_actions": 20,
    "temperature": 0.0,
    "use_vision": True,
    "default_max_steps": 15,
    "tool_calling_method": "auto",
}

SAMPLE_SCRIPTS: List[Dict[str, str]] = [
    {
        "id": "demo-hn-research",
        "name": "示例：Hacker News 热点调研",
        "yaml": """name: Hacker News 热点调研
variables:
  count: "3"
steps:
  - goto: https://news.ycombinator.com
  - 提取首页排名前 {{count}} 条帖子的标题、分数和链接，以清晰列表输出
  - 点击排名前 1 条帖子的链接，阅读页面后用中文总结核心内容（100字以内）
""",
    },
    {
        "id": "demo-github-search",
        "name": "示例：GitHub 仓库检索与登录接管",
        "yaml": """name: GitHub 仓库检索与人工接管演示
variables:
  repo: browser-use
steps:
  - goto: https://github.com
  - pause: 如需先登录 GitHub，请直接在右侧浏览器画面手动登录，完成后点击顶部「继续」
  - 在搜索框输入 {{repo}} 并回车搜索，进入 Star 数最高的仓库页面
  - 提取该仓库的完整名称、Star 数量、编程语言以及一句话简介
""",
    },
    {
        "id": "demo-simple-list",
        "name": "示例：极简纯 YAML 列表",
        "yaml": """# 最简写法：直接用短横线列出每一步的自然语言 Prompt
- 打开 https://example.com 并确认页面正常加载
- 提取页面标题、正文第一段文字以及页面中所有链接
""",
    },
]


def init_storage() -> None:
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    RUNS_DIR.mkdir(parents=True, exist_ok=True)

    if not CONFIG_FILE.exists():
        cfg = dict(DEFAULT_CONFIG)
        # Allow env pre-seeding
        if os.getenv("OPENAI_API_KEY"):
            cfg["api_key"] = os.getenv("OPENAI_API_KEY", "")
        elif os.getenv("DEEPSEEK_API_KEY"):
            cfg["provider"] = "deepseek"
            cfg["model_name"] = "deepseek-chat"
            cfg["base_url"] = os.getenv("DEEPSEEK_ENDPOINT", "https://api.deepseek.com/v1")
            cfg["api_key"] = os.getenv("DEEPSEEK_API_KEY", "")
            cfg["use_vision"] = False
        save_config(cfg)

    if not any(SCRIPTS_DIR.glob("*.json")):
        now = time.time()
        for idx, sample in enumerate(SAMPLE_SCRIPTS):
            save_script(
                script_id=sample["id"],
                name=sample["name"],
                yaml_content=sample["yaml"],
                created_at=now - (len(SAMPLE_SCRIPTS) - idx) * 60,
            )


def load_config() -> Dict[str, Any]:
    init_storage()
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        merged = dict(DEFAULT_CONFIG)
        merged.update(data)
        return merged
    except Exception:
        return dict(DEFAULT_CONFIG)


def public_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """Return a copy of the config that is safe to send to the browser.

    API keys must never leave the server: the UI only needs to know whether
    one is stored, which is exposed separately as ``has_api_key`` and
    ``has_jev_api_key``.
    """
    return {**cfg, "api_key": "", "jev_api_key": ""}


def _resolve_secret(
    incoming: Dict[str, Any],
    existing: Dict[str, Any],
    field: str,
    clear_flag: bool,
) -> str:
    """Keep a stored secret when the browser submits an empty field."""
    new_value = (incoming.get(field) or "").strip()
    if new_value:
        return new_value
    if clear_flag:
        return ""
    return existing.get(field, "")


def update_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Persist a config update without accidentally dropping the stored key.

    An empty key means "keep the existing key"; set the matching ``clear_*``
    flag to remove it. A non-empty key always wins and replaces the stored one.
    """
    existing = load_config()
    incoming = {**existing, **payload}
    clear_api_key = bool(incoming.pop("clear_api_key", False))
    clear_jev_api_key = bool(incoming.pop("clear_jev_api_key", False))
    incoming["api_key"] = _resolve_secret(incoming, existing, "api_key", clear_api_key)
    incoming["jev_api_key"] = _resolve_secret(incoming, existing, "jev_api_key", clear_jev_api_key)
    return save_config(incoming)


def save_config(cfg: Dict[str, Any]) -> Dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    merged = dict(DEFAULT_CONFIG)
    merged.update(cfg)
    CONFIG_FILE.write_text(json.dumps(merged, ensure_ascii=False, indent=2), encoding="utf-8")
    return merged


def list_scripts() -> List[Dict[str, Any]]:
    init_storage()
    items: List[Dict[str, Any]] = []
    for path in SCRIPTS_DIR.glob("*.json"):
        try:
            items.append(json.loads(path.read_text(encoding="utf-8")))
        except Exception:
            continue
    items.sort(key=lambda x: x.get("updated_at", 0), reverse=True)
    return items


def get_script(script_id: str) -> Optional[Dict[str, Any]]:
    path = SCRIPTS_DIR / f"{script_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def save_script(
    name: str,
    yaml_content: str,
    script_id: Optional[str] = None,
    created_at: Optional[float] = None,
) -> Dict[str, Any]:
    SCRIPTS_DIR.mkdir(parents=True, exist_ok=True)
    sid = script_id or uuid.uuid4().hex[:12]
    existing = get_script(sid)
    now = time.time()
    payload = {
        "id": sid,
        "name": (name or "未命名脚本").strip(),
        "yaml": yaml_content,
        "created_at": existing.get("created_at", created_at or now) if existing else (created_at or now),
        "updated_at": now,
    }
    (SCRIPTS_DIR / f"{sid}.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return payload


def delete_script(script_id: str) -> bool:
    path = SCRIPTS_DIR / f"{script_id}.json"
    if path.exists():
        path.unlink()
        return True
    return False


def save_run_record(record: Dict[str, Any]) -> None:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    rid = record.get("run_id") or uuid.uuid4().hex[:12]
    record["run_id"] = rid
    (RUNS_DIR / f"{rid}.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    # Keep latest 50 runs
    files = sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for old in files[50:]:
        try:
            old.unlink()
        except Exception:
            pass


def list_runs(limit: int = 20) -> List[Dict[str, Any]]:
    RUNS_DIR.mkdir(parents=True, exist_ok=True)
    files = sorted(RUNS_DIR.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    records: List[Dict[str, Any]] = []
    for f in files:
        try:
            records.append(json.loads(f.read_text(encoding="utf-8")))
        except Exception:
            continue
    return records
