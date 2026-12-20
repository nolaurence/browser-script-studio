from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional
import yaml

VAR_PATTERN = re.compile(r"\{\{\s*([a-zA-Z0-9_\u4e00-\u9fff.-]+)\s*\}\}")


@dataclass
class ParsedStep:
    index: int
    kind: str  # "prompt" | "goto" | "wait" | "pause"
    title: str
    prompt: str = ""
    url: str = ""
    wait_seconds: float = 0.0
    max_steps: int = 15
    use_vision: Optional[bool] = None
    disabled: bool = False
    raw: Any = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind,
            "title": self.title,
            "prompt": self.prompt,
            "url": self.url,
            "wait_seconds": self.wait_seconds,
            "max_steps": self.max_steps,
            "use_vision": self.use_vision,
            "disabled": self.disabled,
        }


@dataclass
class ParsedScript:
    name: str
    variables: Dict[str, str] = field(default_factory=dict)
    default_max_steps: int = 15
    steps: List[ParsedStep] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "variables": self.variables,
            "default_max_steps": self.default_max_steps,
            "steps": [s.to_dict() for s in self.steps],
        }


def render_template(text: str, variables: Dict[str, str]) -> str:
    if not text or not variables:
        return text

    def _replace(match: re.Match) -> str:
        key = match.group(1)
        if key in variables and variables[key] is not None:
            return str(variables[key])
        return match.group(0)

    return VAR_PATTERN.sub(_replace, text)


def parse_yaml_script(
    yaml_text: str,
    override_variables: Optional[Dict[str, Any]] = None,
    fallback_name: str = "未命名脚本",
) -> ParsedScript:
    if not yaml_text or not yaml_text.strip():
        raise ValueError("YAML 内容不能为空")

    try:
        data = yaml.safe_load(yaml_text)
    except yaml.YAMLError as e:
        mark = getattr(e, "problem_mark", None)
        if mark is not None:
            raise ValueError(f"YAML 语法错误（第 {mark.line + 1} 行，第 {mark.column + 1} 列）：{getattr(e, 'problem', str(e))}")
        raise ValueError(f"YAML 语法错误：{e}")

    if data is None:
        raise ValueError("YAML 内容为空")

    name = fallback_name
    variables: Dict[str, str] = {}
    default_max_steps = 15

    if isinstance(data, list):
        raw_steps = data
    elif isinstance(data, dict):
        if data.get("name"):
            name = str(data["name"]).strip()
        if isinstance(data.get("variables"), dict):
            for k, v in data["variables"].items():
                variables[str(k)] = "" if v is None else str(v)
        if data.get("max_steps") is not None:
            try:
                default_max_steps = max(1, min(100, int(data["max_steps"])))
            except (TypeError, ValueError):
                raise ValueError("顶层 max_steps 必须是整数")
        raw_steps = data.get("steps")
        if raw_steps is None:
            raise ValueError("YAML 对象格式必须包含 `steps:` 列表，或直接以 `- 步骤内容` 列表形式编写")
        if not isinstance(raw_steps, list):
            raise ValueError("`steps` 必须是一个 YAML 列表（使用 `- ` 开头）")
    else:
        raise ValueError("YAML 顶层必须是列表（`- 步骤`）或包含 `steps:` 的对象")

    if override_variables:
        for k, v in override_variables.items():
            if v is not None:
                variables[str(k)] = str(v)

    parsed_steps: List[ParsedStep] = []
    for idx, item in enumerate(raw_steps):
        if item is None:
            continue

        if isinstance(item, str):
            text = render_template(item.strip(), variables)
            if not text:
                continue
            parsed_steps.append(
                ParsedStep(
                    index=len(parsed_steps),
                    kind="prompt",
                    title=text[:80],
                    prompt=text,
                    max_steps=default_max_steps,
                    raw=item,
                )
            )
            continue

        if isinstance(item, dict):
            disabled = bool(item.get("disabled", False))
            step_max = default_max_steps
            if item.get("max_steps") is not None:
                try:
                    step_max = max(1, min(100, int(item["max_steps"])))
                except (TypeError, ValueError):
                    raise ValueError(f"第 {idx + 1} 步的 max_steps 必须是整数")

            use_vision = item.get("use_vision", None)
            if use_vision is not None:
                use_vision = bool(use_vision)

            if "goto" in item:
                url = render_template(str(item["goto"]).strip(), variables)
                if not url:
                    raise ValueError(f"第 {idx + 1} 步的 goto 不能为空")
                if not url.startswith(("http://", "https://")):
                    url = "https://" + url
                title = render_template(str(item.get("name") or f"打开 {url}"), variables)
                parsed_steps.append(
                    ParsedStep(
                        index=len(parsed_steps),
                        kind="goto",
                        title=title[:80],
                        url=url,
                        max_steps=1,
                        disabled=disabled,
                        raw=item,
                    )
                )
            elif "wait" in item:
                try:
                    sec = float(item["wait"])
                except (TypeError, ValueError):
                    raise ValueError(f"第 {idx + 1} 步的 wait 必须是数字（秒）")
                sec = max(0.1, min(300.0, sec))
                title = render_template(str(item.get("name") or f"等待 {sec:g} 秒"), variables)
                parsed_steps.append(
                    ParsedStep(
                        index=len(parsed_steps),
                        kind="wait",
                        title=title[:80],
                        wait_seconds=sec,
                        max_steps=1,
                        disabled=disabled,
                        raw=item,
                    )
                )
            elif "pause" in item:
                msg = render_template(str(item["pause"] or "等待人工在右侧浏览器操作后点击继续").strip(), variables)
                title = render_template(str(item.get("name") or f"人工接管：{msg}"), variables)
                parsed_steps.append(
                    ParsedStep(
                        index=len(parsed_steps),
                        kind="pause",
                        title=title[:80],
                        prompt=msg,
                        max_steps=1,
                        disabled=disabled,
                        raw=item,
                    )
                )
            elif "prompt" in item or "task" in item:
                raw_prompt = item.get("prompt") if "prompt" in item else item.get("task")
                prompt_text = render_template(str(raw_prompt or "").strip(), variables)
                if not prompt_text:
                    raise ValueError(f"第 {idx + 1} 步的 prompt 不能为空")
                title = render_template(str(item.get("name") or prompt_text), variables)
                parsed_steps.append(
                    ParsedStep(
                        index=len(parsed_steps),
                        kind="prompt",
                        title=title[:80],
                        prompt=prompt_text,
                        max_steps=step_max,
                        use_vision=use_vision,
                        disabled=disabled,
                        raw=item,
                    )
                )
            else:
                # 兼容形如 "- 登录页面: 打开登录页并输入账号" 的单键写法
                if len(item) == 1:
                    k, v = next(iter(item.items()))
                    prompt_text = render_template(str(v or "").strip(), variables)
                    title = render_template(str(k).strip(), variables)
                    if prompt_text:
                        parsed_steps.append(
                            ParsedStep(
                                index=len(parsed_steps),
                                kind="prompt",
                                title=title[:80],
                                prompt=prompt_text,
                                max_steps=default_max_steps,
                                raw=item,
                            )
                        )
                        continue
                raise ValueError(f"第 {idx + 1} 步格式无法识别，支持纯文本、prompt、goto、wait 或 pause")
            continue

        raise ValueError(f"第 {idx + 1} 步必须是字符串或映射对象")

    if not parsed_steps:
        raise ValueError("至少需要包含 1 个有效执行步骤")

    return ParsedScript(
        name=name,
        variables=variables,
        default_max_steps=default_max_steps,
        steps=parsed_steps,
    )
