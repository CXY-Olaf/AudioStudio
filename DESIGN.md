# Audio Studio 前后端一体化设计

把 GPT-SoVITS 与 Qwen3-TTS 包装成本地语音合成产品：界面与接口同源 **5302**（后端直接托管前端），ChatGPT 式极简界面，数据集中管理，测试统一管理。

## 1. 设计原则

- **极简界面**：以图标为主，文字能省则省；交互习惯与 ChatGPT 一致（侧栏 + 消息流 + 底部输入框）。
- **数据安全**：`data/` 是唯一数据源（数据库 + 音频 + 声音 + 备份），自动备份 + 手动备份 + 一键导出，防止遗失。
- **整洁防臃肿**：每个文件都有用途；测试只进 `tests/`；运行产物只进 `data/` 或 `.runtime/`；不做前端构建，不引入 node_modules。
- **复用已验证代码**：两个引擎的推理逻辑沿用此前实测通过的参数与调用方式，各自使用模型自带的 Python 环境，模型目录保持只读。
- **本机安全**：两个端口只绑定 127.0.0.1，仅本机可访问。

## 2. 总体架构

```
┌──────────────────────────────────────────────────────┐
│ 系统默认浏览器  http://127.0.0.1:5302（端口可自动调整） │
│  ├─ /            静态前端（纯静态，无构建）             │
│  └─ /api/*       REST + SSE（同源，无跨端口请求）       │
└───────────────────────┬──────────────────────────────┘
                        │ REST /api/*  +  SSE /api/events
┌───────────────────────▼──────────────────────────────┐
│ FastAPI 后端（同时托管前端与 API）                      │
│  ├─ 会话/任务/音频/声音/设置  REST + CRUD              │
│  ├─ SQLite (data/studio.db, WAL, 每日自动备份)         │
│  ├─ 任务调度器 (全局并发 1, 排队, 失败重试入口)          │
│  └─ 引擎进程管理器 (常驻 worker, 崩溃自动重启)          │
│       ├─ GPT  worker ← GPT-SoVITS 自带 python         │
│       └─ Qwen worker ← Qwen3-TTS venv python          │
└──────────────────────────────────────────────────────┘
```

**为什么用子进程 worker 而不是直接 import 两个模型？**
两个模型各自的 Python 环境互不兼容（GPT 是旧版 torch 的集成环境，Qwen 是 torch 2.6 venv）。用各自的解释器各起一个常驻进程，通过 stdio JSON 协议通信：环境完全隔离、模型常驻显存（一次加载多次合成）、任何一个崩溃不影响后端，自动重启即可。

## 3. 前端设计（由 5302 同源托管，时间轴工作台）

> 当前主界面是时间轴（见 §12）。以下 3.1–3.3 保留早期聊天形态的设计记录，交互细节以 §12.4 为准。

纯静态：`index.html + css + 原生 js + 内联 SVG 图标`，无框架、无构建、无 node_modules。

### 3.1 布局

```
┌──────────┬────────────────────────────────────────────┐
│ ☰ 侧栏    │  会话标题(可编辑)            [模型徽标] [···] │
│          ├────────────────────────────────────────────┤
│ ＋ 新任务 │                                            │
│ 🔍 搜索  │   用户气泡 (右): 输入的文本                   │
│ ──────── │                                            │
│ 历史列表  │   音频卡片 (左): ●播放 ───进度条─── 2.3s      │
│  标题     │              合成文本 (灰色)                 │
│  ···     │              [⬇] [↻] [🗑]        [模型徽标] │
│ ──────── │                                            │
│ ⚙ 设置   │                                            │
│ ? 帮助   │ ┌────────────────────────────────────────┐ │
│          │ │ 选项: [模型▾][声音▾][语言▾][⚙更多]      │ │
│          │ │ 输入框 (自动增高)                       │ │
│          │ │                              [➤ 发送] │ │
│          │ └────────────────────────────────────────┘ │
└──────────┴────────────────────────────────────────────┘
```

### 3.2 各区域对应需求

| 需求 | 落点 |
|---|---|
| 输入 | 底部输入框（ChatGPT 同款），Enter 发送 / Shift+Enter 换行 |
| 输出结果 | 消息流中的音频卡片：播放条、时长、原文、下载/重新生成/删除 |
| 历史结果 | 左侧栏历史会话列表：点击加载、搜索、悬停出「重命名 / 删除」菜单，支持置顶 |
| 模型 | 输入框上方「模型」下拉：GPT-SoVITS v2 / Qwen3-TTS 1.7B，带就绪状态小圆点 |
| 选项 | 输入框上方弹出面板：模型、声音、语言、语速；每项带 ▶ 示例试听（`data/samples`） |
| 声纹 | 声音下拉与设置内均可「添加我的声纹」：拖入 WAV + 逐字转写 |
| 设置 | 左下 ⚙ 弹窗，左侧分栏：模型参数 / 声音管理 / 数据管理 / 外观 |
| 帮助 | 左下 ? 弹窗，左侧文档目录 + 右侧正文，内容来自 `docs/`（经 `/api/help` 渲染） |

### 3.3 视觉与交互细节

- 白底、近黑文字、细灰边框、圆角 12px、悬停浅灰，与 ChatGPT 一致；发送按钮为黑色圆形纸飞机图标。
- 图标全部为内联 SVG（20px，线条风格），除标题外几乎无静态文字；不常用功能用悬浮提示（tooltip）。
- 状态可视化：排队 = 灰点、生成中 = 呼吸动画点、完成 = 绿勾、失败 = 红色感叹 + 重试。
- 音频卡片：自绘播放按钮 + 细进度条 + 时间（原生 audio 元素藏后台，JS 控制），支持 24k/32k 自动适配。
- 生成中可继续提交新任务，任务排队，状态实时刷新（SSE 推送 + 轮询兜底）。
- 声音管理：内置音色（只读，标「内置」）与个人上传（wav + 逐字转写，可试听/改名/删除）。
- 界面语言：中文；文档按任务组织，操作说明与故障排查分开，避免互相重复。

### 3.4 当前 UI 设计系统（时间轴工作台）

视觉目标：现代、克制、精致，信息层级清楚；不使用渐变/插图/过量卡片，所有组件共用一套 token。实现仍为零依赖的原生 HTML/CSS/JS。

**Design tokens（`frontend/css/app.css` 顶部）**

| 类别 | 值 |
|---|---|
| 颜色 | `--bg #fff` / `--panel #f7f7f8` / `--canvas #fbfbfc` / `--text #18181b` / `--muted #71717a`；语义色 danger/warning/ok 及其浅底；音频块使用低饱和蓝 |
| 圆角 | `--radius-xs 6` / `sm 8` / `10` / `lg 14` / `xl 18` |
| 阴影 | `--shadow-xs/sm/md/lg`，仅用于浮层、卡片和主按钮 |
| 字体 | 系统字体栈；字号 11/12/13/14/15/16/17；数字使用 tabular-nums |
| 间距 | `--space-1..6` = 4/8/12/16/20/24px，核心布局与浮层使用 |
| 焦点 | 统一 `:focus-visible` 外框；输入框 3px 柔光圈 |
| 动效 | 0.16s `cubic-bezier(.2,.7,.3,1)`；支持 `prefers-reduced-motion` |

**组件规则**

- 按钮：`.btn`（次要）、`.btn.primary`（主操作）、`.btn.danger`（危险/删除）、`.btn.small`；统一 30/34px 高度、禁用态、`confirm` 二次确认态。
- 表单：`.field` 标签 112px + 36px 输入；文本域标签顶部对齐；密码框与文本框同宽；`.mini-select`、`.chip`、`.mode-btn` 统一视觉。
- 浮层：`.modal-panel` 统一 540/800/420 宽度、标题/正文/页脚三段、遮罩 2px 模糊；`.popover`/`.tooltip`/`.toast` 共用深色浮层样式。
- 时间轴：按声音分列（静音、每个 `voice_id`、导入音频各一列），默认等宽并按可用宽度自适应；拖动列头右缘可调整相邻两列宽度，双击列宽手柄恢复自动等宽，宽度按项目保存在浏览器；列多时横向滚动。默认缩放 80 px/s，保证正常文字块至少清晰显示一行；剧情项目列头优先显示角色名，悬停显示声音名；列内卡片白底细边框、数字序号、kind 图标与状态点；静音斜纹、音频浅蓝、失败浅红；只有静音块显示底部拖拽手柄；高度不足的块保留单行标题，极小块改为序号 + 单行标题的紧凑行布局。
- 导航：项目列表当前项白底细边框；`最近项目` 带计数；窄屏变抽屉并提供关闭按钮。
- 顶栏：项目标题可编辑；`生成全部 / 合成成品` 根据项目、待生成状态和渲染状态自动禁用并更新 tooltip。

**状态与可访问性**

- Hover / focus-visible / active / disabled / 二次确认 / 加载中均有明确反馈；危险操作（退出、删除项目、删除片段）需要确认。
- 模态框：打开聚焦首个字段；Tab 焦点陷阱；Esc 关闭；关闭后焦点回到触发按钮（窄屏回到菜单按钮）。设置页签使用 `role=tablist/tab/tabpanel` 与方向键切换。
- 说明性 `!` 图标可键盘聚焦，焦点时显示 tooltip；toast 使用 `aria-live=polite`；图标按钮均有 `aria-label`。
- 时间轴块、项目列表可键盘聚焦；Enter/Space 选择；空格播放/暂停、方向键步进、Home/End 跳首尾、红线可拖拽擦洗。
- 空状态：无项目、无时间轴块、搜索无结果都有明确引导；无项目时顶栏操作禁用，底部输入仍可直接创建项目。

**响应式**

- `>1200px` 完整侧栏与单行检查器；`900–1200px` 检查器换行、时间轴优先；`≤900px` 侧栏变抽屉、顶栏出现菜单按钮；`≤680px` 表单标签上下排列、设置页签横向、分镜角色卡两列、渲染栏和顶栏自动换行。390px 宽度下页面本身无横向滚动；时间轴多轨区域在列数超出时独立横向滚动。

**关键文件**

`frontend/index.html`（语义结构/图标）、`frontend/css/app.css`（tokens + 组件）、`frontend/js/app.js`（历史、设置、模态与焦点）、`frontend/js/timeline.js`（时间轴、擦洗、检查器、渲染栏）、`frontend/js/story.js`（分镜预览）、`frontend/js/voiceprint.js`（声纹）。

## 4. 后端设计（5302）

FastAPI + uvicorn，独立 venv（`backend\.venv`，Python 3.10+ 创建），依赖仅 `fastapi`、`uvicorn`（测试用 `pytest`）。数据库用标准库 sqlite3，不引入 ORM。前端由同一进程用 Starlette `StaticFiles` 托管在 `/`，浏览器只访问 5302 一个源。

### 4.1 API 一览（前缀 /api）

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | /health | 后端 + 两个引擎状态 + GPU 信息 |
| GET | /models | 可用模型、参数说明、默认值 |
| GET | /sessions?q= | 历史列表（搜索、置顶优先） |
| POST | /sessions | 新建会话 |
| PATCH | /sessions/{id} | 改名 / 置顶 |
| DELETE | /sessions/{id} | 删除会话（级联任务与音频） |
| GET | /sessions/{id}/tasks | 会话内任务列表 |
| POST | /sessions/{id}/tasks | 提交合成（入队） |
| GET | /tasks/{id} | 任务详情与状态 |
| POST | /tasks/{id}/regenerate | 重新生成（同参数重跑） |
| DELETE | /tasks/{id} | 删除任务及其音频 |
| GET | /audio/{id} | 下载 / 流式播放 |
| GET | /voices | 声音列表 |
| POST | /voices | 上传参考声音（wav + 转写，3–30 秒校验） |
| PATCH | /voices/{id} | 改名 |
| DELETE | /voices/{id} | 删除声音 |
| GET | /voices/{id}/file | 试听原声 |
| GET/PUT | /settings | 偏好设置（默认模型/声音/参数/外观） |
| POST | /backup | 手动立即备份数据库 |
| GET | /backup/zip | 导出数据压缩包（库 + 音频 + 声音） |
| GET | /help/{page} | 帮助文档（docs 下 md） |
| GET | /events | SSE 任务状态流 |
| POST | /shutdown | 优雅停机（先停 worker 再退出） |

### 4.2 调度与 SSE

- 全局 GPU 并发 = 1（RTX 4060 Laptop 8G，两引擎共用一块卡，排队执行，先到先得）。
- 任务状态机：`queued → running → done | failed`，每步落库。
- 任务状态变化经 SSE 广播（事件：任务排队/开始/完成/失败），前端断线自动降级为 1 秒轮询。

### 4.3 安全

- 端口只监听 127.0.0.1；前端与 API 同源（5302），不启用 CORS。
- 上传校验：仅 wav、大小上限、时长 3–30 秒、转写非空。

## 5. 引擎 worker 设计

### 5.1 协议（stdio，JSON 每行一条）

```
请求: {"id": 1, "op": "ping" | "synthesize" | "unload" | "shutdown", "params": {...}}
响应: {"id": 1, "ok": true, "result": {...}} 或 {"id": 1, "ok": false, "error": "..."}
```

`synthesize` 参数（GPT）：text、text_lang、ref_audio、prompt_text、prompt_lang、top_k、top_p、temperature、seed、repetition_penalty；返回 `{output_path, sample_rate, duration}`（32000 Hz）。
`synthesize` 参数（Qwen Base）：text、language（Auto/中文/英文/日文/韩文/德文/法文/俄文/葡萄牙文/西班牙文/意大利文）、voice（参考 wav + 转写）、max_new_tokens；返回 `{output_path, sample_rate, duration}`（24000 Hz）。另有 `custom_voice`（speaker/instruct）和 `voice_design`（instruct）两个 op，只用于声纹页生成参考音。

### 5.2 生命周期

- 首次提交任务时按需启动对应 worker（GPT 加载约半分钟内；Qwen 1.7B 首次加载和角色切换通常需要几十秒），完成后保持常驻；
- 空闲 30 分钟自动卸载释放显存，下次按需再启动；
- 崩溃自动重启一次，仍失败则任务置为 failed 并给出错误；后端退出时下发 shutdown。

### 5.3 代码复用

- `worker_gpt.py`：沿用已验证的引擎配置（v2 预训练权重、libritts 参考、i18n 兼容补丁），模型目录只读，工作缓存写入 `.runtime/`。
- `worker_qwen.py`：三个 1.7B 角色共用一个 worker。Base 负责时间轴克隆合成；CustomVoice / VoiceDesign 只在声纹页生成参考音。切换角色时先释放旧模型和 voice prompt，再加载目标模型，避免 8GB 显存同时驻留两个 1.7B。

## 6. 数据设计

### 6.1 存储位置

顶层三段式：`project\`（程序）/ `data\`（数据）/ `model\`（模型）。数据在程序之外，程序目录可整体替换而不丢数据。

```
D:\AudioStudio\data\        ← 唯一数据源，清理脚本永不触碰
├── studio.db               ← SQLite（WAL 模式）
├── audio\{task_id}.wav     ← 生成音频（文件名=任务ID，改名不搬家）
├── voices\{voice_id}.wav   ← 参考声音（示例音色 + 用户声纹）
├── samples\                ← 模型/语言示例试听音频（启动时从 assets 播种）
├── backups\                ← 自动 + 手动数据库备份，保留最近 30 份
└── exports\                ← 一键导出的数据压缩包
```

### 6.2 表结构

| 表 | 字段 |
|---|---|
| sessions | id, title, model, pinned, created_at, updated_at |
| tasks | id, session_id→sessions, model, text, language, voice_id→voices, params(JSON), status, error, created_at, started_at, finished_at |
| audios | id, task_id→tasks, file, duration, sample_rate, created_at |
| voices | id, name, kind(builtin/personal), model, audio_path, transcript, created_at |
| settings | key, value, updated_at |

外键开级联删除；删除会话 → 任务 → 音频与文件一并清理。

### 6.3 备份与恢复

- 后端启动时若当天无备份 → 自动备份 `backups\studio-YYYYMMDD.db`；
- 设置弹窗可手动备份、一键导出 zip（库 + 全部音频 + 声音）；
- 恢复方法写入帮助文档：用备份文件覆盖 `studio.db` 即可（音频文件未删的情况下完整恢复）。

## 7. 目录结构

```
D:\AudioStudio\               # 三段式：程序 / 数据 / 模型
├── data\                     # ★ 唯一数据源（见 6.1）
├── model\                    # 两套模型部署（只读）+ 各自界面入口 + .runtime 备份日志
└── project\             # 本程序
    ├── DESIGN.md / README.md
    ├── AudioStudio.exe               # 桌面程序（launcher\ 打包产物）
    ├── assets\builtin\               # 内置参考音频与选项示例（随产品）
    ├── start_all.cmd / start_mock.cmd / stop_all.cmd
    ├── backend\
    │   ├── .venv\                    # 后端环境（fastapi, uvicorn）
    │   ├── app\
    │   │   ├── main.py               # FastAPI 入口 + /shutdown
    │   │   ├── config.py             # 路径、端口、引擎与默认参数
    │   │   ├── db.py                 # SQLite、WAL、备份
    │   │   ├── scheduler.py          # 任务队列 + SSE
    │   │   ├── engines.py            # worker 进程管理
    │   │   ├── audio_io.py / compose.py
    │   │   ├── story.py / story_spec.py
    │   │   ├── llm_client.py / llm_config.py
    │   │   ├── routes\               # REST API 路由
    │   │   └── workers\              # worker_gpt.py / worker_qwen.py
    │   ├── requirements.txt
    │   └── run_backend.cmd           # 端口 5302
    ├── frontend\                     # 由后端 StaticFiles 同源托管（无构建）
    │   ├── index.html
    │   ├── css\app.css
    │   └── js\api.js / app.js / md.js / story.js / timeline.js / voiceprint.js
    ├── docs\                         # 帮助文档源（后端 /api/help 提供）
    │   └── images\                   # README 截图与架构图
    ├── examples\                     # 示例剧情与分镜说明
    ├── launcher\                     # 桌面启动器源码、图标、构建脚本
    ├── scripts\clean.cmd             # 清理测试/构建/缓存残留
    ├── tests\                        # ★ 统一测试（唯一测试入口）
    │   ├── run_tests.cmd
    │   ├── conftest.py / test_*.py
    │   └── artifacts\                # 测试产物（自动清理）
    └── .runtime\                     # 引擎工作缓存、日志、临时任务
```

## 8. 端口与启停

- 单一服务 5302（uvicorn），同时托管静态前端与 /api，只监听 127.0.0.1；不再维护独立前端服务。
- `start_all.cmd`：启动后端 → 等待 /health 通过 → 打开浏览器 http://127.0.0.1:5302。
- `stop_all.cmd`：请求 /shutdown 优雅停后端（连带停 worker），再按端口兜底清理。
- 测试用独立端口 6302，避免与正式服务冲突。

## 9. 测试方案

全部集中在 `tests\`，禁止在其他目录放测试文件；产物统一进 `tests\artifacts\` 并在运行后清理。

| 层 | 内容 | 是否用 GPU |
|---|---|---|
| test_db.py | 建表、CRUD、级联删除、备份与恢复 | 否 |
| test_api.py | 全部 REST 接口（临时库 + 假引擎注入，返回固定音频） | 否 |
| test_segments.py | 文字、静音、导入音频、排序和成品合成 | 否 |
| test_story.py | 分镜校验、旁白/停顿与剧情应用 | 否（mock LLM） |
| test_voiceprint.py | 声音上传、Qwen 生成参考音、试听与测试 | 否 |
| test_engines.py | 两个真实引擎各合成一条（慢测试，单独开关） | 是 |
| test_e2e.py | 测试端口起真实前后端，健康检查 + 提交一次真实合成 | 是（可选） |

- 后端支持 `STUDIO_ENGINE_MOCK=1` 环境变量注入假引擎，让接口测试秒级完成；
- `run_tests.cmd` 默认跑无 GPU 测试，`--slow` 跑含 GPU 的真实合成冒烟。

## 10. 清理与防臃肿约定

- 旧工作区与其备份已按用户要求彻底删除；历史验证由 `tests\` 承接。
- 两个模型目录与 `D:\AudioStudio\.runtime` 保持只读，不动权重、训练记录、环境。
- 根目录不留临时脚本；维护脚本集中到 `scripts\`，运行缓存只进 `.runtime\`，生成数据只进 `data\`。
- 提供 `.gitignore`（防误提交 venv/缓存/数据）；`scripts\clean.cmd` 可重复清理测试产物、构建残留和 Python 缓存。
- 前端与 API 同源托管，不再保留旧的独立前端服务端口和 CORS 配置。

## 11. 实施阶段

1. **P1 骨架**：目录 + venv + config + 数据库/备份 + 全部 REST API（假引擎）+ 启动脚本；
2. **P2 引擎**：两个 worker + 进程管理 + 调度 + SSE + 真实 GPU 冒烟；
3. **P3 前端**：完整界面（侧栏/消息流/输入区/设置/帮助/声音管理）；
4. **P4 收尾**：tests 全套 + 文档 + start_all/stop_all + 旧散件清理 + 总体验证。

## 11b. 桌面 EXE 包装（AudioStudio.exe）

- 单文件 exe（PyInstaller，约 13MB，不打包模型），放 `project\AudioStudio.exe`，双击即用。
- 启动流程：选定端口（默认 5302；被占用则用系统分配的空闲端口，不杀其他进程）→ 拉起后端（同时托管前端与 API）→ 健康检查 → 用系统默认浏览器打开实际地址。不依赖 WebView2。
- `desktop.lock` 保证单实例：重复双击只会再打开已有地址，不会起第二个后端。
- 退出：页面左下电源按钮 POST /shutdown 停后端，启动器检测到后退出；或运行 `stop_all.cmd`（会读取 `.runtime\desktop-runtime.json` 里的实际地址）。
- 后端输出写入 `.runtime\logs\backend.log`，启动器事件写入 `.runtime\launcher.log`；退出时按进程树清理（taskkill /T），避免 conda venv 的双层 python 残留。
- 构建脚本与图标放 `launcher\`，重建命令 `launcher\build_exe.cmd`。

## 12. 时间轴与成品合成（音频加工厂）

一个项目（现有 `sessions`）= 一条时间轴，由有序段落组成，最终合成一个完整音频。

### 12.1 段落模型

| kind | 关键字段 | 说明 |
|---|---|---|
| `tts` | text, model, voice_id, language, params, speed, status, audio_file | 文字生成段，复用现有 GPU 任务队列 |
| `silence` | duration_ms | 显式静音段，可手动输入毫秒 |
| `audio` | source_file, trim_start, trim_end | 导入音频（wav/mp3/m4a/flac/ogg/aac/wma） |

- 新表：`segments`、`uploads`、`renders`；`tasks` 增加 `segment_id` / `segment_revision`，防止旧任务覆盖用户刚改过的段落。
- 文字段编辑后 `status=empty`、`revision+1`；`synthesize-all` 只补缺失/失败的段；排序用整数 `position`。
- **重启续跑**：启动时把上次 `queued/running` 的任务重新入队（running 任务重跑安全，音频在结束时才写）；段落已删除/已修改的旧任务直接取消，不浪费 GPU。
- 未生成完的文字段不参与试听（前端明确提示并阻止“全静音”播放），也不允许合成成品。

### 12.2 时间轴 API

| 方法 | 路径 | 用途 |
|---|---|---|
| GET | `/sessions/{id}/segments` | 段落列表 |
| POST | `/sessions/{id}/segments` | 添加文字段（自动排队）或静音段 |
| POST | `/sessions/{id}/segments/upload` | 导入音频素材 |
| PATCH/DELETE | `/segments/{id}` | 改文本/静音时长/裁剪；删除 |
| PUT | `/sessions/{id}/segments/order` | 拖拽排序 |
| POST | `/segments/{id}/synthesize` | 单段重新生成 |
| POST | `/sessions/{id}/synthesize-all` | 补生成缺失/失败段 |
| POST | `/sessions/{id}/render` | 合成成品 |
| GET | `/renders/{id}`、`/renders/{id}/file` | 进度与试听/下载 |

SSE 新增 `segment` 与 `render` 事件。

### 12.3 合成管线（ffmpeg）

统一采样率（默认 32 kHz，可选 44.1/48 kHz）、单声道、PCM16：

1. 静音段 `anullsrc`；导入段按 `trim_start/trim_end` 截取；文字段转码；
2. concat demuxer 拼接（同格式、可扩展）；
3. 可选 `loudnorm=I=-16:TP=-1.5:LRA=11` 统一响度；
4. 输出 WAV（PCM16）或 MP3（libmp3lame），写入 `data/exports/render_<id>.*`；
5. 临时文件在 `.runtime/render/<id>/`，完成后清理；失败提示具体段号。

### 12.4 前端形态（P2）

纵向时间轴为主：时间尺在左侧向下增长，块高随时长；轨道按内容分列，静音、每个声音、导入音频各一列，默认等宽、可拖动调整、列多时横向滚动；纵向拖拽重排，拖静音块下边缘或手输秒数改时长；播放头为横向红线，可从任意位置开始试听（无需先合成），导入音频可在检查器裁剪试听；选中块在属性面板改文本/声音/语言/语速；顶部「生成全部 / 合成成品」，成品卡片可播放与下载。工具栏固定在时间轴上方：播放、时间、定位、WAV/MP3、采样率、响度统一、缩放。播放头交互参考主流剪辑软件：点击或拖动左侧时间尺、空白轨道、红线左侧圆点均可擦洗定位，拖动时显示 `m:ss.d` 时间提示；空格播放/暂停，↑/↓ 或 ←/→ 步进 0.5 秒（Shift 5 秒），Home/End 跳首尾；播放中拖动会暂停，松手后从新位置继续。当前段落仍按全局顺序累加时间，静音不会与其他列重叠；跨列语音重叠需要绝对开始时间与混音模型，尚未启用。

- **播放不自动跟随滚动**：播放过程中不修改任何滚动位置，避免与用户拖动/滚动打架、红线跳变；开始播放时一次性定位到播放头，之后可随时点工具栏「定位」按钮或手动滚动。播放头用 `transform` 更新，时间文本每秒更新，减少每帧布局。
- **长说明用悬停提示**：声纹录入、剧情角色、AI 接口等标题旁的「!」图标悬停显示说明，标题区保持简洁。

### 12.5 剧情模式（AI 分镜）

模式在**新建项目**时选择：`普通` 直接进入空时间轴；`剧情` 先导入/粘贴剧情文本，由 AI 生成分镜并应用，应用后项目回到 `normal` 模式继续编辑，同时保留 `story_text / story_spec`，顶部出现「重新生成分镜」。剧情的模式标记只用于生成阶段，日常编辑始终是普通时间轴。

- **标准分镜 JSON**：`{title, characters:[{name, model, voice_id, language, speed}], blocks:[{type:"speech", speaker, text} | {type:"silence", duration_ms}]}`。AI 只决定相对顺序、角色、模型/声音/语言和静音时长；语音实际时长由 TTS 决定。
- **显式停顿**：剧本里的 `[静音 1.2s]`、`[等待 1.8s]`、`【停顿 2 秒】` 等由正则提取并做多重集校验；分镜缺少对应静音即报错并让 AI 修复。`【场景】`、`【环境音】` 等舞台说明不生成 speech。只有未标注的停顿才遵循“少量”原则。
- **两种分镜版本**（`sessions.story_style`，可重新生成切换）：
  - `narration` 有旁白：场景/环境/动作/舞台说明转写为名为「旁白」的角色，与主要角色使用不同声音；
  - `dialogue` 无旁白·情感停顿：只保留角色对白，舞台说明只作为理解情绪的上下文；提示词要求 AI 按疑问/迟疑、指责/震惊、道歉/转折、场景切换等情绪在相邻对白之间设计 200–2000ms 的停顿，不要求少静音、允许静音数接近或超过语音块，但禁止机械逐句插入和连续静音块。
  - 两种模式都必须保留剧本显式停顿；本地校验会检查缺失并让 AI 修复，可选 AI 复核也会按当前模式检查旁白覆盖或停顿自然度。
- **角色可编辑**：分镜预览里的角色行可改模型/声音/语言/语速；应用后时间轴检查器同样支持切换模型（后端重建参数、段落标记过期）。
- **AI 接口**：OpenAI 兼容 `/chat/completions`（默认 DeepSeek `https://api.deepseek.com` / `deepseek-flash`）。API Key 用 Windows 当前用户 DPAPI 加密存 `data/llm-config.json`，只返回 `has_key`，不回显；支持从其他项目的 `model-config.json` 导入。
- **生成管线**：prompt 注入可用模型/声音目录与规则 → 模型输出 JSON → 本地校验（voice_id 存在且模型匹配、语言受支持、文本/语言一致、静音 10ms–10min、块数/长度上限）→ 失败时一次修复调用 → 可选 AI 复核（检查遗漏/编造，返回修正后的分镜）→ 预览。
- **模型与静音偏好**：默认优先使用 GPT-SoVITS（支持中/英/日）及其声音；目录中标注每个声音的 `reference_language`，中文对白没有合适中文 GPT 参考音时可改用 Qwen 中文声音以获得更自然音质。静音只用于场景切换/首尾（未标注时 0–3 个），剧本明确标注的停顿必须保留；静音块数量接近或超过语音块且剧本无显式标注时给出提醒并交给 AI 复核修正。
- **音质提示**：GPT 内置声音多为英文参考，中文跨语种可能带口音/噪声；界面显示参考音语言，并提供模型/声音切换；合成时给每段加 5ms 淡入淡出，避免块边界爆音。
- **应用**：把校验通过的分镜按顺序写成 `segments`（文字段入 GPU 队列，静音段直接完成），可选择替换当前时间轴；预览里可下载分镜 JSON。
- **安全**：只有点击「AI 生成分镜」时剧情文本才发送到用户配置的接口；接口地址必须是 HTTPS（或本机 localhost HTTP）；密钥不写日志、不返回前端。

### 12.6 声纹录入与测试

- 左侧「声纹录入与测试」：麦克风录音（MediaRecorder，3–30 秒）或上传 WAV/MP3/M4A/OGG/WEBM/FLAC；填写名称、模型和逐字转写。
- 新增「生成参考音色」：Qwen CustomVoice 提供 9 个预设音色和可选风格指令；VoiceDesign 用文字描述创造声音。试听音频通过 `POST /voices/qwen/preview` 生成，试听满意后以普通声纹上传保存，再由 Base 克隆。
- 上传接口用 ffprobe 校验时长，再用 ffmpeg 统一转成单声道 PCM16 WAV；保留原来的 3–30 秒、20MB 限制。
- 测试接口 `POST /voices/{id}/test`：用该声音构造正常合成参数，直接生成一条测试音频返回；与任务队列共用 `SYNTH_LOCK`，避免两个模型同时占 GPU。
- 内置声音调整：Jensen/Queen 已彻底删除；Qwen 中文示例从种子配置移除并列入 `HIDDEN_VOICE_NAMES`，所有选择器和剧情目录都会过滤，但旧段落仍可播放、重新生成仍能解析该声音。
- 部分试听：时间轴播放只播放已完成的文字段，未生成的直接跳过并提示；只有全部语音都未生成时才阻止播放。

## 13. 与现有目录的关系

| 目录 | 新定位 |
|---|---|
| project | 日常合成产品（新任务都在这里；内置参考音频随产品放在 `assets\builtin\`） |
| GPT-SoVITS-… / Qwen3-TTS | 模型与运行环境，只读 |
| model.runtime | 部署期日志与缓存骨架 |
