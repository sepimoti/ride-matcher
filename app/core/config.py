from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = Path(os.getenv("RIDE_MATCHER_DB_PATH", BASE_DIR / "ride_matcher.db"))

DEFAULT_MAX_DETOUR_PCT = 25.0
IMMEDIATE_ACCEPT_SCORE = 120.0
URGENCY_REMAINING_SEC = 10.0
QUEUE_SWEEP_INTERVAL_SEC = 0.5
