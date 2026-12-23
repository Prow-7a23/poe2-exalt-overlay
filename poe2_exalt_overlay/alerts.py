"""Zero-dependency value-tier classification and non-blocking Windows chime alerts.

Avoids QtMultimedia intentionally for Windows executable size and AV hygiene.
"""

from __future__ import annotations

import array
import functools
import math
import struct
import sys
import threading

from .models import CurrencyRates

_LIVE_SOUND_LOCK = threading.Lock()
_ACTIVE_LIVE_WAV: bytes | None = None
_FALLBACK_STOP_EVENT = threading.Event()


def classify_value_tier(
    exalted_value: float,
    rates: CurrencyRates | None = None,
    *,
    mid_ex: float = 15.0,
    high_div: float = 1.0,
) -> int:
    """Classify an item's exalted value into an alert tier.

    Returns:
      - ``0``: quiet (below threshold or invalid)
      - ``1``: mid-value hit (``>= mid_ex``)
      - ``2``: jackpot hit (``>= high_div * rates.exalted_per_divine`` when rate is known)
    """
    try:
        val = float(exalted_value)
    except (TypeError, ValueError):
        return 0
    if not math.isfinite(val) or val <= 0.0:
        return 0

    try:
        div_rate = float(rates.exalted_per_divine) if rates is not None else 0.0
    except (TypeError, ValueError):
        div_rate = 0.0

    if math.isfinite(div_rate) and div_rate > 0.0 and high_div > 0.0:
        if val >= float(high_div) * div_rate:
            return 2

    if mid_ex > 0.0 and val >= float(mid_ex):
        return 1

    return 0


def _beep_sequence(tones: list[tuple[int, int]], stop_event: threading.Event | None = None) -> None:
    try:
        import winsound  # type: ignore[import-not-found]
    except Exception:
        return
    for freq_hz, dur_ms in tones:
        if stop_event is not None and stop_event.is_set():
            break
        try:
            winsound.Beep(int(freq_hz), int(dur_ms))
        except Exception:
            break


def play_value_chime(
    tier: int,
    *,
    enabled: bool = True,
    volume: float = 0.8,
) -> None:
    """Play a crisp non-blocking audio chime on Windows; clean no-op elsewhere.

    - ``tier == 1``: short warm single beep
    - ``tier >= 2``: 2-note ascending jackpot chime
    """
    if not enabled or tier <= 0 or volume <= 0.0:
        return
    if sys.platform != "win32":
        return

    # Clamp volume strictly; winsound.Beep has no gain API so <=0 mutes above
    # and higher volume subtly extends tone sustain for crispness.
    vol = max(0.0, min(1.0, float(volume)))
    scale = 0.85 + 0.30 * vol
    if tier >= 2:
        tones = [
            (659, int(round(95 * scale))),
            (988, int(round(155 * scale))),
        ]
    else:
        tones = [(587, int(round(85 * scale)))]

    thread = threading.Thread(
        target=_beep_sequence,
        args=(tones,),
        name="poe2-value-chime",
        daemon=True,
    )
    thread.start()


@functools.lru_cache(maxsize=8)
def _build_live_drop_wav_cached(dur_r: float, vol_r: float, sample_rate: int) -> bytes:
    n_samples = max(1, int(round(dur_r * sample_rate)))
    if vol_r <= 0.0:
        data_bytes = n_samples * 2
        hdr = struct.pack(
            "<4sI4s4sIHHIIHH4sI",
            b"RIFF",
            36 + data_bytes,
            b"WAVE",
            b"fmt ",
            16,
            1,
            1,
            sample_rate,
            sample_rate * 2,
            2,
            16,
            b"data",
            data_bytes,
        )
        return hdr + (b"\x00\x00" * n_samples)

    # 3 ascending harmonic crystal-bell phrases spanning 3.0s (cuts through PoE 2 SFX cleanly)
    base_notes: tuple[tuple[float, float, float, float], ...] = (
        # (start_s, dur_s, freq_hz, decay_tau_s)
        (0.00, 0.24, 587.33, 0.20),
        (0.16, 0.24, 880.00, 0.20),
        (0.32, 0.66, 1174.66, 0.36),
        (1.00, 0.24, 659.25, 0.20),
        (1.16, 0.24, 987.77, 0.20),
        (1.32, 0.66, 1318.51, 0.36),
        (2.00, 0.22, 739.99, 0.20),
        (2.15, 0.24, 1174.66, 0.20),
        (2.30, 0.70, 1479.98, 0.36),
    )
    scale = dur_r / 3.0
    buf = [0.0] * n_samples
    two_pi = 2.0 * math.pi
    attack_s = 0.008
    release_s = 0.025

    for t0, note_dur, freq, tau_d in base_notes:
        s0 = t0 * scale
        nd = max(0.04, note_dur * scale)
        i0 = max(0, int(round(s0 * sample_rate)))
        i1 = min(n_samples, int(round((s0 + nd) * sample_rate)))
        td = max(0.05, tau_d * scale)
        for idx in range(i0, i1):
            tau = (idx - i0) / sample_rate
            a_atk = min(1.0, tau / attack_s)
            a_dec = math.exp(-tau / td)
            a_rel = min(1.0, (nd - tau) / release_s)
            env = a_atk * a_dec * a_rel
            w = two_pi * freq * tau
            buf[idx] += env * (
                0.62 * math.sin(w)
                + 0.25 * math.sin(2.0 * w) * math.exp(-2.5 * tau)
                + 0.13 * math.sin(3.0 * w) * math.exp(-5.0 * tau)
            )

    peak = max(1e-9, max(abs(x) for x in buf))
    amp = 0.90 * vol_r * 32767.0 / peak
    fade_samples = min(n_samples, int(round(0.015 * sample_rate)))
    fade_start = n_samples - fade_samples

    pcm = array.array("h")
    for idx, sample in enumerate(buf):
        val = sample * amp
        if idx >= fade_start and fade_samples > 0:
            frac = (n_samples - 1 - idx) / max(1, fade_samples - 1)
            val *= 0.5 * (1.0 - math.cos(math.pi * frac))
        if val > 32767.0:
            val = 32767.0
        elif val < -32768.0:
            val = -32768.0
        pcm.append(int(round(val)))
    if sys.byteorder != "little":
        pcm.byteswap()

    pcm_bytes = pcm.tobytes()
    data_bytes = len(pcm_bytes)
    header = struct.pack(
        "<4sI4s4sIHHIIHH4sI",
        b"RIFF",
        36 + data_bytes,
        b"WAVE",
        b"fmt ",
        16,
        1,
        1,
        sample_rate,
        sample_rate * 2,
        2,
        16,
        b"data",
        data_bytes,
    )
    return header + pcm_bytes


def build_live_drop_wav(
    duration_s: float = 3.0,
    *,
    volume: float = 0.85,
    sample_rate: int = 22050,
) -> bytes:
    """Synthesize a crisp multi-phrase RIFF/WAVE PCM16 mono alert with zero external assets."""
    if not math.isfinite(duration_s) or duration_s <= 0.0:
        return b""
    if not math.isfinite(volume):
        return b""
    dur = max(0.1, min(10.0, float(duration_s)))
    vol = max(0.0, min(1.0, float(volume)))
    sr = max(8000, min(48000, int(sample_rate)))
    return _build_live_drop_wav_cached(round(dur, 2), round(vol, 2), sr)


def play_live_drop_alert(
    *,
    duration_s: float = 3.0,
    enabled: bool = True,
    volume: float = 0.85,
) -> bool:
    """Play a non-blocking 3-second audio alert on Windows; safe no-op elsewhere."""
    global _ACTIVE_LIVE_WAV, _FALLBACK_STOP_EVENT
    if not enabled or volume <= 0.0 or duration_s <= 0.0:
        return False
    if sys.platform != "win32":
        return False

    try:
        import winsound  # type: ignore[import-not-found]
    except Exception:
        return False

    wav = build_live_drop_wav(duration_s=duration_s, volume=volume)
    if not wav:
        return False

    with _LIVE_SOUND_LOCK:
        _FALLBACK_STOP_EVENT.set()
        _ACTIVE_LIVE_WAV = wav
        try:
            flags = (
                getattr(winsound, "SND_MEMORY", 0x0004)
                | getattr(winsound, "SND_ASYNC", 0x0001)
                | getattr(winsound, "SND_NODEFAULT", 0x0002)
            )
            winsound.PlaySound(wav, flags)
            return True
        except Exception:
            stop_evt = threading.Event()
            _FALLBACK_STOP_EVENT = stop_evt

    # Fallback: cancellable ascending Beep sequence spanning ~3s
    tones = [
        (587, 160),
        (880, 160),
        (1175, 280),
        (659, 160),
        (988, 160),
        (1319, 280),
        (740, 160),
        (1175, 160),
        (1480, 320),
    ]
    thread = threading.Thread(
        target=_beep_sequence,
        args=(tones, stop_evt),
        name="poe2-live-drop-alert",
        daemon=True,
    )
    thread.start()
    return True


def stop_live_drop_alert() -> None:
    """Immediately silence any active live-drop WAV or fallback Beep playback."""
    global _ACTIVE_LIVE_WAV
    _FALLBACK_STOP_EVENT.set()
    if sys.platform != "win32":
        return
    with _LIVE_SOUND_LOCK:
        try:
            import winsound  # type: ignore[import-not-found]

            winsound.PlaySound(None, 0)
        except Exception:
            pass
        _ACTIVE_LIVE_WAV = None
