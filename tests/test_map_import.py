from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.cli import main as cli_main
from app.core.exceptions import InvalidMapError
from app.db.map_repository import MapRepository

SAMPLE_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "sample-map.json"


def _write_json(path: Path, payload: dict) -> Path:
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_import_sample_map_and_restart_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"

    repo1 = MapRepository(db_path)
    nodes_imported, edges_imported = repo1.import_map_from_file(SAMPLE_MAP_PATH)
    assert (nodes_imported, edges_imported) == (5, 5)

    # Simulate service restart: new repository instance, no reference to JSON file
    repo2 = MapRepository(db_path)
    assert repo2.get_counts() == (5, 5)
    assert [n.id for n in repo2.get_all_nodes()] == ["A", "B", "C", "D", "E"]


def test_reimport_same_map_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    repo = MapRepository(db_path)

    repo.import_map_from_file(SAMPLE_MAP_PATH)
    repo.import_map_from_file(SAMPLE_MAP_PATH)

    assert repo.get_counts() == (5, 5)


def test_opposite_direction_edges_are_allowed(tmp_path: Path) -> None:
    db_path = tmp_path / "test.db"
    map_file = _write_json(
        tmp_path / "two-way.json",
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "B", "x": 100, "y": 0},
            ],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
                {"from": "B", "to": "A", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
            ],
        },
    )

    repo = MapRepository(db_path)
    assert repo.import_map_from_file(map_file) == (2, 2)


@pytest.mark.parametrize(
    "payload",
    [
        # Duplicate node ID
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "A", "x": 10, "y": 10},
            ],
            "edges": [],
        },
        # Duplicate directed edge
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "B", "x": 100, "y": 0},
            ],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1},
                {"from": "A", "to": "B", "distanceM": 120, "baseTimeSec": 70, "trafficFactor": 1},
            ],
        },
        # Unknown 'from' node
        {
            "nodes": [{"id": "B", "x": 100, "y": 0}],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1}
            ],
        },
        # Unknown 'to' node
        {
            "nodes": [{"id": "A", "x": 0, "y": 0}],
            "edges": [
                {"from": "A", "to": "Z", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 1}
            ],
        },
        # Non-positive distanceM
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "B", "x": 100, "y": 0},
            ],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 0, "baseTimeSec": 60, "trafficFactor": 1}
            ],
        },
        # Negative baseTimeSec
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "B", "x": 100, "y": 0},
            ],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": -5, "trafficFactor": 1}
            ],
        },
        # trafficFactor < 1
        {
            "nodes": [
                {"id": "A", "x": 0, "y": 0},
                {"id": "B", "x": 100, "y": 0},
            ],
            "edges": [
                {"from": "A", "to": "B", "distanceM": 100, "baseTimeSec": 60, "trafficFactor": 0.9}
            ],
        },
    ],
)
def test_invalid_maps_are_rejected(tmp_path: Path, payload: dict) -> None:
    db_path = tmp_path / "test.db"
    map_file = _write_json(tmp_path / "bad.json", payload)
    repo = MapRepository(db_path)

    with pytest.raises(InvalidMapError):
        repo.import_map_from_file(map_file)

    assert repo.get_counts() == (0, 0)


def test_cli_import_map_command(tmp_path: Path) -> None:
    db_path = tmp_path / "cli.db"
    exit_code = cli_main(["import-map", str(SAMPLE_MAP_PATH), "--db-path", str(db_path)])

    assert exit_code == 0
    assert MapRepository(db_path).get_counts() == (5, 5)
