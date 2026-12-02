# 网易云任务栏歌词

把正在播放的歌词嵌在 Windows 任务栏里，停在开始按钮左侧，像系统时间一样常驻。

默认显示两行：当前句和下一句。鼠标放上去会展开悬浮层，显示封面、歌名、歌手、专辑、歌词、进度，以及上一首、播放/暂停、下一首和收藏。不需要给网易云安装插件，也不需要登录 Cookie。

![嵌在任务栏左侧的歌词](docs/preview/taskbar.png)

![鼠标悬停后的悬浮层](docs/preview/flyout.png)

## 需要什么

- Windows 10（1809 或更新）或 Windows 11，64 位
- Python 3.11 或更高版本
- 官方的网易云音乐 Windows 客户端（已在 3.1.44 上验证）

## 安装并运行

在仓库根目录打开 PowerShell：

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[windows]"
pythonw -m ncm_taskbar_lyrics
```

`pythonw` 不会弹出黑色命令行窗口。想看日志时，用 `python -m ncm_taskbar_lyrics`。

打成一个目录、双击就能开：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\build-windows.ps1
.\dist\NeteaseTaskbarLyrics\NeteaseTaskbarLyrics.exe
```

只想先看外观、手头没有在播的歌：

```powershell
python -m ncm_taskbar_lyrics --demo
```

## 它怎么跟着播放

先打开本程序，再在网易云里播放一首有歌词的歌。

播放进度会按这个顺序取：

1. 系统媒体会话（SMTC）。新版官方客户端常常不提供可用的会话。
2. 官方播放日志 `%LOCALAPPDATA%\Netease\CloudMusic\cloudmusic.elog`，用来识别播放、暂停、拖动进度和切歌。
3. 网易云窗口标题，加上本地播放列表和歌词缓存时间。

收藏按钮读取本机「我喜欢的音乐」列表，显示会跟官方红心对齐。上一首、播放/暂停、下一首和收藏，走的是官方任务栏缩略图上同一组命令。封面使用公开的专辑封面地址，某首歌第一次出现时需要联网。

歌词来自网易云的公开网页接口，不登录、不读取用户 Cookie。匹配结果和歌词会缓存在本机。

## 日常操作

- 歌词条嵌在任务栏里，不会挡住开始按钮，也不能像普通窗口那样拖走。
- 鼠标放在歌词条上查看详情，并可控制播放和收藏。
- 右键歌词条或托盘图标可以打开设置、手动搜索歌词、重新匹配、隐藏或退出。
- 没有播放时默认显示一句很淡的提示，可在设置里改成完全隐藏。
- 登录 Windows 后自动启动、或随网易云音乐一起启动，都可以在设置里勾上，不需要管理员权限。只勾选后者时，登录后会先在后台安静等待（没有窗口、托盘和歌词条），打开官方网易云后再启动歌词；关掉网易云后歌词会一起退出，下次打开还会再启动。

## 改外观

打开托盘或右键菜单里的「设置」。字体、颜色、圆角和悬停时显示哪些字段，改完立刻能看到。

![设置](docs/preview/settings.png)

所有选项也写在配置文件里，改完保存即可：

- Windows：`%APPDATA%\NeteaseTaskbarLyrics\settings.json`

第一次启动会生成这份文件。手动指定的歌曲记在同目录的 `overrides.json`，歌词缓存记在 `cache`。

## 开发和测试

逻辑测试不依赖正在运行的网易云客户端：

```bash
python -m pip install -e ".[dev]"
python -m pytest
```

## 限制

- 任务栏嵌入依赖 Windows 外壳接口，系统更新后有可能需要适配。
- 播放日志的格式如果随网易云版本变化，暂停和拖动进度可能暂时对不齐。
- 进度偶尔会比官方进度条快大约 1 到 2 秒；靠近句末时，当前句有可能提前一行。
- 某首歌第一次显示封面需要联网。本地没有封面地址，或下载失败时，会显示占位图。
- 纯音乐或没有上传歌词的歌，歌词条会改显示歌名。
- 歌词、封面的著作权属于词曲作者和网易云音乐。本程序只在你自己的电脑上，为正在播放的那首歌显示歌词，不提供下载或账号功能。
