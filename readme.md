# ride-matcher

**ride-matcher** is a traffic-aware route planning and real-time ride-matching backend service built with **Python**, **FastAPI**, and **SQLite**.

It models city road networks as directed graphs with dynamic edge traffic factors, computes shortest or fastest routes, and matches compatible ride requests into shared trips while respecting per-rider detour limits, driving-time savings, and wait deadlines.

- **Tech Stack:** Python 3.11+, FastAPI, Uvicorn, Pydantic v2, SQLite, pytest
- **Context:** Backend Engineering Interview Assignment (Route Planning & Ride Matching)

## Features

- **Map Persistence & Validation:** Imports directed street graphs from JSON into SQLite with strict validation, idempotent re-imports, and persistence across restarts.
- **Traffic-Aware Routing:** Finds the nearest node via Euclidean distance (alphabetical tie-breaking) and computes shortest (`distance`) or fastest (`time`) paths using Dijkstra's algorithm on a consistent traffic snapshot.
- **Carpool Evaluation:** Evaluates all 4 valid pickup/dropoff orders, enforces per-rider detour limits, requires positive driving time savings and at least one shared edge, and ranks valid matches deterministically.
- **Concurrency-Safe Ride Queue:** Manages `WAITING`, `MATCHED`, and `EXPIRED` requests in memory with a controllable clock, background sweeper, two-threshold waiting policy, and atomic locking to prevent double-matching.

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate  # On Windows PowerShell: .venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Import Map

Import the sample map (or any valid JSON map with the same schema) into SQLite:

```bash
python -m app.cli import-map data/sample-map.json
```

Re-running this command is idempotent and keeps node/edge counts unchanged.

## Run Locally

```bash
uvicorn app.main:app --reload
```

Interactive Swagger documentation is available at `http://127.0.0.1:8000/docs`.

## Run Tests

```bash
pytest
```

## API Examples

### 1. Update Edge Traffic Factor (`PATCH /edges/{from}/{to}`)

```bash
curl -X PATCH http://127.0.0.1:8000/edges/B/C \
  -H "Content-Type: application/json" \
  -d '{"trafficFactor": 3}'
```

Response:

```json
{
  "from": "B",
  "to": "C",
  "distanceM": 180.0,
  "baseTimeSec": 60.0,
  "trafficFactor": 3.0
}
```

### 2. Compute Route (`POST /routes`)

```bash
curl -X POST http://127.0.0.1:8000/routes \
  -H "Content-Type: application/json" \
  -d '{"start": [8, 3], "destination": [297, 4], "optimize": "time"}'
```

Response (with `B -> C` traffic factor set to `3`):

```json
{
  "from": "A",
  "to": "D",
  "path": ["A", "B", "E", "C", "D"],
  "distanceM": 450.0,
  "timeSec": 220.0
}
```

### 3. Submit Ride Request (`POST /rides`)

```bash
curl -X POST http://127.0.0.1:8000/rides \
  -H "Content-Type: application/json" \
  -d '{"riderId": "maryam", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30}'
```

Response:

```json
{
  "id": "9f8c2a1b4e7d4f6a8c3b2d1e0f9a8b7c",
  "status": "WAITING",
  "createdAt": 1734190000.0,
  "expiresAt": 1734190030.0
}
```

### 4. Get Ride Status (`GET /rides/{id}`)

```bash
curl http://127.0.0.1:8000/rides/9f8c2a1b4e7d4f6a8c3b2d1e0f9a8b7c
```

Response (after matching):

```json
{
  "id": "9f8c2a1b4e7d4f6a8c3b2d1e0f9a8b7c",
  "riderId": "maryam",
  "from": "A",
  "to": "D",
  "soloTimeSec": 180.0,
  "maxDetourPct": 25.0,
  "maxWaitSec": 30.0,
  "status": "MATCHED",
  "createdAt": 1734190000.0,
  "expiresAt": 1734190030.0,
  "sharedRideId": "4a1e9c2d8b7f40129c3a5b6d7e8f9a0b",
  "sharedRide": {
    "sharedRideId": "4a1e9c2d8b7f40129c3a5b6d7e8f9a0b",
    "matchedAt": 1734190015.0,
    "stops": [
      {"action": "PICKUP", "riderId": "maryam", "nodeId": "A"},
      {"action": "PICKUP", "riderId": "sara", "nodeId": "A"},
      {"action": "DROPOFF", "riderId": "maryam", "nodeId": "D"},
      {"action": "DROPOFF", "riderId": "sara", "nodeId": "D"}
    ],
    "path": ["A", "B", "C", "D"],
    "totalDrivingTimeSec": 180.0,
    "savedTimeSec": 180.0,
    "sharedTimeSec": 180.0,
    "score": 180.0,
    "riders": [
      {"riderId": "maryam", "soloTimeSec": 180.0, "inVehicleTimeSec": 180.0, "detourSec": 0.0, "detourPct": 0.0},
      {"riderId": "sara", "soloTimeSec": 180.0, "inVehicleTimeSec": 180.0, "detourSec": 0.0, "detourPct": 0.0}
    ]
  }
}
```

## Design Decisions

- **Storage Choice (SQLite + In-Memory Queue):** SQLite provides zero-setup local persistence, transactional idempotent map imports, and durable traffic updates across restarts, while keeping the repository layer cleanly decoupled so it can be swapped for PostgreSQL in production. The ride queue is kept in memory as permitted by the specification.
- **Scoring Formula:** `score = saved_time_sec - 0.5 * (detour1_sec + detour2_sec)`. This rewards total driving time saved while penalizing passenger inconvenience; ties break deterministically by higher savings, lower total driving time, and stop order.
- **Immediate Match vs. Wait Policy:** Pairs with `score >= 120` match immediately (e.g., Maryam & Sara with 180s saved). Lower-scoring valid pairs wait for a better match until either rider's remaining wait time drops to `<= 10s`, at which point the best available pair is accepted before expiration (e.g., Maryam & Navid match at `t=20s` when Sara does not arrive).
- **Concurrency & Double-Match Prevention:** All queue reads, expirations, and match transitions execute under a single `threading.Lock`, updating both riders' status and `sharedRideId` atomically so concurrent arrivals can never match the same waiting rider twice.
- **Deterministic Time Testing:** A `Clock` protocol (`SystemClock` in production, `FakeClock` in tests) allows instant, deterministic testing of waiting windows and exact-deadline expiration without `sleep()`.