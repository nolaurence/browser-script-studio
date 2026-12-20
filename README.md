# Browser Script Studio

仿 Browserbase 工作台风格的 **YAML 多步脚本化浏览器自动化平台**，基于 `browser-use` + Playwright + FastAPI + 同源 noVNC 构建。

## 核心特性

- **YAML 列表式多步执行**：每一项就是一个独立的 AI Prompt 步骤，所有步骤共享同一个持久化 Chromium 会话（保留 Cookie、标签页和登录态）。
- **混合确定性步骤与人工接管**：除自然语言 `prompt` 外，原生支持 `goto`（0 Token 跳转）、`wait`（等待）、`pause`（人工接管暂停点）及 `{{变量}}` 参数替换。
- **左右分栏实时调试**：
  - 左侧：脚本库管理 + 自动识别变量速填 + 实时校验 YAML 编辑器 + 步骤流水线卡片（支持**仅运行单步**、`从此步向后继续执行`）。
  - 右侧：同屏内嵌实时浏览器画面（同源反代 noVNC，自动免密连接），支持随时暂停并在画面中直接手动登录/过验证码后继续。
  - 底部：WebSocket 实时流式日志、步骤结果汇总（一键复制）、运行历史记录。
- **多厂商模型持久化配置**：内置 OpenAI / 兼容中转站、DeepSeek（自动关闭 Vision）、Anthropic Claude、Google Gemini、阿里百炼、硅基流动、Moonshot、Ollama、Azure OpenAI。

## 快速启动（Docker Compose）

```bash
git clone git@github.com:nolaurence/browser-script-studio.git
cd browser-script-studio
cp .env.example .env
docker compose up -d --build
```

启动后直接打开浏览器访问：

- **工作台（已内嵌实时浏览器）**：`http://localhost:7788`
- **独立 noVNC（备用）**：`http://localhost:6080/vnc.html`（默认密码 `youvncpassword`）

首次打开点击右上角 **「⚙ 模型配置」** 填写你的大模型 API Key 即可使用（配置和脚本均持久化保存在 `./data` 目录）。

## YAML 脚本写法

### 写法一：极简纯列表

```yaml
- 打开 https://news.ycombinator.com
- 找到首页排名前 3 的帖子，提取标题和链接
- 点开第 1 条帖子并用中文总结核心观点
```

### 写法二：带变量、快捷步骤与人工接管点

```yaml
name: GitHub 仓库检索
variables:
  repo: browser-use
steps:
  - goto: https://github.com                  # 确定性跳转，0 Token
  - pause: 如需手动登录，请在右侧操作后点击继续  # 人工接管点
  - wait: 2                                   # 等待 2 秒
  - prompt: 搜索 {{repo}} 并总结 Star 最高仓库的简介
    max_steps: 12                             # 可选：单步最大动作数
```

## 目录结构

```text
browser-script-studio/
├── web/                 # React 19 + TypeScript + Vite + Ant Design v5 前端源码
│   └── src/
│       ├── App.tsx
│       └── components/  # YamlEditor / StepList / BrowserPane / ConfigModal / HelpModal
├── app/
│   ├── main.py          # FastAPI 路由、WebSocket 事件流、noVNC HTTP/WS 透明反代
│   ├── runner.py        # 持久浏览器多步执行引擎（单步/续跑/暂停/人工接管）
│   ├── yaml_parser.py   # YAML 列表解析与 {{var}} 模板替换
│   ├── llm_factory.py   # 多厂商 LangChain 模型工厂
│   └── storage.py       # 脚本库、模型配置与运行历史本地持久化
├── Dockerfile           # 多阶段构建（前端 Vite 构建 + Python/Playwright/noVNC 运行时）
├── docker-compose.yml
├── supervisord.conf
├── requirements.txt
└── .env.example
```

## 前端本地开发

```bash
cd web
npm install
npm run dev   # 默认代理 /api、/ws、/vnc 到 http://127.0.0.1:7788
```
