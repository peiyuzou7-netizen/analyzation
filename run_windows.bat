@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==========================================
echo BowelSoundLab V1.0 - Windows 启动程序
echo ==========================================

REM 优先检查已有虚拟环境
if exist ".venv\Scripts\python.exe" goto USE_VENV

REM 查找 Python 命令。先尝试 python，再尝试 py 启动器。
where python >nul 2>nul
if not errorlevel 1 (
    python -m venv .venv
    if errorlevel 1 goto VENV_FAILED
    goto USE_VENV
)

where py >nul 2>nul
if not errorlevel 1 (
    py -3 -m venv .venv
    if errorlevel 1 goto VENV_FAILED
    goto USE_VENV
)

echo.
echo [错误] 没有找到 Python。当前电脑可能尚未安装 Python，或未加入 PATH。
echo.
echo 请安装 Python 3.11 或 3.12（Windows 64 位）：
echo https://www.python.org/downloads/windows/
echo 安装时务必勾选：
echo   Add python.exe to PATH
echo 安装完成后关闭此窗口，重新打开，再双击本文件。
echo.
pause
exit /b 1

:USE_VENV
echo [1/3] 使用虚拟环境安装依赖...
".venv\Scripts\python.exe" -m pip install --upgrade pip
if errorlevel 1 goto INSTALL_FAILED

".venv\Scripts\python.exe" -m pip install -r requirements.txt
if errorlevel 1 goto INSTALL_FAILED

echo [2/3] 启动 BowelSoundLab...
".venv\Scripts\python.exe" bowelsoundlab.py
if errorlevel 1 (
    echo.
    echo 软件运行时出现错误，请记录上方错误信息。
    pause
    exit /b 1
)
exit /b 0

:VENV_FAILED
echo.
echo [错误] 创建 Python 虚拟环境失败。请确认 Python 安装完整。
pause
exit /b 1

:INSTALL_FAILED
echo.
echo [错误] Python 依赖安装失败。请检查网络连接后重新运行。
pause
exit /b 1
