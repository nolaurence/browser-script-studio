# Browser Script Studio

使用 YAML 编排多步浏览器任务。前端采用 Umi 4、React 19、TypeScript 和 Ant Design 5，后端使用 FastAPI、Browser Use 和 Playwright，通过同源 noVNC 提供实时操作画面。

## 核心特性

- **YAML 列表式多步执行**：每一项就是一个独立的 AI Prompt 步骤，所有步骤共享同一个持久化 Chromium 会话（保留 Cookie、标签页和登录态）。
- **混合确定性步骤与人工接管**：除自然语言 `prompt` 外，原生支持 `goto`（0 Token 跳转）、`wait`（等待）、`pause`（人工接管暂停点）及 `{{变量}}` 参数替换。
- **左右分栏实时调试**：
  - 左侧：脚本库管理 + 自动识别变量速填 + 实时校验 YAML 编辑器 + 步骤流水线卡片（支持**仅运行单步**、`从此步向后继续执行`）。
  - 右侧：同屏内嵌实时浏览器画面（同源反代 noVNC，自动免密连接），支持随时暂停并在画面中直接手动登录/过验证码后继续。
  - 底部：WebSocket 实时流式日志、步骤结果汇总（一键复制）、运行历史记录。
- **多厂商模型持久化配置**：内置 OpenAI / 兼容中转站、DeepSeek（自动关闭 Vision）、Anthropic Claude、Google Gemini、阿里百炼、硅基流动、Moonshot、Ollama、Azure OpenAI。
- **双执行引擎**：默认使用 Browser Use + 大模型；可在模型配置中切换为 Jev Ultrafast（TypeSafe），把每个 AI 步骤交给 Jev 在当前标签页内快速执行。
- **深色和浅色模式**。两种模式都采用 Ant Design 默认主题色。首次打开跟随系统，点击右上角的太阳或月亮图标切换，偏好保存在当前浏览器，并在同源标签页间同步。切换不会重载编辑器或实时浏览器，远端网站保持自己的配色。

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

## Jev Ultrafast 执行引擎

在 **「⚙ 模型配置」** 中把 **执行引擎** 切到 **Jev Ultrafast（TypeSafe，快速执行）**，填写 [TypeSafe](https://typesafe.ai) 的 API Key（模型默认 `jev-latest`），并配置下方的 **文本模型**。切换后：

- 每个 YAML 的自然语言步骤会作为一个独立任务交给 Jev，在当前标签页内执行；`goto`、`wait`、`pause` 仍由 Studio 直接处理。
- 如果当前标签页是空白页，且指令以 `打开 https://example.com` 这类明确的单网址导航开头，Studio 会先打开该网址，再把原指令交给 Jev。需要在非空白页上明确跳转，或只想打开页面、不调用模型时，使用 `goto`。
- YAML 变量会作为候选输入传给 Jev，由 Jev 决定是否填写以及填写到哪个字段；没有可用的变量时，Jev 会调用文本模型生成输入框内容。
- 单步最大动作数可配置（默认 20，范围 1–200）；Jev 步骤执行期间不支持中途暂停，暂停/停止会在步骤之间生效。
- Jev 需要通过 Chrome 远程调试端口连接浏览器，容器内默认使用 `9222`（与 Studio 的 Chromium 共用）。

Jev 运行时以 MIT 许可 vendor 在 `app/jev_ultrafast/`，来源与版权信息见 `app/jev_ultrafast/NOTICE` 和 `LICENSE`。

## 网站验证与浏览器会话

脚本跳转和 AI 操作时，工作台检查主页面的 [Cloudflare 验证响应头](https://developers.cloudflare.com/cloudflare-challenges/challenge-types/challenge-pages/detect-response/) 和验证页特征。普通网页里的嵌入式验证组件不会单独触发接管。

1. 如果安全检查能自行完成，工作台会自动等待并继续当前任务。
2. 如果页面出现 Cloudflare 的「Verify you are human」确认框，工作台会尝试自动点击并等待页面放行；验证通过后会立即保存 Cookie 并继续执行。
3. 自动处理仍失败时，任务进入「等待验证」。请在实时画面中手动完成验证，等目标页面打开后点击「验证完成，继续」。提前点击会保留暂停状态。等待期间可以停止任务。
4. 如果遇到未自动识别的登录或验证页面，可以点击「暂停」手动操作，或在 YAML 中预设 `pause` 步骤。网站可能继续要求图形验证码或其他人工交互，工作台无法保证每次都能自动通过。

同一实例的脚本共用浏览器上下文。**刷新画面**只重连 noVNC，**重启浏览器**会关闭标签页并从 `./data/browser/cookies.json` 恢复 Cookie。需要全新会话时，在重启按钮旁的菜单选择「清空会话并重启」，或开启「运行前重置浏览器」后运行全部。单步和续跑会沿用当前会话。

Cookie 文件和模型配置包含敏感信息，请限制数据目录和工作台的访问权限，避免将服务端口直接暴露到公网。API Key 与 Jev API Key 只保存在服务器的 `./data/config.json` 中，接口不会将其回传给浏览器；修改其他配置时留空即可保留已保存的 Key，需要删除时勾选对应的「清除已保存的 API Key」。网站可能因为 Cookie 过期、网络变化或其他登录条件而再次要求验证。

实现参考项目锁定版本的 [Browser Use 浏览器配置](https://github.com/browser-use/browser-use/blob/0.1.48/docs/customize/browser-settings.mdx)、[生命周期钩子](https://github.com/browser-use/browser-use/blob/0.1.48/docs/customize/hooks.mdx)、[自定义动作](https://github.com/browser-use/browser-use/blob/0.1.48/docs/customize/custom-functions.mdx) 和 [Agent 上下文复用](https://github.com/browser-use/browser-use/blob/0.1.48/docs/customize/agent-settings.mdx)。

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
├── web/
│   ├── .umirc.ts         # Umi 路由、开发代理和构建配置
│   └── src/
│       ├── layouts/      # 全局布局、Ant Design 主题和中文语言包
│       ├── pages/Studio/ # 工作台路由页面
│       ├── hooks/        # 脚本与 YAML 解析、模型配置、WebSocket 任务状态
│       ├── components/   # 编辑器、步骤列表、浏览器、运行输出及弹窗
│       ├── theme.ts      # 主题选择与本机偏好
│       └── styles/       # 编辑器与实时浏览器样式
├── app/
│   ├── main.py          # FastAPI 路由、WebSocket 事件流、noVNC HTTP/WS 透明反代
│   ├── runner.py        # 持久浏览器多步执行引擎（单步/续跑/暂停/人工接管）
│   ├── verification.py  # 主页面验证检测
│   ├── yaml_parser.py   # YAML 列表解析与 {{var}} 模板替换
│   ├── llm_factory.py   # 多厂商 LangChain 模型工厂
│   └── storage.py       # 脚本库、模型配置与运行历史本地持久化
├── tests/               # 离线 Chromium 集成测试
├── Dockerfile           # 多阶段构建（Umi 构建 + Python/Playwright/noVNC 运行时）
├── docker-compose.yml
├── supervisord.conf
├── requirements.txt
└── .env.example
```

## 前端本地开发

```bash
cd web
npm ci
npm run dev   # 默认 http://localhost:8000，代理 /api、/ws、/vnc 到 127.0.0.1:7788
npm run build # 生成 Umi 类型，执行 TypeScript 检查并输出到 ../app/static
```

开发时先启动后端。生产环境由 FastAPI 在根路径提供 Umi 生成的首页，在 `/assets/` 提供带哈希的 JS、CSS 和异步资源。前端结构参考 [Ant Design 的 Umi 指南](https://ant.design/docs/react/use-with-umi-cn/) 和 [主题配置](https://ant.design/docs/react/customize-theme-cn/)。

## 本地测试

使用 Python 3.11，在仓库根目录激活虚拟环境并完成前端构建后运行

```bash
python -m pip install -r requirements.txt
python -m playwright install chromium
python -m unittest discover -s tests -v
```

测试使用临时数据目录、本地模拟站点和模型回复，无需提供真实 API Key。页面测试会启动临时 FastAPI 服务，检查工作台、WebSocket 和模拟 noVNC 的二进制消息转发。缺少前端构建产物时会跳过页面测试。
