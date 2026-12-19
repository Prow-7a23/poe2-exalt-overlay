"""Zero-dependency value-tier classification and non-blocking Windows chime alerts.

Avoids QtMultimedia intentionally for Windows executable size and AV hygiene.
"""

from __future__ import annotations

import math
import sys
import threading

from .models import CurrencyRates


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


def _beep_sequence(tones: list[tuple[int, int]]) -> None:
    try:
        import winsound  # type: ignore[import-not-found]
    except Exception:
        return
    for freq_hz, dur_ms in tones:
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
