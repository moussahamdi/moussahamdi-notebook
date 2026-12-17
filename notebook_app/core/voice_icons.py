"""Distinctive visual icon pool for Voice Notes (accessibility for non-readers).

Each voice note automatically receives a bold, concrete, easily memorable
everyday picture icon so users who cannot read or write can recognize and
replay their recordings at a glance.
"""

from __future__ import annotations

import hashlib
import random
from typing import Iterable

# 56 bold, concrete, visually distinct everyday symbols (plants, animals, tools,
# vehicles, nature, buildings, everyday objects). Kept identical between Desktop and Mobile.
VOICE_NOTE_ICONS: tuple[str, ...] = (
    "🌻", "🌴", "🍎", "🍋", "🍉", "🍇", "🌽", "🌾",
    "🐓", "🐄", "🐑", "🐪", "🐴", "🐝", "🐟", "🦅",
    "🚜", "🚛", "🚗", "🚲", "⛵", "✈️", "🏠", "⛺",
    "🕌", "🏭", "🔨", "🔧", "🪓", "🪜", "🪣", "🔑",
    "💡", "🔦", "🧭", "⏰", "☎️", "📻", "🥁", "🎒",
    "🧰", "🧲", "🔋", "☀️", "🌙", "⭐", "🌧️", "🔥",
    "💧", "🏔️", "⚽", "🎁", "🎈", "👑", "💎", "🪴",
)


def pick_random_voice_icon(
    avoid: Iterable[str] = (),
    rng: random.Random | None = None,
) -> str:
    """Pick a random distinctive icon, avoiding recently used icons when possible."""
    avoid_set = {str(x).strip() for x in avoid if str(x).strip()}
    candidates = [ic for ic in VOICE_NOTE_ICONS if ic not in avoid_set]
    if not candidates:
        candidates = list(VOICE_NOTE_ICONS)
    chooser = rng or random
    return chooser.choice(candidates)


def fallback_voice_icon(seed: int | str | None) -> str:
    """Deterministic visual icon fallback for legacy audio clips with no stored icon."""
    raw = str(seed if seed is not None else "0").encode("utf-8", errors="ignore")
    idx = int(hashlib.sha256(raw).hexdigest()[:8], 16) % len(VOICE_NOTE_ICONS)
    return VOICE_NOTE_ICONS[idx]
