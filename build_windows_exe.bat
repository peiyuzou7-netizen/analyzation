@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

echo ==========================================
echo BowelSoundLab V1.0 - EXE 打包程序
echo ==========================================

if not exist ".venv\Scripts\python.exe" (
    echo [错误] 尚未创建项目虚拟环境。
    echo 请先成功运行 run_windows.bat 并完成依赖安装。
    pause
    exit /b 1
)

".venv\Scripts\python.exe" -m pip install pyinstaller
if errorlevel 1 goto BUILD_FAILED

".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name BowelSoundLab --collect-all PySide6 --collect-all pyqtgraph --collect-all soundfile --collect-all pyqtgraph bowelsoundlab.py
if errorlevel 1 goto BUILD_FAILED

echo.
echo 打包完成：
echo %CD%\dist\BowelSoundLab\BowelSoundLab.exe
pause
exit /b 0

:BUILD_FAILED
echo.
echo [错误] EXE 打包失败，请检查上方错误信息。
pause
exit /b 1
