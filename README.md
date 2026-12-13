# doubao-web2api

**把豆包网页版变成你的本地 API：图片、视频、首尾帧、号池、并发、去水印，全部走网页免费额度。**

[![CI](https://github.com/bujianhe/doubao-web2api/actions/workflows/ci.yml/badge.svg)](https://github.com/bujianhe/doubao-web2api/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)

不是逆向内部接口，而是用 Playwright 驱动一个真实登录的 Chrome，像人一样操作网页。豆包改版时只需要调整选择器，不会因为协议变化整体失效。

## 亮点

| 亮点 | 说明 |
|---|---|
| 🆓 **免费额度** | 不买 API，直接用豆包账号的每日免费额度；额度用完由号池切换 |
| 🌐 **网页 → HTTP / CLI** | OpenAI 兼容生图接口 + 异步视频任务 + CLI + Python 库，换 `base_url` 就能接 |
| 👥 **号池** | 多账号独立 Chrome profile；自动选可用账号、额度冷却、登录失效隔离 |
| ⚡ **并发** | 同账号多 tab（默认 2）+ 跨账号并行，`tabs_per_account` / `max_parallel` 可配 |
| 🎬 **首尾帧** | 图生视频：第一张首帧、第二张尾帧 |
| 🧹 **去水印** | 图片/视频下载后可选去除豆包水印（尽力去除，非无损） |
| 🖥️ **管理界面** | 账号扫码、产物预览/下载、跳转豆包会话、筛选、并发设置 |
| 🔐 **登录持久** | 扫码一次，重启电脑后登录态仍在（始终用 Playwright 打开同一 profile） |
| 🧩 **会话可追溯** | 每个产物保存 prompt、账号、豆包会话 URL，点一下回到原对话 |
| 🛠️ **稳定路线** | 操作真实页面而不是逆向内部协议，改版只需改选择器 |

> “免费”指使用豆包网页版的每日免费额度，不是无限免费；多账号自动化和去水印请自行评估风控与合规风险。

## 界面

| 账号与号池 | 产物与会话 |
|---|---|
| ![账号与号池](docs/ui-accounts.png) | ![产物与会话](docs/ui-artifacts.png) |

![并发与去水印设置](docs/ui-settings.png)

## 为什么不用现成的逆向项目

| | 逆向内部接口 | 本项目（网页操作） |
|---|---|---|
| 原理 | 直接调豆包内部 API | 驱动真实 Chrome 操作页面 |
| 风控 | 一次 `rate limited` 可能锁账号 | 行为和真人一致 |
| 改版 | 接口一变就整体失效 | 改选择器即可 |
| 速度 | 快 | 慢一点，但视频本来就要等 5–10 分钟 |

## 环境要求

- Python 3.10+
- Google Chrome（或 Chromium）
- 一个豆包账号
- macOS / Linux / Windows

## 安装

### 方式一：pip / venv

```bash
git clone https://github.com/bujianhe/doubao-web2api
cd doubao-web2api
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

需要去水印再加：

```bash
pip install -e ".[watermark]"
```

如果机器上没有 Chrome，让 Playwright 装一份：

```bash
playwright install chromium
```

### 方式二：一键脚本

```bash
curl -fsSL https://raw.githubusercontent.com/bujianhe/doubao-web2api/main/scripts/install.sh | bash
```

脚本会 clone、建 venv、安装依赖；没有 Chrome 时自动装 Playwright Chromium。默认带 `watermark` 依赖，可以 `EXTRAS= bash install.sh` 关闭。

### 方式三：Release wheel

打 tag 后 GitHub Actions 会自动构建 wheel/sdist，并附到 Release：

```bash
pip install https://github.com/bujianhe/doubao-web2api/releases/download/v0.7.0/doubao_web2api-0.7.0-py3-none-any.whl
```

## 快速开始

### 1. 登录（只需一次）

```bash
doubao-web2api login
```

会打开一个可见的 Chrome 窗口。勾选协议、用豆包 App 扫码，登录成功后窗口自动关闭，登录态保存到：

```
~/.doubao-web2api/profile
```

检查登录态：

```bash
doubao-web2api status
```

### 多账号

每个账号对应一个独立的 Chrome profile，登录态互不影响：

```bash
doubao-web2api login --account work
doubao-web2api login --account personal
doubao-web2api status                 # 检查全部账号
```

指定账号生成：

```bash
doubao-web2api image "一只橘猫" --account work
doubao-web2api video "程序员深夜在办公室" --account personal
```

不传 `--account` 时自动选择可用账号（未冷却、未失效、最久未使用）。某个账号额度用完会冷却到次日 0 点，并自动切换下一个。

### 同账号并行

一个账号对应一个 Chrome 实例；同一个账号的多个任务会在该 Chrome 里各开一个 tab，共享登录态：

```bash
doubao-web2api serve --tabs-per-account 2   # 默认 2
doubao-web2api serve --tabs-per-account 1   # 串行
```

结构：

```
账号 A ── Chrome A（profile A）
           ├── tab 1 → 任务 1
           └── tab 2 → 任务 2
```

`tabs_per_account` 控制同账号并发数；`max_parallel` 是全局上限，默认等于「账号数 × tabs_per_account」。

### 2. 命令行生成

图片：

```bash
doubao-web2api image "一只橘猫坐在窗台上，水彩插画风格" --out ./output
```

视频：

```bash
doubao-web2api video "程序员深夜在办公室盯着电脑，屏幕光照在脸上，镜头缓慢推进" \
  --duration 10 --ratio 16:9 --out ./output
```

首尾帧（图生视频）：

```bash
doubao-web2api video "从第一张图平滑过渡到第二张图，镜头缓慢推进" \
  --first-frame ./first.png \
  --last-frame ./last.png \
  --out ./output
```

> 第一张图 = 首帧，第二张图 = 尾帧。只传 `--first-frame` 就是普通的图生视频。
> 上传图片后豆包会弹「安全确认」，程序会自动点确认。

生成结果：

```
output/
└── 20261210-213400-video-a1b2/
    ├── video.mp4
    └── metadata.json
```

### 3. 本地 HTTP 服务

```bash
doubao-web2api serve --host 127.0.0.1 --port 8787
```

图片（OpenAI 兼容）：

```bash
curl http://127.0.0.1:8787/v1/images/generations \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"一只橘猫坐在窗台上，水彩插画风格"}'
```

返回：

```json
{
  "created": 1796900000,
  "data": [{"url": "http://127.0.0.1:8787/v1/files/<task_id>/image-1.png"}]
}
```

视频（异步任务）：

```bash
curl http://127.0.0.1:8787/v1/videos/generations \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"程序员深夜在办公室","duration":10,"ratio":"16:9"}'

# 返回 {"id": "...", "status": "queued"}
curl http://127.0.0.1:8787/v1/videos/generations/<id>
```

首尾帧用 base64 或 data URL：

```bash
curl http://127.0.0.1:8787/v1/videos/generations \
  -H 'Content-Type: application/json' \
  -d "{
    \"prompt\": \"从第一张图平滑过渡到第二张图\",
    \"first_frame\": \"$(base64 -i first.png)\",
    \"last_frame\": \"$(base64 -i last.png)\"
  }"
```

`last_frame` 必须和 `first_frame` 一起提交。

### 4. 管理界面

```bash
doubao-web2api serve
```

打开 http://127.0.0.1:8787/ui/

- **账号**：状态、额度冷却、`+ 添加账号`（每个账号独立 Chrome profile），二维码直接显示在页面
- **产物**：图片/视频预览、下载、打开对应的豆包会话、删除本地文件
- **设置**：同账号 tab 数、全局并发，保存即时生效

界面接口在 `/api/*`，OpenAI 兼容接口仍在 `/v1/*`。

> 扫码登录会在服务器上打开一个 Chrome 窗口；二维码同时显示在网页里。

### 5. 去水印（可选）

安装额外依赖：

```bash
pip install -e ".[watermark]"
```

开启方式：

```bash
# CLI
doubao-web2api image "..." --remove-watermark
doubao-web2api video "..." --remove-watermark

# 环境变量
export DOUBAO_REMOVE_WATERMARK=1
```

HTTP 请求体加 `"remove_watermark": true`；管理界面「设置」里也有「下载后自动去水印」开关。

实现方式：

- 图片：定位右下角水印区域，纯色背景用矩形 inpaint，复杂背景用局部差异掩码 inpaint
- 视频：豆包水印会在几个角之间移动，逐帧用模板匹配定位后 inpaint，再合并原音轨

限制：

- 属于**尽力去除**，不是无损还原；复杂纹理背景可能留下轻微涂抹痕迹
- 水印淡入淡出或移动中的帧可能漏检
- 视频处理需要 `ffmpeg`，10 秒 720p 约 2–3 秒（M 系列 Mac）
- 请只处理你有权使用的内容，并遵守豆包的使用条款

### 6. MCP Server

```bash
pip install -e ".[mcp]"
doubao-web2api mcp
```

Claude Desktop / Cursor 配置（路径换成你的项目）：

```json
{
  "mcpServers": {
    "doubao-web2api": {
      "command": "/Users/you/doubao-web2api/.venv/bin/doubao-web2api",
      "args": ["mcp"]
    }
  }
}
```

工具：

- `list_accounts`
- `generate_image`（同步等待结果）
- `generate_video`（返回 task_id，配合 `get_task` / `wait_for_task`）
- `list_tasks` / `list_artifacts`
- `remove_watermark_file`

> MCP 走 stdio，日志会写到 stderr；不要把普通 print 混进 stdout。

### 7. 自诊断

```bash
doubao-web2api doctor
doubao-web2api doctor --no-live
```

会检查：

- Python / Chrome / ffmpeg / OpenCV
- 账号注册表和登录态
- 视频生成入口、图片生成入口、模型选择器、文件上传入口
- 输出目录和去水印模板

> 实时检查会启动一次无头浏览器；先停止 `serve`，避免同一个 profile 被占用。

### 8. 用 OpenAI Python SDK 直连

```python
from openai import OpenAI

client = OpenAI(base_url="http://127.0.0.1:8787/v1", api_key="local")
result = client.images.generate(
    model="doubao-image",
    prompt="一只橘猫坐在窗台上，水彩插画风格",
    n=1,
)
print(result.data[0].url)
```

### 9. 作为 Python 库

```python
from doubao_web2api import Settings, generate_video

settings = Settings.from_env()
result = generate_video(
    settings,
    "从第一张图平滑过渡到第二张图",
    first_frame="first.png",
    last_frame="last.png",
)
print(result.video)
```

## HTTP 接口

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/health` | 健康检查 |
| GET | `/v1/models` | 模型列表 |
| GET | `/v1/accounts` | 账号列表与可用状态 |
| POST | `/v1/images/generations` | 生成图片（同步，最长 300 秒） |
| POST | `/v1/videos/generations` | 创建视频任务（异步） |
| GET | `/v1/videos/generations` | 最近任务列表 |
| GET | `/v1/videos/generations/{id}` | 查询任务状态与结果 |
| GET | `/v1/files/{task_id}/{filename}` | 下载产物 |

设置 `DOUBAO_WEB2API_TOKEN` 后，所有 `/v1/*` 接口都要带：

```
Authorization: Bearer <token>
```

### 模型选择

请求体里的 `model` 会映射到豆包页面上的模型选择器：

| 类型 | 模型 ID | 页面标签 | 说明 |
|---|---|---|---|
| 视频 | `seedance-2.0-mini` | Seedance 2.0 Mini | 默认，日常生成 |
| 视频 | `seedance-2.0-fast` | Seedance 2.0 Fast | 快速出片 |
| 视频 | `seedance-2.0` / `seedance-2.5` / `seedance-2.5-flash` | 同名 | 可能需要订阅，未开通会抛 `ModelUnavailable` |
| 图片 | `doubao-image` / `seedream-5.5` | Seedream 5.5 | 默认 |
| 图片 | `seedream-5.0-flash` | Seedream 5.0 Flash | 实测可切换 |
| 图片 | `seedream-5.0-pro` / `seedream-4.5` / `seedream-4.0` | 同名 | 以豆包页面为准 |

```bash
curl http://127.0.0.1:8787/v1/videos/generations \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"程序员深夜在办公室","model":"seedance-2.0-fast"}'
```

> 图片/视频生成没有「思考强度」参数；深度思考是文本聊天能力，当前项目未封装 chat。

## 常见问题

- **支持自动签到领积分吗？** 豆包网页版没有签到/积分入口；免费额度按天自动刷新，本项目不做签到。
- **支持思考强度吗？** 图片/视频生成没有这个参数；本项目也未封装文本聊天接口。
- **能选择模型吗？** 可以，见上面的模型表；需要订阅的模型会明确报错，不会静默降级。
- **需要 Docker 吗？** 不需要，pip/venv 或一键脚本即可。本项目暂不提供 Docker 镜像。

## 环境变量

| 变量 | 默认值 | 说明 |
|---|---|---|
| `DOUBAO_HOME` | `~/.doubao-web2api` | 配置、账号注册表和 profile 根目录 |
| `DOUBAO_PROFILE` | `~/.doubao-web2api/profile` | 单账号模式：直接指定 Chrome profile |
| `DOUBAO_ACCOUNT` | 空 | 默认账号名（HTTP/CLI 未显式指定时使用） |
| `DOUBAO_REMOVE_WATERMARK` | 空 | 设为 1 时下载后自动去水印 |
| `DOUBAO_TABS_PER_ACCOUNT` | `2` | 同账号并行 tab 数，1 为串行 |
| `DOUBAO_MAX_PARALLEL` | 自动 | 全局并发上限，默认「账号数 × tabs_per_account」 |
| `DOUBAO_OUTPUT` | `./output` | 产物根目录 |
| `DOUBAO_MODE` | `offscreen` | `headed` / `offscreen` / `headless` |
| `DOUBAO_CHROME` | 自动探测 | Chrome 可执行文件路径 |
| `DOUBAO_TIMEOUT` | `900` | 单次生成超时（秒） |
| `DOUBAO_POLL_INTERVAL` | `2` | 轮询间隔（秒） |
| `DOUBAO_WEB2API_TOKEN` | 空 | 本地接口鉴权 Token |
| `DOUBAO_WEB2API_HOST` | `127.0.0.1` | 监听地址 |
| `DOUBAO_WEB2API_PORT` | `8787` | 监听端口 |

## 任务持久化

任务历史保存在：

```
~/.doubao-web2api/tasks.sqlite3
```

- 服务重启后，已完成任务仍在 `/api/tasks` 和产物页里
- 重启时处于 `running` 的任务会标记为 `Interrupted`
- 重启时处于 `queued` 的任务会重新入队

## 已知限制

- **水印**：豆包生成的图片和视频带「豆包 AI 生成」水印。可用 `--remove-watermark` / `remove_watermark` 尽力去除，但复杂背景可能有痕迹，视频水印会动态换角。
- **首尾帧**：上传两张图时，第一张按首帧、第二张按尾帧处理；只传一张就是图生视频。`last_frame` 不能单独使用。
- **安全确认**：上传图片后豆包会弹出素材授权确认，程序会自动点「确认」。
- **额度**：消耗豆包账号的每日免费额度，具体次数以豆包页面为准。
- **耗时**：视频约 5–10 分钟，图片约 30 秒。
- **人机验证**：偶发会弹图片选择类验证。程序会抛 `VerificationRequired`，用 `--mode headed` 手动过一次即可。
- **并发模型**：每个账号一个常驻 Chrome，同账号任务各开一个 tab；`tabs_per_account=1` 即串行。并行会同时占用更多内存，也更容易触发风控。
- **多账号风控**：多账号自动化比单账号更容易触发风控，建议控制账号数量和频率。
- **不要用普通 Chrome 打开自动化 profile**：Playwright 的 Cookie 加密方式和普通 Chrome 不一致，混用会导致登录态失效。所有自动化（登录、生成）都必须通过本项目启动的 Playwright 浏览器。
- **登录态**：二维码会过期；`login` 命令会等待最多 10 分钟，并自动刷新二维码。

## 风险提示

本项目通过浏览器自动化操作豆包网页版，可能违反豆包的用户协议，账号存在被限制的风险。请只用自己的账号、控制频率，并自行承担使用后果。本项目与字节跳动/豆包官方无关。

## Roadmap

- [ ] 多图批量生成
- [ ] 任务取消
- [ ] 更高质量的去水印后端（LaMa）
- [ ] 文本聊天接口（思考强度）

## 关键词

**搜索别名：** `doubao2api` · `doubao 2api` · `doubao-web2api` · `豆包2api` · `豆包网页版 API` · `豆包逆向` · `免费豆包 API` · `Seedance API` · `Seedream API` · `豆包去水印` · `豆包号池` · `豆包并发` · `豆包首尾帧`

## License

MIT
