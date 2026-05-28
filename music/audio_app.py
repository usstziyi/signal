from pathlib import Path

import numpy as np
from PySide6 import QtCore
from PySide6.QtCore import QBuffer, QByteArray, QIODevice
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QMediaDevices
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QMainWindow, QWidget

try:
    from .audio_constants import (
        AUDIO_FILE_FILTER,
        DB_FLOOR,
        DISPLAY_SECONDS,
        FFT_SIZE,
        REFRESH_INTERVAL_MS,
        SPECTRUM_HISTORY,
    )
    from .audio_controls import MonitorControlPanel
    from .audio_plots import MonitorPlots
    from .audio_processing import (
        float32_to_int16_bytes,
        load_audio_file,
        spectrum_dbfs,
    )
except ImportError:
    from audio_constants import (
        AUDIO_FILE_FILTER,
        DB_FLOOR,
        DISPLAY_SECONDS,
        FFT_SIZE,
        REFRESH_INTERVAL_MS,
        SPECTRUM_HISTORY,
    )
    from audio_controls import MonitorControlPanel
    from audio_plots import MonitorPlots
    from audio_processing import (
        float32_to_int16_bytes,
        load_audio_file,
        spectrum_dbfs,
    )


class AudioMonitor(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("Audio File Spectrum Monitor")
        self.resize(1280, 760)

        self.audio_data = np.empty(0, dtype=np.float32)
        self.sample_rate = 48000
        self.file_duration = 0.0
        self.window_name = "Hann"
        self.playing = False

        self.buffer_size = int(48000 * DISPLAY_SECONDS)
        self.buffer = np.zeros(self.buffer_size, dtype=np.float32)
        self.time_axis = self._make_time_axis()
        self.spectrogram = np.full(
            (SPECTRUM_HISTORY, FFT_SIZE // 2 + 1),
            DB_FLOOR,
            dtype=np.float32,
        )

        self.controls = MonitorControlPanel()
        self.plots = MonitorPlots()

        central = QWidget()
        self.setCentralWidget(central)
        layout = QHBoxLayout(central)
        layout.addWidget(self.controls, 0)
        layout.addWidget(self.plots, 1)

        self.controls.open_button.clicked.connect(self.open_audio_file)
        self.controls.play_button.clicked.connect(self.toggle_playback)
        self.controls.clear_button.clicked.connect(self.clear_data)
        self.controls.export_button.clicked.connect(self.choose_export_path)
        self.controls.window_changed.connect(self.set_window_name)
        self.controls.position_slider.sliderPressed.connect(self._on_slider_pressed)
        self.controls.position_slider.sliderReleased.connect(self._on_slider_released)

        self.timer = QtCore.QTimer(self)
        self.timer.timeout.connect(self._on_timer_tick)
        self.timer.start(REFRESH_INTERVAL_MS)

        self._seeking = False
        self._audio_pcm = QByteArray()
        self._audio_buffer: QBuffer | None = None
        self._audio_sink: QAudioSink | None = None
        self._audio_format: QAudioFormat | None = None
        self._audio_start_sample: int = 0
        self._output_device = QMediaDevices(self).defaultAudioOutput()

    def _play_position(self) -> int:
        if self._audio_sink is None:
            return self._audio_start_sample

        usecs = self._audio_sink.processedUSecs()
        samples_played = int(usecs * self.sample_rate / 1_000_000)
        pos = self._audio_start_sample + samples_played
        return min(pos, len(self.audio_data))

    def open_audio_file(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Open audio file",
            "",
            AUDIO_FILE_FILTER,
        )
        if not path:
            return

        try:
            data, sample_rate, name = load_audio_file(path)
        except Exception as exc:
            self.controls.set_status(f"Failed to load file: {exc}")
            return

        self._release_audio_sink()

        self.audio_data = data.astype(np.float32, copy=False)
        self.sample_rate = sample_rate
        self.file_duration = float(len(self.audio_data)) / max(1, sample_rate)
        self._audio_start_sample = 0
        self.playing = False

        self._audio_pcm = QByteArray(float32_to_int16_bytes(self.audio_data))
        self._audio_buffer = QBuffer(self._audio_pcm, self)
        self._audio_buffer.open(QIODevice.OpenModeFlag.ReadOnly)

        fmt = QAudioFormat()
        fmt.setSampleRate(self.sample_rate)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        self._audio_format = fmt

        self.configure_buffers(self.sample_rate, reset=True)
        self.controls.set_file_info(name, self.file_duration, self.sample_rate)
        self.controls.set_position(0.0)
        self.controls.set_playing(False)
        self.controls.position_slider.setEnabled(True)
        self.controls.set_status(
            f"Loaded: {name}  |  "
            f"{self.file_duration:.1f} s  |  "
            f"{self.sample_rate} Hz  |  "
            f"{len(self.audio_data):,} samples"
        )
        self.update_views()

    def _on_timer_tick(self) -> None:
        if self.playing and self.audio_data.size > 0:
            current_pos = self._play_position()
            start = max(0, current_pos - FFT_SIZE)
            end = min(len(self.audio_data), current_pos)
            if end > start:
                chunk = self.audio_data[start:end]
                self._append_frame(chunk)

            if current_pos >= len(self.audio_data):
                self.playing = False
                self._release_audio_sink()
                self.controls.set_playing(False)
                self.controls.set_status("Playback finished.")

        self.update_views()

    def _append_frame(self, samples: np.ndarray) -> None:
        count = min(samples.size, self.buffer_size)
        self.buffer[:-count] = self.buffer[count:]
        self.buffer[-count:] = samples[-count:]

    def toggle_playback(self) -> None:
        if self.audio_data.size == 0:
            self.controls.set_status("No audio file loaded.")
            return

        if self.playing:
            self._pause_audio()
        else:
            self._start_audio()

        self.controls.set_playing(self.playing)

    def _start_audio(self) -> None:
        self._release_audio_sink()

        if self._audio_buffer is None or self._audio_format is None:
            return

        if self._play_position() >= len(self.audio_data):
            self._audio_start_sample = 0
            self.clear_data()

        byte_pos = self._audio_start_sample * 2
        self._audio_buffer.seek(byte_pos)

        self._audio_sink = QAudioSink(self._output_device, self._audio_format, self)
        self._audio_sink.stateChanged.connect(self._on_audio_state_changed)
        self._audio_sink.start(self._audio_buffer)
        self.playing = True
        self.controls.set_status("Playing...")

    def _pause_audio(self) -> None:
        if self._audio_sink is not None:
            self._audio_start_sample = self._play_position()
            self._audio_sink.suspend()
        self.playing = False
        self.controls.set_status("Playback paused.")

    def _release_audio_sink(self) -> None:
        if self._audio_sink is not None:
            try:
                self._audio_sink.stateChanged.disconnect(self._on_audio_state_changed)
            except (RuntimeError, TypeError):
                pass
            self._audio_sink.stop()
            self._audio_sink.deleteLater()
            self._audio_sink = None

    def _on_audio_state_changed(self, state: QAudio.State) -> None:
        if state == QAudio.State.IdleState:
            self.playing = False
            self._release_audio_sink()
            self.controls.set_playing(False)
            self.controls.set_status("Playback finished.")
        elif state == QAudio.State.StoppedState:
            if self._audio_sink is not None:
                error = self._audio_sink.error()
                if error != QAudio.Error.NoError:
                    self.controls.set_status(f"Audio error: {error.name}")

    def _on_slider_pressed(self) -> None:
        self._seeking = True
        if self.playing:
            self._pause_audio()

    def _on_slider_released(self) -> None:
        if self.audio_data.size == 0:
            self._seeking = False
            return

        fraction = self.controls.position_slider.value() / 1000.0
        self._audio_start_sample = int(fraction * len(self.audio_data))
        self._audio_start_sample = min(
            self._audio_start_sample, len(self.audio_data) - 1
        )

        self.clear_buffer()
        lookback = min(self.buffer_size, self._audio_start_sample)
        if lookback > 0:
            self._append_frame(
                self.audio_data[
                    self._audio_start_sample - lookback : self._audio_start_sample
                ]
            )

        self._seeking = False
        self.controls.set_status(
            f"Seeked to {fraction * self.file_duration:.1f} s"
        )

    def clear_buffer(self) -> None:
        self.buffer[:] = 0.0
        self.spectrogram[:] = DB_FLOOR

    def configure_buffers(self, sample_rate: int, reset: bool = False) -> None:
        sample_rate = max(1, sample_rate)
        if sample_rate == self.sample_rate and self.buffer.size and not reset:
            return

        self.sample_rate = sample_rate
        self.buffer_size = max(FFT_SIZE, int(sample_rate * DISPLAY_SECONDS))
        self.buffer = np.zeros(self.buffer_size, dtype=np.float32)
        self.time_axis = self._make_time_axis()
        self.spectrogram = np.full(
            (SPECTRUM_HISTORY, FFT_SIZE // 2 + 1),
            DB_FLOOR,
            dtype=np.float32,
        )

    def _make_time_axis(self) -> np.ndarray:
        samples = np.arange(self.buffer_size, dtype=np.float32)
        return (samples - (self.buffer_size - 1)) / self.sample_rate

    def update_views(self) -> None:
        current_pos = self._play_position()

        if self.audio_data.size > 0 and not self._seeking:
            fraction = current_pos / len(self.audio_data)
            self.controls.set_position(fraction)

        self.plots.set_time_data(self.time_axis, self.buffer)

        frame = self.latest_fft_frame()
        frequencies, levels_dbfs = spectrum_dbfs(
            frame,
            self.window_name,
            self.sample_rate,
        )
        self.plots.set_frequency_data(frequencies, levels_dbfs, self.sample_rate)

        self.spectrogram[:-1] = self.spectrogram[1:]
        self.spectrogram[-1] = levels_dbfs
        self.plots.set_spectrogram(self.spectrogram, self.sample_rate)

        rms = float(np.sqrt(np.mean(frame ** 2)))
        level = 20.0 * np.log10(max(rms, 10 ** (DB_FLOOR / 20)))
        self.controls.set_level(level)

    def latest_fft_frame(self) -> np.ndarray:
        if self.buffer_size >= FFT_SIZE:
            return self.buffer[-FFT_SIZE:].astype(np.float32, copy=True)

        frame = np.zeros(FFT_SIZE, dtype=np.float32)
        frame[-self.buffer_size :] = self.buffer
        return frame

    def set_window_name(self, window_name: str) -> None:
        self.window_name = window_name

    def clear_data(self) -> None:
        self.clear_buffer()
        self._audio_start_sample = 0
        self.controls.set_position(0.0)
        self.update_views()
        self.controls.set_status("Cleared.")

    def choose_export_path(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export audio buffer",
            "audio_buffer.csv",
            "CSV files (*.csv)",
        )
        if path:
            self.export_buffer(Path(path))

    def export_buffer(self, path: Path) -> None:
        times = self.time_axis
        sample_numbers = np.arange(len(self.buffer))
        data = np.column_stack([sample_numbers, times, self.buffer])
        np.savetxt(
            path,
            data,
            delimiter=",",
            header="sample,time_seconds,value",
            comments="",
        )

    def closeEvent(self, event) -> None:
        self._release_audio_sink()
        super().closeEvent(event)
