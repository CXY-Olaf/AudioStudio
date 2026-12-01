# Audio Studio 本地语音工作室

两个本地 TTS 模型（GPT-SoVITS v2 / Qwen3-TTS）的音频加工台：文字生成、导入音频、插入静音、时间轴编排，最后合成一条完整 WAV/MP3。新建项目可选普通或剧情模式；剧情模式把整段剧情交给 AI 自动拆分镜（角色/声音/语言/静音），应用后进入普通时间轴继续修改，并可随时「重新生成分镜」。

界面与接口同源 **5302**（后端直接托管前端）。语音合成、音频处理与数据存储全部在本机完成；只有剧情模式的剧情文本会发送到你配置的 AI 接口，API Key 使用 Windows 当前用户 DPAPI 加密保存在本机。

> 本仓库是工作区的 `project\` 目录：代码、UI、测试、内置参考音频和启动器。模型权重、用户数据、API Key、虚拟环境、运行日志均不入库。

## 启动

| 方式 | 操作 |
|---|---|
| 桌面程序（推荐） | 双击 `AudioStudio.exe`：启动服务并用默认浏览器打开界面；点左下电源退出 |
| 浏览器 | 双击 `start_all.cmd`，自动打开 http://127.0.0.1:5302 |
| 停止 | 界面左下电源按钮，或 `stop_all.cmd` |

桌面程序由 `launcher\build_exe.cmd` 生成，仓库中已附带一份可直接使用的 `AudioStudio.exe`；它调用同目录下的 `backend\.venv`、`frontend` 与工作区上一级的模型目录。

## 从源码运行（Windows）

仓库需要放在工作区的 `project\` 目录，`data\` 与 `model\` 放在它的上一级：

```
D:\AudioStudio\
├── project\             ← 本仓库
├── data\                ← 数据库 / 生成音频 / 声纹 / 备份（自动创建）
└── model\
    ├── GPT-SoVITS-v3lora-20250228\
    └── Qwen3-TTS\
```

模型权重需自行准备，本仓库不包含。默认读取工作区上一级的 `data\` 与 `model\`；也可以用环境变量 `STUDIO_DATA_DIR`、`STUDIO_RUNTIME_DIR`、`STUDIO_MODEL_ROOT` 覆盖。

1. 安装 Python 3.10+（只用于后端与启动器；模型仍使用各自自带的 Python 环境）。
2. 创建后端环境：

   ```bat
   python -m venv backend\.venv
   backend\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
   ```

3. 双击 `start_all.cmd`，或直接运行 `AudioStudio.exe`。
4. 在界面里新建项目、生成或导入音频，最后点「合成成品」。

运行测试不需要 GPU 和模型（使用 mock 引擎）：

```text
tests\run_tests.cmd          快速测试（假引擎）
tests\run_tests.cmd --slow   追加真实 GPU 冒烟
```

## 构建桌面程序

```bat
launcher\build_exe.cmd
```

脚本会创建 `launcher\.venv`、安装 PyInstaller/Pillow，并把生成的 exe 复制到仓库根目录。默认使用 PATH 中的 `python`；也可以设置 `AUDIOSTUDIO_PYTHON` 指向具体的 python.exe。

## 数据安全

- `data\` 是唯一数据源，与程序分离；程序目录可以整体替换而不丢数据。
- 每天首次启动自动备份数据库，保留最近 30 份；设置里可手动备份或导出 zip。
- 删除会话会级联删除其任务与音频文件，导出后再删除更稳妥。
- 恢复方法见 `docs\backup.md`。
- API Key 不会回显、不会进入 Git；仓库的 `.gitignore` 已排除 `data/`、`.venv/`、`.runtime/`、本地配置与数据库文件。

## 模型与引擎

- `model\GPT-SoVITS-v3lora-20250228`（v2 预训练权重，32 kHz）
- `model\Qwen3-TTS`（Qwen3-TTS-12Hz-0.6B-Base，24 kHz）

两个 worker 各自使用对应模型自带的 Python，常驻进程、按需加载、空闲 30 分钟自动卸载。两个模型共用一张 GPU，任务串行执行。

## 文档

- [`DESIGN.md`](DESIGN.md)：架构、时间轴、剧情模式、UI 设计系统与验证记录。
- [`docs/`](docs/)：快速开始、常见问题、模型参数、声纹录制、备份恢复。

本仓库未附带单独的 LICENSE 文件；对外分发前请确认代码、模型权重和内置参考音频各自的授权范围。
