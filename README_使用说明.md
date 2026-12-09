# BowelSoundLab V1.0

电子听诊器肠鸣音 WAV 桌面分析软件（Windows）。

## 功能
- WAV 导入：PCM WAV，单声道/多声道
- 播放/暂停/停止/进度定位
- Butterworth 高通、低通、带通滤波（SOS 零相位）
- 50/60 Hz 陷波
- 小波阈值降噪（PyWavelets）
- 简易谱减法（使用录音起始段估计噪声，适用于起始段确实为噪声的情况）
- 原始/处理后波形、FFT、Welch PSD、STFT 声谱图
- 处理后 WAV 导出
- 基本特征指标

## Windows 安装
建议 Python 3.11 或 3.12（64 位）。

1. 安装 Python，并勾选 Add Python to PATH。
2. 在本文件夹打开 PowerShell 或 CMD。
3. 执行：
   ```bat
   python -m venv .venv
   .venv\Scripts\activate
   python -m pip install --upgrade pip
   pip install -r requirements.txt
   python bowelsoundlab.py
   ```

也可以双击 `run_windows.bat` 自动创建环境并启动。

## 打包为 EXE
安装依赖后运行：
```bat
build_windows_exe.bat
```
生成文件位于 `dist\BowelSoundLab\BowelSoundLab.exe`。

## 使用说明
1. 点击“导入 WAV”。
2. 播放原始音频，确认文件与录音状态。
3. 选择滤波器类型并设置截止频率，点击“应用滤波”。
4. 选择小波阈值降噪或谱减法，点击“应用降噪”。
5. 在“时域波形 / 频谱分析 / 时频分析 / 特征指标”页签检查结果。
6. 导出处理后 WAV。原始文件不会被覆盖。

## 重要限制与科研注意事项
- 软件默认参数 20–1000 Hz 仅为实验起点，不代表通用诊断频带。
- 零相位滤波会改变信号相位特征；若研究相位/瞬态起始，需另行保留因果滤波版本。
- 谱减法假设录音起始段可代表噪声；若开头包含肠鸣音，请不要直接使用，先确认噪声段或采用人工选段功能（当前版本尚未实现）。
- 波形图为显示性能进行抽点；FFT/PSD/STFT 当前分析文件开头最多 60 秒，避免长录音导致界面卡顿。
- 播放使用 Qt 多媒体读取原始文件；处理后的 WAV 需先导出再播放（V1.0 尚未实现内存处理音频回放）。
- 本软件用于科研信号处理，不提供疾病诊断结论。
