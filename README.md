# Audio Studio · 本地语音工作室

<p align="center">
  <img src="docs/images/timeline.png" alt="Audio Studio 时间轴工作台" width="100%">
  <br>
  <sub>时间轴工作台：按角色/声音分列，静音独占一列，最后拼成一条完整成品 · 截图使用 mock 引擎与示例数据</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-local%20API-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/local--first-18181b" alt="Local first">
  <img src="https://img.shields.io/badge/tests-mock%20suite-16a34a" alt="Tests">
</p>

**把文字、导入音频和静音块排成一条时间轴，最后合成完整 WAV / MP3。**

Audio Studio 是一个面向 Windows 的本地语音加工台，接入 GPT-SoVITS v2 与 Qwen3-TTS 两个 TTS 引擎。普通模式手动搭建时间轴；剧情模式让 AI 把整段剧情拆成角色、声音、语言和静音时长的分镜，预览确认后进入普通时间轴继续修改。

项目按 **程序 / 数据 / 模型** 分离设计：代码可以整体替换，用户数据独立保存，模型目录只读。语音合成、音频处理和数据存储都在本机完成；只有剧情模式会把剧情文本发送到你配置的 OpenAI 兼容接口，API Key 使用 Windows 当前用户 DPAPI 加密保存在本机。

> 本仓库不包含模型权重、用户数据或 API Key。首次使用需要准备 Python 后端环境和对应的 TTS 模型部署；如果只想体验界面，可以直接使用内置的 mock 模式。

## 功能

| 能力 | 说明 |
|---|---|
| **时间轴** | 文字 / 静音 / 导入音频按纵向时间轴排列，并按角色/声音分列，默认等宽；列宽可拖动调整、双击恢复，列多时横向滚动；拖动排序，静音块可直接拖拽改时长，导入音频可裁剪试听 |
| **双 TTS 引擎** | GPT-SoVITS v2（中/英/日）与 Qwen3-TTS 1.7B（10 种语言）；各自使用模型自带 Python，常驻进程、按需加载 |
| **剧情模式** | 输入小说 / 剧本，AI 输出标准分镜 JSON；支持「有旁白」与「无旁白 · 情感停顿」两种风格，并保留剧本里的显式静音标注 |
| **声音控制** | 每个角色可选择模型、声音、语言、语速；支持中文 GPT 参考音提示与 Qwen 声音切换 |
| **声纹** | 左侧「声纹录入与测试」：可录音/上传参考音，也可用 Qwen 1.7B 的 9 个预设音色或文字描述生成参考音；保存后用 Base 克隆，立即试听和测试合成 |
| **成品输出** | WAV / MP3、32 / 44.1 / 48 kHz、可选响度统一；成品可直接试听和下载 |
| **本机优先** | 数据库、音频、声音和备份都在本机 `data\`；模型目录只读；不引入前端构建和 node_modules |

## 界面预览

<p align="center">
  <img src="docs/images/story-preview.png" alt="剧情模式分镜预览" width="92%">
  <br>
  <sub>剧情模式：AI 生成角色 / 声音 / 语言 / 静音分镜，可逐角色调整后应用到时间轴</sub>
</p>

<p align="center">
  <img src="docs/images/mobile.png" alt="窄屏项目抽屉" width="270">
  <br>
  <sub>窄屏时侧栏收进抽屉，编辑区保持全宽；时间轴按声音列横向查看</sub>
</p>

## 运行要求

| 项目 | 要求 |
|---|---|
| 系统 | Windows 10 / 11 64-bit |
| Python | 3.10+，用于后端和桌面启动器；两个模型仍使用各自部署里的 Python |
| 模型 | GPT-SoVITS v2 与 Qwen3-TTS 1.7B（Base / CustomVoice / VoiceDesign）的本地部署，需自行准备，仓库不提供权重 |
| GPU | Qwen worker 需要 NVIDIA CUDA；1.7B 在 8GB 显存上属于临界，建议 12GB 以上；GPT 可以用 CPU，但会明显更慢 |
| ffmpeg | 成品合成需要 ffmpeg / ffprobe；优先使用 GPT 部署目录里的版本，也可以放到 PATH 或用环境变量指定 |
| 可选 | 剧情模式需要一个 OpenAI 兼容接口（如 DeepSeek）；不配置也能使用普通时间轴 |
| 前端 | 原生 HTML/CSS/JS，不需要 Node.js 或前端构建 |

## 快速开始

### 1. 获取代码，准备一个工作区

Audio Studio 默认从代码仓库的**上一级目录**读取 `data\` 和 `model\`，这样升级或替换程序时不会丢数据。推荐的通用布局：

```text
AudioStudio-workspace\
├── AudioStudio\       ← Git 仓库
├── data\              ← 首次启动自动创建
└── model\             ← 自行准备两个模型部署
```

```bat
mkdir AudioStudio-workspace
cd AudioStudio-workspace
git clone https://github.com/CXY-Olaf/AudioStudio.git AudioStudio
cd AudioStudio
```

如果希望把数据和模型放到其他位置，可以直接设置环境变量（见下方「自定义路径」）。

### 2. 创建后端环境

```bat
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

这个虚拟环境只运行 FastAPI 后端和启动器；TTS 推理会分别调用两个模型部署自带的 Python，不能共用一个环境。

### 3. 准备 TTS 模型

Audio Studio 不下载、也不再分发模型权重。使用 GPT-SoVITS v2 和 Qwen3-TTS 1.7B 的官方发布，并把部署整理成程序默认期望的目录：

```text
model\
├── GPT-SoVITS-v3lora-20250228\
│   ├── runtime\python.exe
│   ├── ffmpeg.exe
│   ├── ffprobe.exe
│   ├── GPT_SoVITS\pretrained_models\...
│   └── tools\i18n\...
└── Qwen3-TTS\
    ├── runtime\Scripts\python.exe
    └── models\
        ├── Qwen3-TTS-12Hz-1.7B-Base\
        ├── Qwen3-TTS-12Hz-1.7B-CustomVoice\
        └── Qwen3-TTS-12Hz-1.7B-VoiceDesign\
```

其中 **Base** 负责时间轴合成，**CustomVoice** 和 **VoiceDesign** 只在「声纹录入与测试」里用来生成参考音。

```bat
huggingface-cli download Qwen/Qwen3-TTS-12Hz-1.7B-Base ^
  --local-dir model\Qwen3-TTS\models\Qwen3-TTS-12Hz-1.7B-Base
huggingface-cli download Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice ^
  --local-dir model\Qwen3-TTS\models\Qwen3-TTS-12Hz-1.7B-CustomVoice
huggingface-cli download Qwen/Qwen3-TTS-12Hz-1.7B-VoiceDesign ^
  --local-dir model\Qwen3-TTS\models\Qwen3-TTS-12Hz-1.7B-VoiceDesign
```

说明：

- 这是本项目约定的部署布局，不一定与上游压缩包解压后的结构完全一致；需要把对应部署整理到这些目录，或建立目录映射。
- 如果模型放在别处，把 `STUDIO_MODEL_ROOT` 指向一个包含上述两个子目录的根目录即可。
- GPT 目录里的 `runtime\python.exe`、`ffmpeg.exe`、`ffprobe.exe` 和预训练权重都需要齐全；Qwen 目录需要 `runtime\Scripts\python.exe` 和三个 `Qwen3-TTS-12Hz-1.7B-*` 模型目录。
- 模型加载在首次生成时进行（通常几十秒；Qwen 1.7B 在 8GB 显存上可能更久），之后常驻显存；空闲 30 分钟自动卸载。
- 模型目录只读；权重和第三方代码的使用请遵循各自上游许可。

### 4. 启动

| 方式 | 说明 |
|---|---|
| `start_all.cmd` | 启动后端（默认 5302），等待健康检查后用默认浏览器打开 |
| `AudioStudio.exe` | 仓库附带的预构建启动器；5302 被占用时自动换空闲端口 |
| 停止 | 界面左下电源按钮，或 `stop_all.cmd` |

> `AudioStudio.exe` 只是启动器，不是免安装单文件版：它仍然需要同仓库的 `backend\.venv`、`frontend\` 以及外部的 `model\` / `data\`。首次使用请先完成上面三步。

### 没有模型？用 mock 模式体验完整界面

如果只是想看界面、开发前端或验证流程，可以不准备任何模型（仍需先完成第 2 步的后端环境）：

```bat
start_mock.cmd
```

或手动启动后端：

```bat
set STUDIO_ENGINE_MOCK=1
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 5302
```

然后打开 http://127.0.0.1:5302。mock 引擎会用短音调代替真实语音，时间轴、静音、导入音频、成品合成和分镜预览都可以完整操作，不需要 GPU、模型权重或 API Key。数据仍会保存到默认的 `data\` 目录。

### 构建 Windows 启动器

```bat
launcher\build_exe.cmd
```

脚本会创建 `launcher\.venv`、安装 PyInstaller / Pillow，并把生成的 exe 复制到仓库根目录。默认使用 PATH 中的 `python`；也可以设置 `AUDIOSTUDIO_PYTHON` 指向具体的 python.exe。

### 自定义路径

以下环境变量都是可选的，可以在用户/系统环境变量中设置，或在启动前于同一个 cmd 窗口里设置：

| 变量 | 作用 |
|---|---|
| `STUDIO_DATA_DIR` | 用户数据目录（SQLite、音频、声音、备份、导出） |
| `STUDIO_MODEL_ROOT` | 模型根目录，下面应包含 `GPT-SoVITS-v3lora-20250228\` 和 `Qwen3-TTS\` |
| `STUDIO_RUNTIME_DIR` | 缓存、临时文件和日志目录，默认是仓库内的 `.runtime\` |
| `STUDIO_FFMPEG` / `STUDIO_FFPROBE` | ffmpeg / ffprobe 可执行文件路径；未设置时依次查找 GPT 目录和 PATH |
| `STUDIO_QWEN_MODEL_DIR` / `STUDIO_QWEN_CUSTOM_MODEL_DIR` / `STUDIO_QWEN_DESIGN_MODEL_DIR` | 分别覆盖 Base / CustomVoice / VoiceDesign 的模型目录 |
| `STUDIO_ENGINE_MOCK` | 设为 `1` 时使用 mock 引擎，不加载真实模型 |

## 示例

- [`examples/story-example.txt`](examples/story-example.txt)：可直接粘贴到剧情模式的雨夜短场景，包含 `[静音 1.2s]`、`[等待 1.8s]` 显式停顿。
- [`examples/README.md`](examples/README.md)：两种分镜风格的说明、标准分镜 JSON 结构和使用步骤。

<details>
<summary>展开示例剧情</summary>

```text
【场景：雨夜 · 旧车站】
【环境音：雨声，远处末班车的提示音】

林夏：（望着站牌）末班车……还是错过了。
[静音 1.2s]

母亲：回来吧，锅里还热着汤。
林夏：妈，我……还没想好怎么面对你。
[等待 1.8s]

旁白：雨声盖住了后半句话。她把伞留在站台，转身走进夜色。
```

有旁白版会把场景、环境音和动作说明交给「旁白」朗读；无旁白版只保留对白，由 AI 根据情绪在对话之间设计停顿，并保留所有显式停顿。

</details>

## 架构

<p align="center">
  <img src="docs/images/architecture.svg" alt="Audio Studio 架构：浏览器 UI、FastAPI、SQLite、任务调度器、两个 TTS worker 与 ffmpeg" width="100%">
</p>

- 前端是零构建的原生 HTML/CSS/JS，由 FastAPI 在同一端口托管，页面与 API 同源。
- 两个模型环境互不兼容，因此用常驻子进程 + stdio JSON 协议隔离；模型空闲 30 分钟自动卸载。
- 时间轴每次修改都带 revision；后台生成任务按 revision 保护，重启后会自动恢复未完成队列。

<details>
<summary>项目结构</summary>

```text
AudioStudio/                ← 本仓库
├── backend/app/            FastAPI 路由、SQLite、调度器、合成与 TTS worker
├── frontend/               原生 HTML / CSS / JS（由后端同源托管）
├── launcher/               桌面启动器源码、图标与 PyInstaller 构建脚本
├── assets/builtin/         内置参考音与选项示例音频
├── docs/                   界面内帮助文档
├── docs/images/            README 截图
├── examples/               示例剧情与分镜格式说明
├── tests/                  mock 引擎 API / 合成 / 剧情 / 声纹测试
├── scripts/                维护脚本（测试/构建缓存清理）
├── start_all.cmd           启动后端并打开浏览器
├── start_mock.cmd          用 mock 引擎启动，不需要模型
├── stop_all.cmd            停止服务与残留端口进程
└── AudioStudio.exe         预构建的 Windows 启动器

../data/                    默认用户数据（不在仓库内）
../model/                   默认模型部署（不在仓库内）
```

</details>

## 数据与隐私

- 默认用户数据位于工作区的 `data\`，包含 SQLite、生成音频、声音参考、备份和导出；仓库不提交该目录。
- API Key 使用 Windows 当前用户 DPAPI 加密保存在本机，不会回显、不会进入 Git。
- 只有剧情模式的剧情文本会发送到你配置的 OpenAI 兼容接口；TTS 推理和音频合成都只在本机完成。
- 项目没有遥测；模型权重和用户音频不会上传到 GitHub。
- `.gitignore` 显式排除 `data/`、`model/`、`.venv/`、`.runtime/`、数据库、本地配置和日志。
- README 截图和示例剧情均使用虚构数据与 mock 引擎生成。

## 测试

```text
tests\run_tests.cmd          快速测试（mock 引擎，无 GPU / 模型）
tests\run_tests.cmd --slow   追加真实 GPU 冒烟
```

快速测试需要后端虚拟环境和 ffmpeg / ffprobe（可以是 PATH 或 GPT 部署目录中的版本），但不需要 TTS 权重。当前快速测试：**37 passed**。测试使用独立端口与 `tests\artifacts\` 数据目录，不会碰正式数据；成功后会清理产物。

维护时可以用 `scripts\clean.cmd` 清理测试缓存、构建残留和 Python 缓存；加 `--all` 会连同可重建的 `launcher\.venv` 一起删除，下次构建时自动重建。

## 文档

- [`DESIGN.md`](DESIGN.md)：架构、时间轴、剧情模式、UI 设计系统与验证记录。
- [`docs/quickstart.md`](docs/quickstart.md)：使用指南，从第一条音频到导出、剧情模式和声纹。
- [`docs/faq.md`](docs/faq.md)：常见问题。
- [`docs/models.md`](docs/models.md)、[`docs/voices.md`](docs/voices.md)、[`docs/settings.md`](docs/settings.md)、[`docs/backup.md`](docs/backup.md)：模型、声音、设置与备份。
- 界面内左下角 `?` 也可以直接阅读这些文档。

## 说明

本仓库未附带单独的 LICENSE 文件；对外分发前请确认代码、模型权重和 `assets/builtin/` 参考音频各自的授权范围。Audio Studio 只读取本地模型部署，不下载也不再分发 GPT-SoVITS / Qwen3-TTS 的权重。
