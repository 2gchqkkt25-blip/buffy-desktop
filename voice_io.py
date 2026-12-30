"""Microphone listening (speech-to-text) and Windows text-to-speech for Buffy Desktop.

The connector stays request/response: `listen` blocks until the user stops
speaking and returns the transcript, then Buffy decides what to do. `speak`
reads Buffy's reply aloud through SAPI and returns when done.
"""
from __future__ import annotations

from collections import deque
import threading
import time

SAMPLE_RATE = 16000
BLOCK_MS = 50
MIN_THRESHOLD = 0.008


def _config():
    try:
        from desktop_state import load_voice_settings
        return load_voice_settings()
    except Exception:
        return {
            'stt_model': 'base.en',
            'language': 'en',
            'input_device': None,
            'tts_voice': None,
            'tts_rate': 0,
            'tts_volume': 100,
        }


# ---------------------------------------------------------------------------
# Speech-to-text
# ---------------------------------------------------------------------------

_models = {}
_model_lock = threading.Lock()


def _get_model(name: str):
    with _model_lock:
        model = _models.get(name)
        if model is not None:
            return model
        try:
            from faster_whisper import WhisperModel
        except ImportError as error:
            raise RuntimeError(
                'Voice input needs faster-whisper. Run setup again: py -3.13 setup_local.py'
            ) from error
        try:
            model = WhisperModel(name, device='cpu', compute_type='int8')
        except Exception as error:
            raise RuntimeError(
                f'Could not load the speech-to-text model {name!r}: {error}. '
                'The first use needs internet access to download the model.'
            ) from error
        _models[name] = model
        return model


def listen_blocking(*, timeout_s: float = 20.0, silence_s: float = 1.2,
                    max_s: float = 30.0, model_name: str | None = None,
                    language: str | None = None, should_abort=None) -> dict:
    """Record from the default microphone until the user stops talking.

    Returns {'status': 'ok' | 'timeout' | 'no_speech' | 'interrupted', ...}.
    """
    try:
        import numpy as np
        import sounddevice as sd
    except ImportError as error:
        raise RuntimeError(
            'Voice input needs sounddevice and numpy. Run setup again: py -3.13 setup_local.py'
        ) from error

    settings = _config()
    model_name = model_name or settings.get('stt_model') or 'base.en'
    if language is None:
        language = settings.get('language') or 'en'
    if str(language).casefold() in {'', 'auto', 'none'}:
        language = None
    device = settings.get('input_device')

    block = int(SAMPLE_RATE * BLOCK_MS / 1000)
    noise = 0.003
    preroll = deque(maxlen=6)
    frames: list = []
    speech_started = False
    started = time.monotonic()
    speech_started_at = 0.0
    last_voice_at = 0.0

    try:
        stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype='float32',
                                blocksize=block, device=device)
        stream.start()
    except Exception as error:
        raise RuntimeError(
            f'Microphone input failed: {error}. Check the microphone and the '
            '"input_device" setting in config.json.'
        ) from error

    try:
        while True:
            if should_abort is not None and should_abort():
                return {'status': 'interrupted', 'text': ''}
            data, _ = stream.read(block)
            samples = np.asarray(data, dtype=np.float32).reshape(-1)
            rms = float(np.sqrt(np.mean(samples * samples))) if samples.size else 0.0
            now = time.monotonic()
            voiced = rms > max(MIN_THRESHOLD, noise * 4.0)
            if not speech_started:
                if voiced:
                    speech_started = True
                    speech_started_at = now
                    last_voice_at = now
                    frames = list(preroll)
                    frames.append(samples.copy())
                else:
                    preroll.append(samples.copy())
                    noise = 0.98 * noise + 0.02 * min(rms, 0.05)
                    if now - started >= timeout_s:
                        return {'status': 'timeout', 'text': ''}
                continue
            frames.append(samples.copy())
            if voiced:
                last_voice_at = now
            if (now - last_voice_at >= silence_s) or (now - speech_started_at >= max_s):
                break
    finally:
        try:
            stream.stop()
            stream.close()
        except Exception:
            pass

    audio = np.concatenate(frames) if frames else np.zeros(0, dtype=np.float32)
    if audio.size < SAMPLE_RATE * 0.15:
        return {'status': 'no_speech', 'text': ''}

    model = _get_model(model_name)
    try:
        segments, _info = model.transcribe(
            audio, language=language, beam_size=1,
            condition_on_previous_text=False,
        )
        text = ' '.join(segment.text.strip() for segment in segments).strip()
    except Exception as error:
        raise RuntimeError(f'Speech recognition failed: {error}') from error
    if not text:
        return {'status': 'no_speech', 'text': ''}
    return {'status': 'ok', 'text': text,
            'duration_s': round(audio.size / SAMPLE_RATE, 1)}


# ---------------------------------------------------------------------------
# Text-to-speech
# ---------------------------------------------------------------------------

def speak_blocking(text: str, *, rate: int | None = None, volume: int | None = None,
                   should_abort=None) -> str:
    """Read `text` aloud with Windows SAPI. Returns 'ok' or 'interrupted'."""
    try:
        import pythoncom
        import win32com.client
    except ImportError as error:
        raise RuntimeError('Text-to-speech needs pywin32. Run setup again.') from error

    settings = _config()
    if rate is None:
        rate = settings.get('tts_rate', 0)
    if volume is None:
        volume = settings.get('tts_volume', 100)
    rate = max(-10, min(10, int(rate)))
    volume = max(0, min(100, int(volume)))
    voice_name = settings.get('tts_voice')

    pythoncom.CoInitialize()
    try:
        try:
            voice = win32com.client.Dispatch('SAPI.SpVoice')
        except Exception as error:
            raise RuntimeError(f'Windows text-to-speech is unavailable: {error}') from error
        if voice_name:
            try:
                for token in voice.GetVoices():
                    if str(voice_name).casefold() in token.GetDescription().casefold():
                        voice.Voice = token
                        break
            except Exception:
                pass
        voice.Rate = rate
        voice.Volume = volume
        # SVSFlagsAsync = 1 so the loop can stop speech when the user pauses.
        voice.Speak(text, 1)
        while not voice.WaitUntilDone(50):
            if should_abort is not None and should_abort():
                try:
                    voice.Speak('', 3)  # SVSFPurgeBeforeSpeak
                except Exception:
                    pass
                return 'interrupted'
        return 'ok'
    finally:
        pythoncom.CoUninitialize()
