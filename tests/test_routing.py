from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.db.map_repository import MapRepository
from app.main import create_app
from app.services.graph_service import GraphService

SAMPLE_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "sample-map.json"


def _setup_client(tmp_path: Path) -> TestClient:
    db_path = tmp_path / "routing.db"
    repo = MapRepository(db_path)
    repo.import_map_from_file(SAMPLE_MAP_PATH)
    app = create_app(db_path=db_path)
    return TestClient(app)


def test_midpoint_tie_breaks_alphabetically(tmp_path: Path) -> None:
    db_path = tmp_path / "tie.db"
    repo = MapRepository(db_path)
    repo.import_map_from_file(SAMPLE_MAP_PATH)
    service = GraphService(repo)
    snapshot = service.get_snapshot()

    # Midpoint of A(0, 0) and B(100, 0) is (50, 0) -> must choose A
    nearest = service.find_nearest_node((50, 0), snapshot)
    assert nearest.id == "A"


def test_shortest_path_a_to_d_via_api(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)

    response = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "distance"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380.0,
        "timeSec": 180.0,
    }


def test_same_nearest_node_returns_zero_cost(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)

    response = client.post(
        "/routes",
        json={"start": [2, 1], "destination": [10, -5], "optimize": "distance"},
    )
    assert response.status_code == 200
    assert response.json() == {
        "from": "A",
        "to": "A",
        "path": ["A"],
        "distanceM": 0.0,
        "timeSec": 0.0,
    }


def test_unreachable_destination_returns_404(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)

    # Directed graph: no path from D(300, 0) to A(0, 0)
    response = client.post(
        "/routes",
        json={"start": [300, 0], "destination": [0, 0], "optimize": "distance"},
    )
    assert response.status_code == 404
    assert "No route" in response.json()["detail"]
