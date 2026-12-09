"""
BowelSoundLab V1.0
Windows desktop bowel-sound WAV analysis application.
Original audio is immutable; all processing creates a separate working signal.
"""
import sys, os, csv, json, tempfile
from pathlib import Path

import numpy as np
import soundfile as sf
from scipy import signal
from scipy.ndimage import median_filter

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QFileDialog, QMessageBox, QLabel,
    QPushButton, QVBoxLayout, QHBoxLayout, QGridLayout, QGroupBox, QComboBox,
    QDoubleSpinBox, QSpinBox, QSlider, QTabWidget, QSplitter, QFormLayout,
    QProgressBar, QCheckBox, QLineEdit, QStatusBar
)
from PySide6.QtMultimedia import QMediaPlayer, QAudioOutput
import pyqtgraph as pg


APP_NAME = "BowelSoundLab V1.0"


class AudioEngine:
    def __init__(self):
        self.path = None
        self.original = None
        self.processed = None
        self.sr = None
        self.channels = 1
        self.subtype = None
        self.processed_playback_path = None

    def load(self, path):
        data, sr = sf.read(path, dtype="float32", always_2d=True)
        if data.size == 0:
            raise ValueError("WAV 文件为空。")
        if not np.all(np.isfinite(data)):
            raise ValueError("音频包含 NaN 或无穷值，无法处理。")
        self.path = str(path)
        self.original = data.copy()
        self.processed = data.copy()
        self.sr = int(sr)
        self.channels = data.shape[1]
        self.subtype = sf.info(path).subtype
        return {
            "frames": data.shape[0], "duration": data.shape[0] / sr,
            "sr": sr, "channels": data.shape[1], "subtype": self.subtype,
            "peak": float(np.max(np.abs(data))),
            "rms": float(np.sqrt(np.mean(data.astype(np.float64) ** 2)))
        }

    def reset(self):
        if self.original is not None:
            self.processed = self.original.copy()

    def _filter_channel(self, x, kind, low, high, order, notch):
        nyq = self.sr / 2.0
        if kind == "陷波":
            f0 = float(notch)
            if not 0 < f0 < nyq:
                raise ValueError(f"陷波频率必须在 0 到 Nyquist 频率 ({nyq:g} Hz) 之间。")
            b, a = signal.iirnotch(f0, Q=30, fs=self.sr)
            return signal.filtfilt(b, a, x)
        if kind == "高通":
            if not 0 < low < nyq:
                raise ValueError("高通截止频率必须大于 0 且小于 Nyquist 频率。")
            sos = signal.butter(order, low, btype="highpass", fs=self.sr, output="sos")
        elif kind == "低通":
            if not 0 < high < nyq:
                raise ValueError("低通截止频率必须大于 0 且小于 Nyquist 频率。")
            sos = signal.butter(order, high, btype="lowpass", fs=self.sr, output="sos")
        else:
            if not (0 < low < high < nyq):
                raise ValueError(f"带通要求 0 < 低截止 < 高截止 < {nyq:g} Hz。")
            sos = signal.butter(order, [low, high], btype="bandpass", fs=self.sr, output="sos")
        if len(x) <  padlen_for_sos(sos):
            raise ValueError("音频片段太短，无法进行零相位滤波。")
        return signal.sosfiltfilt(sos, x)

    def apply_filter(self, kind, low, high, order, notch):
        if self.original is None:
            raise ValueError("请先导入 WAV 文件。")
        out = np.empty_like(self.original)
        for c in range(self.channels):
            out[:, c] = self._filter_channel(self.processed[:, c], kind, low, high, order, notch)
        self.processed = out.astype(np.float32)

    def denoise_wavelet(self, level=4, threshold_scale=1.0):
        if self.original is None:
            raise ValueError("请先导入 WAV 文件。")
        try:
            import pywt
        except ImportError:
            raise RuntimeError("未安装 PyWavelets。请运行：pip install PyWavelets")
        out = np.empty_like(self.processed)
        wavelet = "db6"
        for c in range(self.channels):
            x = self.processed[:, c].astype(np.float64)
            coeffs = pywt.wavedec(x, wavelet, mode="symmetric", level=min(level, pywt.dwt_max_level(len(x), pywt.Wavelet(wavelet).dec_len)))
            if len(coeffs) < 2:
                out[:, c] = x
                continue
            sigma = np.median(np.abs(coeffs[-1])) / 0.6745
            thr = threshold_scale * sigma * np.sqrt(2 * np.log(max(len(x), 2)))
            coeffs[1:] = [pywt.threshold(v, thr, mode="soft") for v in coeffs[1:]]
            rec = pywt.waverec(coeffs, wavelet, mode="symmetric")[:len(x)]
            out[:, c] = rec
        self.processed = out.astype(np.float32)

    def denoise_spectral(self, strength=1.0, noise_seconds=0.5):
        if self.original is None:
            raise ValueError("请先导入 WAV 文件。")
        out = np.empty_like(self.processed)
        nperseg = min(2048, max(256, 2 ** int(np.floor(np.log2(max(256, self.sr // 2))))))
        noverlap = nperseg * 3 // 4
        for c in range(self.channels):
            x = self.processed[:, c].astype(np.float64)
            _, _, z = signal.stft(x, fs=self.sr, nperseg=nperseg, noverlap=noverlap)
            noise_frames = max(1, min(z.shape[1], int(noise_seconds * self.sr / (nperseg-noverlap))))
            noise_mag = np.mean(np.abs(z[:, :noise_frames]), axis=1, keepdims=True)
            mag = np.abs(z)
            phase = np.exp(1j * np.angle(z))
            clean_mag = np.maximum(mag - strength * noise_mag, 0.08 * mag)
            _, rec = signal.istft(clean_mag * phase, fs=self.sr, nperseg=nperseg, noverlap=noverlap)
            if len(rec) < len(x):
                rec = np.pad(rec, (0, len(x)-len(rec)))
            out[:, c] = rec[:len(x)]
        self.processed = out.astype(np.float32)

    def mono(self, which="processed"):
        data = self.original if which == "original" else self.processed
        if data is None:
            return None
        return np.mean(data, axis=1) if data.shape[1] > 1 else data[:, 0]

    def export_wav(self, path):
        if self.processed is None:
            raise ValueError("没有可导出的音频。")
        sf.write(path, self.processed, self.sr, subtype="PCM_16")

def padlen_for_sos(sos):
    return 3 * (2 * len(sos) + 1)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1440, 900)
        self.audio = AudioEngine()
        self.media = QMediaPlayer()
        self.audio_output = QAudioOutput()
        self.media.setAudioOutput(self.audio_output)
        self.media.positionChanged.connect(self.update_position)
        self.media.durationChanged.connect(self.update_duration)
        self.duration_ms = 0
        self._build_ui()
        self.statusBar().showMessage("就绪 | 请导入电子听诊器 WAV 文件")

    def _build_ui(self):
        root = QWidget()
        self.setCentralWidget(root)
        main = QVBoxLayout(root)
        header = QHBoxLayout()
        title = QLabel("BowelSoundLab")
        title.setObjectName("title")
        subtitle = QLabel("V1.0  |  肠鸣音 WAV 信号处理与分析平台")
        subtitle.setObjectName("subtitle")
        header.addWidget(title)
        header.addWidget(subtitle)
        header.addStretch()
        self.file_label = QLabel("尚未导入文件")
        header.addWidget(self.file_label)
        main.addLayout(header)

        toolbar = QHBoxLayout()
        self.btn_open = QPushButton("导入 WAV")
        self.btn_open.clicked.connect(self.open_file)
        self.play_target = QComboBox()
        self.play_target.addItems(["播放原始音频", "播放处理后音频"])
        self.btn_play = QPushButton("播放")
        self.btn_play.clicked.connect(self.play_audio)
        self.btn_pause = QPushButton("暂停")
        self.btn_pause.clicked.connect(self.media.pause)
        self.btn_stop = QPushButton("停止")
        self.btn_stop.clicked.connect(self.stop_audio)
        self.btn_reset = QPushButton("重置处理")
        self.btn_reset.clicked.connect(self.reset_processing)
        self.btn_export = QPushButton("导出处理后 WAV")
        self.btn_export.clicked.connect(self.export_wav)
        for w in [self.btn_open, self.play_target, self.btn_play, self.btn_pause, self.btn_stop, self.btn_reset, self.btn_export]:
            toolbar.addWidget(w)
        self.btn_export_csv = QPushButton("导出特征 CSV")
        self.btn_export_csv.clicked.connect(self.export_csv)
        toolbar.addWidget(self.btn_export_csv)
        main.addLayout(toolbar)

        playback = QHBoxLayout()
        self.time_label = QLabel("00:00 / 00:00")
        self.seek = QSlider(Qt.Horizontal)
        self.seek.setRange(0, 0)
        self.seek.sliderMoved.connect(self.media.setPosition)
        playback.addWidget(self.time_label)
        playback.addWidget(self.seek, 1)
        main.addLayout(playback)

        splitter = QSplitter(Qt.Horizontal)
        main.addWidget(splitter, 1)

        left = QWidget()
        left_layout = QVBoxLayout(left)
        info_box = QGroupBox("音频信息")
        info_form = QFormLayout(info_box)
        self.info_sr = QLabel("--")
        self.info_ch = QLabel("--")
        self.info_bits = QLabel("--")
        self.info_dur = QLabel("--")
        self.info_peak = QLabel("--")
        self.info_rms = QLabel("--")
        for label, widget in [
            ("采样率", self.info_sr), ("声道", self.info_ch), ("编码", self.info_bits),
            ("时长", self.info_dur), ("峰值", self.info_peak), ("RMS", self.info_rms)
        ]:
            info_form.addRow(label, widget)
        left_layout.addWidget(info_box)

        filter_box = QGroupBox("数字滤波")
        form = QFormLayout(filter_box)
        self.filter_type = QComboBox()
        self.filter_type.addItems(["带通", "高通", "低通", "陷波"])
        self.low_cut = QDoubleSpinBox()
        self.low_cut.setRange(0.1, 5999)
        self.low_cut.setValue(20)
        self.low_cut.setSuffix(" Hz")
        self.high_cut = QDoubleSpinBox()
        self.high_cut.setRange(0.1, 5999)
        self.high_cut.setValue(1000)
        self.high_cut.setSuffix(" Hz")
        self.order = QComboBox()
        self.order.addItems(["2", "4", "6", "8"])
        self.order.setCurrentText("4")
        self.notch = QComboBox()
        self.notch.addItems(["50", "60"])
        self.notch.setCurrentText("50")
        form.addRow("滤波类型", self.filter_type)
        form.addRow("低截止", self.low_cut)
        form.addRow("高截止", self.high_cut)
        form.addRow("阶数", self.order)
        form.addRow("陷波频率", self.notch)
        self.btn_filter = QPushButton("应用滤波")
        self.btn_filter.clicked.connect(self.apply_filter)
        form.addRow(self.btn_filter)
        left_layout.addWidget(filter_box)

        denoise_box = QGroupBox("降噪处理")
        dform = QFormLayout(denoise_box)
        self.denoise_type = QComboBox()
        self.denoise_type.addItems(["小波阈值降噪", "谱减法"])
        self.wavelet_level = QSpinBox()
        self.wavelet_level.setRange(1, 10)
        self.wavelet_level.setValue(4)
        self.wavelet_strength = QDoubleSpinBox()
        self.wavelet_strength.setRange(0.1, 3.0)
        self.wavelet_strength.setSingleStep(0.1)
        self.wavelet_strength.setValue(1.0)
        self.noise_seconds = QDoubleSpinBox()
        self.noise_seconds.setRange(0.05, 5.0)
        self.noise_seconds.setSingleStep(0.05)
        self.noise_seconds.setValue(0.5)
        dform.addRow("方法", self.denoise_type)
        dform.addRow("小波层数", self.wavelet_level)
        dform.addRow("降噪强度", self.wavelet_strength)
        dform.addRow("噪声估计时长", self.noise_seconds)
        self.btn_denoise = QPushButton("应用降噪")
        self.btn_denoise.clicked.connect(self.apply_denoise)
        dform.addRow(self.btn_denoise)
        left_layout.addWidget(denoise_box)
        left_layout.addStretch()
        splitter.addWidget(left)

        self.tabs = QTabWidget()
        self.plot_original = pg.PlotWidget(title="原始音频波形")
        self.plot_processed = pg.PlotWidget(title="处理后音频波形")
        for plot in [self.plot_original, self.plot_processed]:
            plot.setLabel("bottom", "时间", units="s")
            plot.setLabel("left", "振幅")
            plot.showGrid(x=True, y=True, alpha=0.25)
        wave_tab = QWidget()
        wave_layout = QVBoxLayout(wave_tab)
        wave_layout.addWidget(self.plot_original)
        wave_layout.addWidget(self.plot_processed)
        self.tabs.addTab(wave_tab, "时域波形")

        self.fft_plot = pg.PlotWidget(title="FFT 幅度谱")
        self.fft_plot.setLabel("bottom", "频率", units="Hz")
        self.fft_plot.setLabel("left", "幅度", units="dB")
        self.fft_plot.showGrid(x=True, y=True, alpha=0.25)
        self.psd_plot = pg.PlotWidget(title="功率谱密度 PSD")
        self.psd_plot.setLabel("bottom", "频率", units="Hz")
        self.psd_plot.setLabel("left", "功率", units="dB/Hz")
        self.psd_plot.showGrid(x=True, y=True, alpha=0.25)
        freq_tab = QWidget()
        freq_layout = QVBoxLayout(freq_tab)
        freq_layout.addWidget(self.fft_plot)
        freq_layout.addWidget(self.psd_plot)
        self.tabs.addTab(freq_tab, "频谱分析")

        self.spec_plot = pg.PlotWidget(title="STFT 声谱图")
        self.spec_plot.setLabel("bottom", "时间", units="s")
        self.spec_plot.setLabel("left", "频率", units="Hz")
        spec_tab = QWidget()
        spec_layout = QVBoxLayout(spec_tab)
        spec_layout.addWidget(self.spec_plot)
        self.tabs.addTab(spec_tab, "时频分析")

        self.tabs.addTab(self._build_metrics_tab(), "特征指标")
        splitter.addWidget(self.tabs)
        splitter.setSizes([330, 1100])

        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        main.addWidget(self.progress)
        self.setStatusBar(QStatusBar())
        self.setStyleSheet("""
            QMainWindow { background: #f3f6fb; }
            QGroupBox { font-weight: 600; border: 1px solid #cbd5e1; border-radius: 8px; margin-top: 10px; padding: 8px; background: white; }
            QGroupBox::title { subcontrol-origin: margin; left: 10px; padding: 0 4px; }
            QPushButton { background: #2563eb; color: white; border: none; border-radius: 6px; padding: 8px 13px; font-weight: 600; }
            QPushButton:hover { background: #1d4ed8; }
            QComboBox, QDoubleSpinBox, QSpinBox { padding: 5px; border: 1px solid #cbd5e1; border-radius: 4px; background: white; }
            QLabel#title { font-size: 25px; font-weight: 700; color: #12315a; }
            QLabel#subtitle { color: #64748b; font-size: 13px; }
            QTabWidget::pane { border: 1px solid #cbd5e1; background: white; }
        """)

    def _build_metrics_tab(self):
        w = QWidget()
        layout = QVBoxLayout(w)
        self.metrics_text = QLabel("导入 WAV 文件后显示信号特征。")
        self.metrics_text.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self.metrics_text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        layout.addWidget(self.metrics_text)
        layout.addStretch()
        return w

    def require_audio(self):
        if self.audio.original is None:
            QMessageBox.information(self, "提示", "请先导入 WAV 文件。")
            return False
        return True

    def open_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "选择 WAV 文件", "", "WAV 音频 (*.wav *.wave)")
        if not path:
            return
        try:
            meta = self.audio.load(path)
            self.media.stop()
            self.media.setSource(QUrl.fromLocalFile(path))
            self.file_label.setText(Path(path).name)
            self.info_sr.setText(f"{meta['sr']:,} Hz")
            self.info_ch.setText(f"{meta['channels']} 声道")
            self.info_bits.setText(meta["subtype"])
            self.info_dur.setText(self.format_time(meta["duration"]))
            self.info_peak.setText(f"{meta['peak']:.6f}")
            self.info_rms.setText(f"{meta['rms']:.6f}")
            self.plot_all()
            self.statusBar().showMessage(f"已导入：{path}")
        except Exception as e:
            QMessageBox.critical(self, "导入失败", str(e))

    @staticmethod
    def format_time(seconds):
        seconds = max(0, int(seconds))
        return f"{seconds//60:02d}:{seconds%60:02d}"

    def play_audio(self):
        if not self.require_audio():
            return
        try:
            if self.play_target.currentIndex() == 0:
                playback_path = self.audio.path
            else:
                fd, playback_path = tempfile.mkstemp(prefix="bowelsoundlab_processed_", suffix=".wav")
                os.close(fd)
                self.audio.export_wav(playback_path)
                self.audio.processed_playback_path = playback_path
            self.media.stop()
            self.media.setSource(QUrl.fromLocalFile(playback_path))
            self.media.play()
        except Exception as e:
            QMessageBox.warning(self, "播放失败", str(e))

    def stop_audio(self):
        self.media.stop()
        self.media.setPosition(0)

    def update_position(self, pos):
        self.seek.blockSignals(True)
        self.seek.setValue(pos)
        self.seek.blockSignals(False)
        self.time_label.setText(f"{self.format_time(pos/1000)} / {self.format_time(self.duration_ms/1000)}")

    def update_duration(self, duration):
        self.duration_ms = duration
        self.seek.setRange(0, duration)

    def apply_filter(self):
        if not self.require_audio():
            return
        try:
            self.audio.apply_filter(self.filter_type.currentText(), self.low_cut.value(),
                                    self.high_cut.value(), int(self.order.currentText()),
                                    float(self.notch.currentText()))
            self.plot_all()
            self.statusBar().showMessage("滤波完成。处理结果保存在工作副本中。")
        except Exception as e:
            QMessageBox.warning(self, "滤波失败", str(e))

    def apply_denoise(self):
        if not self.require_audio():
            return
        try:
            if self.denoise_type.currentText() == "小波阈值降噪":
                self.audio.denoise_wavelet(self.wavelet_level.value(), self.wavelet_strength.value())
            else:
                self.audio.denoise_spectral(self.wavelet_strength.value(), self.noise_seconds.value())
            self.plot_all()
            self.statusBar().showMessage("降噪完成。请与原始信号对比，确认未损失有效事件。")
        except Exception as e:
            QMessageBox.warning(self, "降噪失败", str(e))

    def reset_processing(self):
        if not self.require_audio():
            return
        self.audio.reset()
        self.plot_all()
        self.statusBar().showMessage("已恢复原始信号工作副本。")

    def export_wav(self):
        if not self.require_audio():
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出处理后 WAV", "processed_bowel_sound.wav", "WAV (*.wav)")
        if path:
            try:
                self.audio.export_wav(path)
                QMessageBox.information(self, "导出完成", f"已保存：\n{path}")
            except Exception as e:
                QMessageBox.critical(self, "导出失败", str(e))

    def export_csv(self):
        if not self.require_audio():
            return
        path, _ = QFileDialog.getSaveFileName(self, "导出特征 CSV", "bowel_sound_features.csv", "CSV (*.csv)")
        if not path:
            return
        x = self.audio.mono("processed")
        rms = float(np.sqrt(np.mean(x.astype(np.float64)**2)))
        peak = float(np.max(np.abs(x)))
        f, p = signal.welch(x, fs=self.audio.sr, nperseg=min(4096, len(x)))
        peak_f = float(f[np.argmax(p)]) if len(p) else 0
        with open(path, "w", newline="", encoding="utf-8-sig") as fp:
            wr = csv.writer(fp)
            wr.writerow(["metric", "value", "unit"])
            wr.writerow(["sample_rate", self.audio.sr, "Hz"])
            wr.writerow(["duration", len(x)/self.audio.sr, "s"])
            wr.writerow(["RMS", rms, "normalized amplitude"])
            wr.writerow(["peak", peak, "normalized amplitude"])
            wr.writerow(["PSD_peak_frequency", peak_f, "Hz"])
        QMessageBox.information(self, "导出完成", f"已保存：\n{path}")

    def plot_all(self):
        if self.audio.original is None:
            return
        orig = self.audio.mono("original")
        proc = self.audio.mono("processed")
        sr = self.audio.sr
        # Plot decimated points for responsive display on long recordings.
        max_points = 150000
        step = max(1, int(np.ceil(len(orig)/max_points)))
        t = np.arange(0, len(orig), step) / sr
        self.plot_original.clear()
        self.plot_processed.clear()
        self.plot_original.plot(t, orig[::step], pen=pg.mkPen("#2563eb", width=1))
        self.plot_processed.plot(t, proc[::step], pen=pg.mkPen("#0d9488", width=1))
        self.plot_original.setXRange(0, max(len(orig)/sr, 1), padding=0)
        self.plot_processed.setXRange(0, max(len(orig)/sr, 1), padding=0)

        # Frequency analysis uses at most 60 seconds to keep UI responsive.
        segment = proc[:min(len(proc), sr*60)].astype(np.float64)
        if len(segment) > 8:
            win = signal.windows.hann(len(segment), sym=False)
            spec = np.fft.rfft(segment * win)
            freq = np.fft.rfftfreq(len(segment), 1/sr)
            amp_db = 20*np.log10(np.maximum(np.abs(spec)/(np.sum(win)/2), 1e-12))
            self.fft_plot.clear()
            self.fft_plot.plot(freq, amp_db, pen=pg.mkPen("#7c3aed", width=1))
            f, pxx = signal.welch(segment, fs=sr, nperseg=min(4096, len(segment)))
            self.psd_plot.clear()
            self.psd_plot.plot(f, 10*np.log10(np.maximum(pxx, 1e-20)), pen=pg.mkPen("#ea580c", width=1))
            f_stft, t_stft, z = signal.stft(segment, fs=sr, nperseg=min(1024, len(segment)), noverlap=min(768, max(0, min(1024, len(segment))-1)))
            db = 20*np.log10(np.maximum(np.abs(z), 1e-8))
            self.spec_plot.clear()
            img = pg.ImageItem()
            img.setImage(db.T, autoLevels=True)
            img.setRect(pg.QtCore.QRectF(float(t_stft[0]), float(f_stft[0]), float(t_stft[-1]-t_stft[0] if len(t_stft)>1 else 1), float(f_stft[-1]-f_stft[0] if len(f_stft)>1 else sr/2)))
            self.spec_plot.addItem(img)
            self.spec_plot.setYRange(0, sr/2, padding=0)
            rms = float(np.sqrt(np.mean(proc.astype(np.float64)**2)))
            peak = float(np.max(np.abs(proc)))
            crest = peak / max(rms, 1e-15)
            self.metrics_text.setText(
                f"文件：{Path(self.audio.path).name}\n"
                f"采样率：{sr} Hz\n声道：{self.audio.channels}\n"
                f"时长：{len(proc)/sr:.3f} s\n"
                f"RMS：{rms:.8f}\n峰值：{peak:.8f}\n"
                f"峰均比（Crest Factor）：{crest:.4f}\n"
                f"频谱分析范围：前 {len(segment)/sr:.1f} 秒\n"
                f"PSD 峰值频率：{f[np.argmax(pxx)]:.2f} Hz"
            )

    def closeEvent(self, event):
        self.media.stop()
        event.accept()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
