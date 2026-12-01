# 桌面启动器

`AudioStudio.exe` 由本目录的 `app.py` 打包：启动后端（同时托管前端与 API）→ 用系统默认浏览器打开界面 → 点界面左下电源退出。

- 重建：双击 `build_exe.cmd`（首次会自动创建 launcher\.venv 并安装 pyinstaller/pillow）。
- 图标：`icon.ico`，由 `make_icon.py` 生成。
- exe 不含模型；它按相对路径调用 `backend\.venv` 与 `frontend`，三者必须在同一目录树内。
- 默认端口 5302；被占用时自动换空闲端口并打开实际地址，单实例锁防止重复启动。
- 后端日志 `.runtime\logs\backend.log`，启动器日志 `.runtime\launcher.log`。
