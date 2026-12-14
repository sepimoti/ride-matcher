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


def test_traffic_update_changes_fastest_vs_shortest_route(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)

    # Set B -> C trafficFactor to 3
    patch_resp = client.patch("/edges/B/C", json={"trafficFactor": 3})
    assert patch_resp.status_code == 200
    assert patch_resp.json()["trafficFactor"] == 3.0

    # Optimize by time: should detour through E (450m, 220s)
    time_resp = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "time"},
    )
    assert time_resp.status_code == 200
    assert time_resp.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "E", "C", "D"],
        "distanceM": 450.0,
        "timeSec": 220.0,
    }

    # Optimize by distance: still A -> B -> C -> D (380m, 300s)
    dist_resp = client.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "distance"},
    )
    assert dist_resp.status_code == 200
    assert dist_resp.json() == {
        "from": "A",
        "to": "D",
        "path": ["A", "B", "C", "D"],
        "distanceM": 380.0,
        "timeSec": 300.0,
    }


def test_traffic_update_persists_across_restart(tmp_path: Path) -> None:
    db_path = tmp_path / "persist_traffic.db"
    repo = MapRepository(db_path)
    repo.import_map_from_file(SAMPLE_MAP_PATH)

    client1 = TestClient(create_app(db_path=db_path))
    assert client1.patch("/edges/B/C", json={"trafficFactor": 3}).status_code == 200

    # Simulate restart with a brand new app instance on the same DB
    client2 = TestClient(create_app(db_path=db_path))
    resp = client2.post(
        "/routes",
        json={"start": [8, 3], "destination": [297, 4], "optimize": "time"},
    )
    assert resp.status_code == 200
    assert resp.json()["path"] == ["A", "B", "E", "C", "D"]
    assert resp.json()["timeSec"] == 220.0


def test_patch_unknown_edge_returns_404(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)
    resp = client.patch("/edges/D/A", json={"trafficFactor": 2})
    assert resp.status_code == 404


def test_patch_invalid_traffic_factor_returns_422(tmp_path: Path) -> None:
    client = _setup_client(tmp_path)
    resp = client.patch("/edges/B/C", json={"trafficFactor": 0.5})
    assert resp.status_code == 422
