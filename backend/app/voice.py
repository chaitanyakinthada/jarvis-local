import io
import os
import tempfile
import wave
from pathlib import Path
from threading import Lock


WHISPER_MODEL = os.getenv("JARVIS_WHISPER_MODEL", "base.en")
WHISPER_COMPUTE_TYPE = os.getenv("JARVIS_WHISPER_COMPUTE_TYPE", "int8")
DEFAULT_PIPER_MODEL_PATH = (
    Path(__file__).resolve().parents[2]
    / "data"
    / "piper"
    / "en_US-lessac-medium.onnx"
)
PIPER_MODEL_PATH = os.getenv("JARVIS_PIPER_MODEL", str(DEFAULT_PIPER_MODEL_PATH))

_whisper_model = None
_whisper_lock = Lock()
_piper_voice = None
_piper_lock = Lock()


def _decode_audio(audio_path: Path):
    import av
    import numpy as np

    resampler = av.audio.resampler.AudioResampler(
        format="flt",
        layout="mono",
        rate=16_000,
    )
    samples = []
    with av.open(str(audio_path)) as container:
        for frame in container.decode(audio=0):
            samples.extend(resampler.resample(frame))
        samples.extend(resampler.resample(None))

    if not samples:
        return np.array([], dtype=np.float32)
    return np.concatenate(
        [frame.to_ndarray().reshape(-1) for frame in samples],
    ).astype(np.float32)


def transcribe_audio(audio: bytes, suffix: str = ".webm") -> str:
    from faster_whisper import WhisperModel

    global _whisper_model
    if not audio:
        raise ValueError("Audio recording is empty")

    with _whisper_lock:
        if _whisper_model is None:
            _whisper_model = WhisperModel(
                WHISPER_MODEL,
                device="cpu",
                compute_type=WHISPER_COMPUTE_TYPE,
            )

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as audio_file:
        audio_file.write(audio)
        audio_path = Path(audio_file.name)

    try:
        segments, _ = _whisper_model.transcribe(
            _decode_audio(audio_path),
            beam_size=1,
            vad_filter=True,
        )
        return " ".join(segment.text.strip() for segment in segments).strip()
    finally:
        audio_path.unlink(missing_ok=True)


def synthesize_speech(text: str) -> bytes:
    from piper import PiperVoice

    model_path = Path(PIPER_MODEL_PATH)
    if not PIPER_MODEL_PATH or not model_path.is_file():
        raise FileNotFoundError(
            "Piper voice model is not configured. Set JARVIS_PIPER_MODEL to a local .onnx voice file."
        )

    global _piper_voice
    with _piper_lock:
        if _piper_voice is None:
            _piper_voice = PiperVoice.load(str(model_path))

    output = io.BytesIO()
    with wave.open(output, "wb") as wav_file:
        _piper_voice.synthesize_wav(text, wav_file)
    return output.getvalue()
