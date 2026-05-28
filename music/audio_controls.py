import numpy as np
from PySide6 import QtCore
from PySide6.QtWidgets import (
    QComboBox,
    QLabel,
    QPushButton,
    QSlider,
    QVBoxLayout,
    QWidget,
)


class MonitorControlPanel(QWidget):
    window_changed = QtCore.Signal(str)
    position_changed = QtCore.Signal(float)

    def __init__(self) -> None:
        super().__init__()

        layout = QVBoxLayout(self)

        layout.addWidget(QLabel("Audio File"))
        self.open_button = QPushButton("Open File...")
        layout.addWidget(self.open_button)

        self.file_label = QLabel("No file loaded")
        self.file_label.setWordWrap(True)
        layout.addWidget(self.file_label)

        layout.addWidget(QLabel("Position"))
        self.position_slider = QSlider(QtCore.Qt.Orientation.Horizontal)
        self.position_slider.setRange(0, 1000)
        self.position_slider.setValue(0)
        self.position_slider.setEnabled(False)
        layout.addWidget(self.position_slider)

        layout.addWidget(QLabel("FFT window"))
        self.window_combo = QComboBox()
        self.window_combo.addItems(["Hann", "Hamming", "Rectangular"])
        layout.addWidget(self.window_combo)

        self.play_button = QPushButton("Play")
        layout.addWidget(self.play_button)

        self.clear_button = QPushButton("Clear")
        layout.addWidget(self.clear_button)

        self.export_button = QPushButton("Export Buffer CSV")
        layout.addWidget(self.export_button)

        self.status_label = QLabel("Ready — open an audio file to begin.")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.level_label = QLabel("Level: -inf dBFS")
        layout.addWidget(self.level_label)

        layout.addStretch(1)

        self.window_combo.currentTextChanged.connect(self.window_changed)

    def set_file_info(self, name: str, duration: float, sample_rate: int) -> None:
        self.file_label.setText(
            f"{name}\n"
            f"{duration:.1f} s, {sample_rate} Hz"
        )

    def set_position(self, fraction: float) -> None:
        self.position_slider.blockSignals(True)
        self.position_slider.setValue(int(fraction * 1000))
        self.position_slider.blockSignals(False)

    def set_playing(self, playing: bool) -> None:
        self.play_button.setText("Pause" if playing else "Play")

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def set_level(self, dbfs: float) -> None:
        if np.isfinite(dbfs):
            self.level_label.setText(f"Level: {dbfs:.1f} dBFS")
        else:
            self.level_label.setText("Level: -inf dBFS")
