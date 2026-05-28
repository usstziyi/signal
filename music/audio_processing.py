import numpy as np
import soundfile as sf
from scipy.signal import welch

try:
    from .audio_constants import DB_FLOOR, FFT_SIZE
except ImportError:
    from audio_constants import DB_FLOOR, FFT_SIZE


_WINDOW_MAP = {
    "Hann": "hann",
    "Hamming": "hamming",
    "Rectangular": "boxcar",
}


def load_audio_file(file_path: str) -> tuple[np.ndarray, int, str]:
    data, sample_rate = sf.read(file_path, dtype="float32", always_2d=False)
    if data.ndim == 2:
        data = data.mean(axis=1)
    if data.dtype != np.float32:
        data = data.astype(np.float32)
    max_val = float(np.abs(data).max())
    if max_val > 1.0:
        data = data / max_val
    name = file_path.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return data, sample_rate, name


def float32_to_int16_bytes(data: np.ndarray) -> bytes:
    clamped = np.clip(data, -1.0, 1.0)
    int16_data = (clamped * 32767.0).astype(np.int16)
    return int16_data.tobytes()


def analysis_window(window_name: str) -> np.ndarray:
    if window_name == "Hann":
        return np.hanning(FFT_SIZE).astype(np.float32)
    if window_name == "Hamming":
        return np.hamming(FFT_SIZE).astype(np.float32)
    return np.ones(FFT_SIZE, dtype=np.float32)


def spectrum_dbfs(
    frame: np.ndarray,
    window_name: str,
    sample_rate: int,
) -> tuple[np.ndarray, np.ndarray]:
    scipy_window = _WINDOW_MAP.get(window_name, "hann")
    frequencies, psd = welch(
        frame,
        fs=sample_rate,
        window=scipy_window,
        nperseg=FFT_SIZE,
        noverlap=FFT_SIZE // 2,
        scaling="spectrum",
    )
    levels_dbfs = 20.0 * np.log10(np.maximum(psd, 10 ** (DB_FLOOR / 20)))
    return frequencies, levels_dbfs
