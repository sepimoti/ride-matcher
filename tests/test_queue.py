from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from fastapi.testclient import TestClient

from app.core.clock import FakeClock
from app.db.map_repository import MapRepository
from app.main import create_app

SAMPLE_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "sample-map.json"


def _setup_queue_client(tmp_path: Path) -> tuple[TestClient, FakeClock]:
    db_path = tmp_path / "queue.db"
    repo = MapRepository(db_path)
    repo.import_map_from_file(SAMPLE_MAP_PATH)
    clock = FakeClock(initial_time=0.0)
    app = create_app(db_path=db_path, clock=clock, enable_background_sweeper=False)
    return TestClient(app), clock


def test_queue_scenario_with_sara(tmp_path: Path) -> None:
    client, clock = _setup_queue_client(tmp_path)

    # t=0: Maryam A -> D
    r_maryam = client.post(
        "/rides",
        json={"riderId": "maryam", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    )
    assert r_maryam.status_code == 201
    maryam_id = r_maryam.json()["id"]
    assert r_maryam.json()["status"] == "WAITING"

    # t=5: Navid C -> D (60s savings -> both wait)
    clock.set(5.0)
    r_navid = client.post(
        "/rides",
        json={"riderId": "navid", "start": [200, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    )
    assert r_navid.status_code == 201
    navid_id = r_navid.json()["id"]
    assert client.get(f"/rides/{maryam_id}").json()["status"] == "WAITING"
    assert client.get(f"/rides/{navid_id}").json()["status"] == "WAITING"

    # t=15: Sara A -> D (180s savings -> immediate match with Maryam)
    clock.set(15.0)
    r_sara = client.post(
        "/rides",
        json={"riderId": "sara", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    )
    assert r_sara.status_code == 201
    sara_id = r_sara.json()["id"]

    m_status = client.get(f"/rides/{maryam_id}").json()
    s_status = client.get(f"/rides/{sara_id}").json()
    n_status = client.get(f"/rides/{navid_id}").json()

    assert m_status["status"] == "MATCHED"
    assert s_status["status"] == "MATCHED"
    assert m_status["sharedRideId"] == s_status["sharedRideId"]
    assert m_status["sharedRide"]["savedTimeSec"] == 180.0
    assert n_status["status"] == "WAITING"

    # t=35: Navid's 30s wait expires
    clock.set(35.0)
    n_expired = client.get(f"/rides/{navid_id}").json()
    assert n_expired["status"] == "EXPIRED"


def test_queue_scenario_without_sara_matches_between_15_and_30(tmp_path: Path) -> None:
    client, clock = _setup_queue_client(tmp_path)

    # t=0: Maryam A -> D (expires at t=30)
    maryam_id = client.post(
        "/rides",
        json={"riderId": "maryam", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    ).json()["id"]

    # t=5: Navid C -> D (expires at t=35)
    clock.set(5.0)
    navid_id = client.post(
        "/rides",
        json={"riderId": "navid", "start": [200, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    ).json()["id"]

    # t=15: Still waiting for a better match
    clock.set(15.0)
    assert client.get(f"/rides/{maryam_id}").json()["status"] == "WAITING"
    assert client.get(f"/rides/{navid_id}").json()["status"] == "WAITING"

    # t=20: Maryam has 10s remaining -> urgency threshold triggers match
    clock.set(20.0)
    m_status = client.get(f"/rides/{maryam_id}").json()
    n_status = client.get(f"/rides/{navid_id}").json()

    assert m_status["status"] == "MATCHED"
    assert n_status["status"] == "MATCHED"
    assert m_status["sharedRideId"] == n_status["sharedRideId"]
    assert 15.0 < m_status["sharedRide"]["matchedAt"] < 30.0
    assert m_status["sharedRide"]["savedTimeSec"] == 60.0


def test_request_expires_at_exact_deadline(tmp_path: Path) -> None:
    client, clock = _setup_queue_client(tmp_path)

    ride_id = client.post(
        "/rides",
        json={"riderId": "solo", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    ).json()["id"]

    clock.set(29.999)
    assert client.get(f"/rides/{ride_id}").json()["status"] == "WAITING"

    clock.set(30.0)
    assert client.get(f"/rides/{ride_id}").json()["status"] == "EXPIRED"


def test_invalid_ride_requests_return_400(tmp_path: Path) -> None:
    client, _ = _setup_queue_client(tmp_path)

    # Unreachable destination (D -> A)
    resp_unreachable = client.post(
        "/rides",
        json={"riderId": "r1", "start": [300, 0], "destination": [0, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    )
    assert resp_unreachable.status_code == 400

    # Zero solo travel time (both map to A)
    resp_zero = client.post(
        "/rides",
        json={"riderId": "r2", "start": [1, 1], "destination": [2, 2], "maxDetourPct": 25, "maxWaitSec": 30},
    )
    assert resp_zero.status_code == 400


def test_concurrent_arrivals_never_double_match(tmp_path: Path) -> None:
    client, _ = _setup_queue_client(tmp_path)

    # Maryam is already waiting in queue
    maryam_id = client.post(
        "/rides",
        json={"riderId": "maryam", "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
    ).json()["id"]

    def submit_rider(rider_id: str) -> str:
        resp = client.post(
            "/rides",
            json={"riderId": rider_id, "start": [0, 0], "destination": [300, 0], "maxDetourPct": 25, "maxWaitSec": 30},
        )
        assert resp.status_code == 201
        return resp.json()["id"]

    # Two riders arrive concurrently, both eligible for immediate match with Maryam
    with ThreadPoolExecutor(max_workers=2) as executor:
        f1 = executor.submit(submit_rider, "sara")
        f2 = executor.submit(submit_rider, "ali")
        id1, id2 = f1.result(), f2.result()

    statuses = [
        client.get(f"/rides/{maryam_id}").json(),
        client.get(f"/rides/{id1}").json(),
        client.get(f"/rides/{id2}").json(),
    ]

    matched = [s for s in statuses if s["status"] == "MATCHED"]
    waiting = [s for s in statuses if s["status"] == "WAITING"]

    assert len(matched) == 2
    assert len(waiting) == 1
    assert matched[0]["sharedRideId"] == matched[1]["sharedRideId"]
