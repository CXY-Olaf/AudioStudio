# Audio Studio · 本地语音工作室

<p align="center">
  <img src="docs/images/timeline.png" alt="Audio Studio 时间轴工作台" width="100%">
  <br>
  <sub>时间轴工作台：文字、静音、导入音频拼成一条完整成品 · 截图使用 mock 引擎与示例数据</sub>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Windows-10%20%2F%2011-0078D4?logo=windows&logoColor=white" alt="Windows">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/FastAPI-local%20API-009688?logo=fastapi&logoColor=white" alt="FastAPI">
  <img src="https://img.shields.io/badge/local--first-18181b" alt="Local first">
  <img src="https://img.shields.io/badge/tests-mock%20suite-16a34a" alt="Tests">
</p>

**把文字、导入音频和静音块排成一条时间轴，最后合成完整 WAV / MP3。**

Audio Studio 是一个 Windows 本地语音加工台，接入 GPT-SoVITS v2 与 Qwen3-TTS 两个 TTS 引擎。普通模式手动搭时间轴；剧情模式让 AI 把整段剧情拆成角色、声音、语言和静音时长的分镜，预览确认后进入普通时间轴继续修改。

语音合成、音频处理和数据存储全部在本机完成；只有剧情模式的剧情文本会发送到你配置的 AI 接口，API Key 使用 Windows 当前用户 DPAPI 加密保存在本机。

## 功能

| 能力 | 说明 |
|---|---|
| **时间轴** | 文字 / 静音 / 导入音频按纵向时间轴排列，拖动排序，静音块可直接拖拽改时长，逐块试听 |
| **双 TTS 引擎** | GPT-SoVITS v2（中/英/日）与 Qwen3-TTS（中/英）；各自使用模型自带 Python，常驻进程、按需加载 |
| **剧情模式** | 输入小说 / 剧本，AI 输出标准分镜 JSON；支持「有旁白」与「无旁白 · 情感停顿」两种风格，并保留剧本里的显式静音标注 |
| **声音控制** | 每个角色可选择模型、声音、语言、语速；支持中文 GPT 参考音提示与 Qwen 声音切换 |
| **声纹** | 左侧「声纹录入与测试」：麦克风录音或上传 3–30 秒音频，保存后可立即试听参考音和测试合成 |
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
  <sub>窄屏时侧栏收进抽屉，编辑区保持全宽</sub>
</p>

## 快速开始

| 方式 | 操作 |
|---|---|
| **桌面程序（推荐）** | 双击 `AudioStudio.exe`：启动服务并用默认浏览器打开界面；点左下电源退出 |
| **浏览器启动** | 双击 `start_all.cmd`，自动打开 http://127.0.0.1:5302 |
| **停止** | 界面左下电源按钮，或 `stop_all.cmd` |

> 仓库已经附带 `AudioStudio.exe`，但模型权重、`backend\.venv` 和用户数据需要在本机准备。第一次从源码运行请展开下面的说明。

<details>
<summary><b>从源码运行 / 重新构建桌面程序</b></summary>

### 工作区布局

仓库需要放在工作区的 `project\` 目录，`data\` 与 `model\` 放在上一级：

```text
D:\AudioStudio\
├── project\             ← 本仓库
├── data\                ← 数据库 / 生成音频 / 声纹 / 备份（自动创建）
└── model\
    ├── GPT-SoVITS-v3lora-20250228\
    └── Qwen3-TTS\
```

模型权重需自行准备，本仓库不包含。默认读取工作区上一级的 `data\` 与 `model\`；也可以用 `STUDIO_DATA_DIR`、`STUDIO_RUNTIME_DIR`、`STUDIO_MODEL_ROOT` 覆盖。

### 后端环境

需要 Python 3.10+（只用于后端与启动器；模型仍使用各自自带的 Python 环境）。

```bat
python -m venv backend\.venv
backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

然后双击 `start_all.cmd` 或 `AudioStudio.exe`。

### 重新构建 exe

```bat
launcher\build_exe.cmd
```

脚本会创建 `launcher\.venv`、安装 PyInstaller/Pillow，并把生成的 exe 复制到仓库根目录。默认使用 PATH 中的 `python`，也可以设置 `AUDIOSTUDIO_PYTHON` 指向具体的 python.exe。

</details>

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

```mermaid
flowchart LR
    UI["浏览器 UI<br/>时间轴 / 分镜 / 声纹"] <-->|"同源 :5302"| API["FastAPI<br/>REST + SSE"]
    API --> DB[("SQLite<br/>data/studio.db")]
    API --> Q["任务调度器<br/>全局并发 1"]
    Q --> GPT["GPT-SoVITS worker<br/>模型自带 Python"]
    Q --> QWEN["Qwen3-TTS worker<br/>模型自带 Python"]
    API --> FF["ffmpeg<br/>拼接 / 静音 / 响度 / WAV·MP3"]
```

- 前端是零构建的原生 HTML/CSS/JS，由 FastAPI 在同一端口托管，页面与 API 同源。
- 两个模型环境互不兼容，因此用常驻子进程 + stdio JSON 协议隔离；模型空闲 30 分钟自动卸载。
- 时间轴每次修改都带 revision；后台生成任务按 revision 保护，重启后会自动恢复未完成队列。

<details>
<summary>项目结构</summary>

```text
project/
├── backend/app/          FastAPI 路由、SQLite、调度器、合成与 TTS worker
├── frontend/             原生 HTML / CSS / JS（由后端同源托管）
├── launcher/             桌面启动器源码、图标与 PyInstaller 构建脚本
├── assets/builtin/       内置参考音与选项示例音频
├── docs/                 界面内帮助文档
├── docs/images/          README 截图
├── examples/             示例剧情与分镜格式说明
├── tests/                mock 引擎 API / 合成 / 剧情 / 声纹测试
├── start_all.cmd         启动后端并打开浏览器
├── stop_all.cmd          停止服务与残留端口进程
└── AudioStudio.exe       已构建的 Windows 启动器
```

</details>

## 数据与隐私

- `data\` 是唯一用户数据源，包含 SQLite、生成音频、声音参考、备份和导出；仓库不提交该目录。
- API Key 使用 Windows 当前用户 DPAPI 加密保存在本机，不会回显、不会进入 Git。
- 只有剧情模式的剧情文本会发送到你配置的 OpenAI 兼容接口；TTS 推理和音频合成都只在本机完成。
- `.gitignore` 显式排除 `data/`、`model/`、`.venv/`、`.runtime/`、数据库、本地配置和日志。

## 测试

```text
tests\run_tests.cmd          快速测试（mock 引擎，无 GPU）
tests\run_tests.cmd --slow   追加真实 GPU 冒烟
```

当前测试：**38 passed**。测试使用独立端口与 `tests\artifacts\` 数据目录，不会碰正式数据；成功后会清理产物。

## 文档

- [`DESIGN.md`](DESIGN.md)：架构、时间轴、剧情模式、UI 设计系统与验证记录。
- [`docs/quickstart.md`](docs/quickstart.md)：从零做一条完整音频。
- [`docs/faq.md`](docs/faq.md)：常见问题。
- [`docs/models.md`](docs/models.md)、[`docs/voices.md`](docs/voices.md)、[`docs/settings.md`](docs/settings.md)、[`docs/backup.md`](docs/backup.md)：模型、声音、设置与备份。
- 界面内左下角 `?` 也可以直接阅读这些文档。

## 说明

本仓库未附带单独的 LICENSE 文件；对外分发前请确认代码、模型权重和 `assets/builtin/` 参考音频各自的授权范围。README 与界面截图使用虚构示例和 mock 引擎生成，不包含真实用户数据或密钥。
