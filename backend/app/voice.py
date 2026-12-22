import io
import logging
import os
import tempfile
import time
import wave
from pathlib import Path
from threading import Lock


logger = logging.getLogger(__name__)

WHISPER_MODEL = os.getenv("JARVIS_WHISPER_MODEL", "tiny.en")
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
_transcription_lock = Lock()
_piper_voice = None
_piper_lock = Lock()
_piper_warmed = False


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
            samples.extend(
                output.to_ndarray().reshape(-1)
                for output in resampler.resample(frame)
            )
        samples.extend(
            output.to_ndarray().reshape(-1)
            for output in resampler.resample(None)
        )

    if not samples:
        return np.array([], dtype=np.float32)
    return np.concatenate(samples).astype(np.float32, copy=False)


def _get_whisper_model():
    global _whisper_model
    with _whisper_lock:
        if _whisper_model is None:
            from faster_whisper import WhisperModel

            started_at = time.perf_counter()
            _whisper_model = WhisperModel(
                WHISPER_MODEL,
                device="cpu",
                compute_type=WHISPER_COMPUTE_TYPE,
                cpu_threads=min(4, max(1, os.cpu_count() or 1)),
                num_workers=1,
            )
            logger.info(
                "voice_whisper_model_loaded model=%s duration_ms=%.1f",
                WHISPER_MODEL,
                (time.perf_counter() - started_at) * 1000,
            )
    return _whisper_model


def warmup_transcription() -> None:
    _get_whisper_model()


def transcribe_audio(audio: bytes, suffix: str = ".webm") -> str:
    if not audio:
        raise ValueError("Audio recording is empty")

    with tempfile.NamedTemporaryFile(suffix=suffix, delete=False) as audio_file:
        audio_file.write(audio)
        audio_path = Path(audio_file.name)

    try:
        decode_started_at = time.perf_counter()
        audio_samples = _decode_audio(audio_path)
        decode_ms = (time.perf_counter() - decode_started_at) * 1000
        inference_started_at = time.perf_counter()
        with _transcription_lock:
            segments, _ = _get_whisper_model().transcribe(
                audio_samples,
                beam_size=1,
                vad_filter=True,
                vad_parameters={
                    "min_silence_duration_ms": 500,
                    "speech_pad_ms": 120,
                },
            )
            transcript = " ".join(
                segment.text.strip() for segment in segments
            ).strip()
        logger.info(
            "voice_transcription_completed model=%s audio_ms=%.1f decode_ms=%.1f inference_ms=%.1f",
            WHISPER_MODEL,
            len(audio_samples) / 16,
            decode_ms,
            (time.perf_counter() - inference_started_at) * 1000,
        )
        return transcript
    finally:
        audio_path.unlink(missing_ok=True)


def _get_piper_voice():
    from piper import PiperVoice

    global _piper_voice
    model_path = Path(PIPER_MODEL_PATH)
    if not PIPER_MODEL_PATH or not model_path.is_file():
        raise FileNotFoundError(
            "Piper voice model is not configured. Set JARVIS_PIPER_MODEL to a local .onnx voice file."
        )
    if _piper_voice is None:
        started_at = time.perf_counter()
        _piper_voice = PiperVoice.load(str(model_path))
        logger.info(
            "voice_piper_model_loaded duration_ms=%.1f",
            (time.perf_counter() - started_at) * 1000,
        )
    return _piper_voice


def warmup_speech() -> None:
    global _piper_warmed
    with _piper_lock:
        voice = _get_piper_voice()
        if not _piper_warmed:
            with wave.open(io.BytesIO(), "wb") as wav_file:
                voice.synthesize_wav("Ready.", wav_file)
            _piper_warmed = True


def synthesize_speech(text: str) -> bytes:
    started_at = time.perf_counter()

    output = io.BytesIO()
    with _piper_lock:
        voice = _get_piper_voice()
        with wave.open(output, "wb") as wav_file:
            voice.synthesize_wav(text, wav_file)
    result = output.getvalue()
    logger.info(
        "voice_synthesis_completed chars=%d duration_ms=%.1f audio_bytes=%d",
        len(text),
        (time.perf_counter() - started_at) * 1000,
        len(result),
    )
    return result
