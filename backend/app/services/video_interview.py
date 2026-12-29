# pyrefly: ignore [missing-import]
import re
from datetime import datetime
from functools import lru_cache
from threading import BoundedSemaphore, Lock
from app.assessment_capacity import SPEECH_WORKERS

from app import models


def end_session(
    session: models.VideoInterview, now: datetime | None = None
) -> bool:
    """Mark the video interview session as completed (idempotent).

    Returns True when the session actually transitioned from in_progress to
    completed; False when it was already completed so callers never overwrite
    the original ``ended_at``.
    """
    if session.status != models.AssessmentStatusEnum.in_progress:
        return False
    session.status = models.AssessmentStatusEnum.completed
    session.ended_at = now or datetime.utcnow()
    return True


def apply_device_state(
    session: models.VideoInterview,
    camera_enabled: bool,
    microphone_enabled: bool,
) -> None:
    """Persist the candidate's current camera/microphone toggle state.

    Mirrors the device state synced from the room so a resumed session can
    restart with the same toggles.
    """
    session.camera_enabled = bool(camera_enabled)
    session.microphone_enabled = bool(microphone_enabled)


def session_duration_seconds(
    session: models.VideoInterview, now: datetime | None = None
) -> int:
    """Elapsed time of the session in whole seconds.

    For a live session this grows until ended_at is set; for a completed
    session it is the final duration.
    """
    endpoint = session.ended_at or now or datetime.utcnow()
    delta = endpoint - session.started_at
    return max(0, int(delta.total_seconds()))

_speech_lock = Lock()
_speech_slots = BoundedSemaphore(SPEECH_WORKERS)
MAX_AUDIO_BYTES = 16_000 * 4 * 181


@lru_cache(maxsize=1)
def _speech_model():
    from faster_whisper import WhisperModel

    # Download the public model once on first use. Audio stays on this host.
    return WhisperModel("base.en", device="cpu", compute_type="int8", cpu_threads=2, num_workers=SPEECH_WORKERS)


def transcribe_audio(data: bytes) -> str:
    """Accept bounded mono 16 kHz float PCM, never the camera recording."""
    import numpy as np

    if not 16000 <= len(data) <= MAX_AUDIO_BYTES or len(data) % 4:
        raise ValueError("Record a spoken answer between one second and three minutes.")
    samples = np.frombuffer(data, dtype="<f4")
    if not np.isfinite(samples).all() or np.abs(samples).max() > 1.01:
        raise ValueError("Invalid audio. Record your answer again.")
    if np.abs(samples).max() < 0.002:
        raise ValueError("No sound detected. Check your microphone and try again.")
    with _speech_slots:
        # Initialize once on cold start, then let the model workers run concurrently.
        with _speech_lock:
            model = _speech_model()
        segments, _ = model.transcribe(
            samples.copy(), language="en", beam_size=3, vad_filter=True,
            condition_on_previous_text=False, vad_parameters={"min_silence_duration_ms": 600},
        )
        text = " ".join(s.text.strip() for s in segments if s.no_speech_prob < 0.8).strip()
    # A recording that stops mid-word can end in a run of symbols such as "// // //".
    text = re.sub(r"(?:(?:^|\s+)[^\w\s]+){3,}(?=\s|$)|(?:\s+[^\w\s]+)+$", "", text).strip()
    if not text:
        raise ValueError("No clear speech detected. Try speaking closer to the microphone.")
    return text
