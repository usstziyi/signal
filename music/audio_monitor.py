"""Entry point for the PyQtGraph audio file monitor."""

from pathlib import Path
import sys

from PySide6.QtWidgets import QApplication

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from audio_app import AudioMonitor
else:
    from .audio_app import AudioMonitor

def main() -> None:
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Audio File Spectrum Monitor")
    app.setStyle("Fusion")
    window = AudioMonitor()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
