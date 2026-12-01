# 在 Windows 上把「网易云任务栏歌词」打成一个免安装目录。
# 需要先安装 Python 3.11 或更高版本，并且当前目录是仓库根目录。

$ErrorActionPreference = "Stop"
Set-Location (Split-Path -Parent $PSScriptRoot)

python -m pip install --upgrade pip
python -m pip install -e ".[windows]" pyinstaller

pyinstaller `
    --noconfirm `
    --windowed `
    --clean `
    --name NeteaseTaskbarLyrics `
    --paths src `
    --collect-all PySide6 `
    --hidden-import winrt.windows.media.control `
    --hidden-import winrt.windows.storage.streams `
    src/ncm_taskbar_lyrics/__main__.py

Write-Host "完成。运行 dist\NeteaseTaskbarLyrics\NeteaseTaskbarLyrics.exe"
