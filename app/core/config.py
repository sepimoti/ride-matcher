from __future__ import annotations

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
DEFAULT_DB_PATH = Path(os.getenv("RIDE_MATCHER_DB_PATH", BASE_DIR / "ride_matcher.db"))
