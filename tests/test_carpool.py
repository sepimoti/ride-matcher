from __future__ import annotations

from pathlib import Path

import pytest

from app.db.map_repository import MapRepository
from app.services.carpool_service import CarpoolService, RiderTripSpec
from app.services.graph_service import GraphService

SAMPLE_MAP_PATH = Path(__file__).resolve().parent.parent / "data" / "sample-map.json"


def _build_carpool_service(tmp_path: Path) -> CarpoolService:
    db_path = tmp_path / "carpool.db"
    repo = MapRepository(db_path)
    repo.import_map_from_file(SAMPLE_MAP_PATH)
    graph_service = GraphService(repo)
    return CarpoolService(graph_service)


def test_carpool_sample_example_allowed_at_25_pct_detour(tmp_path: Path) -> None:
    service = _build_carpool_service(tmp_path)

    r1 = RiderTripSpec(rider_id="r1", pickup_node="A", dropoff_node="D", max_detour_pct=25.0)
    r2 = RiderTripSpec(rider_id="r2", pickup_node="E", dropoff_node="D", max_detour_pct=25.0)

    result = service.evaluate_pair(r1, r2)
    assert result is not None
    assert result.path == ["A", "B", "E", "C", "D"]
    assert result.total_driving_time_sec == pytest.approx(220.0)
    assert result.saved_time_sec == pytest.approx(70.0)
    assert result.shared_time_sec == pytest.approx(110.0)

    rep1 = result.rider_reports["r1"]
    rep2 = result.rider_reports["r2"]
    assert rep1.solo_time_sec == pytest.approx(180.0)
    assert rep1.in_vehicle_time_sec == pytest.approx(220.0)
    assert rep1.detour_sec == pytest.approx(40.0)
    assert rep2.solo_time_sec == pytest.approx(110.0)
    assert rep2.in_vehicle_time_sec == pytest.approx(110.0)
    assert rep2.detour_sec == pytest.approx(0.0)


def test_carpool_sample_example_rejected_at_20_pct_detour(tmp_path: Path) -> None:
    service = _build_carpool_service(tmp_path)

    # Rider 1 detour is 40/180 ≈ 22.22% > 20% -> must be rejected
    r1 = RiderTripSpec(rider_id="r1", pickup_node="A", dropoff_node="D", max_detour_pct=20.0)
    r2 = RiderTripSpec(rider_id="r2", pickup_node="E", dropoff_node="D", max_detour_pct=25.0)

    assert service.evaluate_pair(r1, r2) is None


def test_carpool_requires_at_least_one_shared_edge(tmp_path: Path) -> None:
    service = _build_carpool_service(tmp_path)

    # A -> B and B -> C share only node B, zero edges together
    r1 = RiderTripSpec(rider_id="r1", pickup_node="A", dropoff_node="B", max_detour_pct=25.0)
    r2 = RiderTripSpec(rider_id="r2", pickup_node="B", dropoff_node="C", max_detour_pct=25.0)

    assert service.evaluate_pair(r1, r2) is None


def test_carpool_rejects_same_rider_id(tmp_path: Path) -> None:
    service = _build_carpool_service(tmp_path)

    r1 = RiderTripSpec(rider_id="maryam", pickup_node="A", dropoff_node="D")
    r2 = RiderTripSpec(rider_id="maryam", pickup_node="A", dropoff_node="D")

    assert service.evaluate_pair(r1, r2) is None


def test_maryam_sara_scores_higher_than_maryam_navid(tmp_path: Path) -> None:
    service = _build_carpool_service(tmp_path)

    maryam = RiderTripSpec(rider_id="maryam", pickup_node="A", dropoff_node="D")
    navid = RiderTripSpec(rider_id="navid", pickup_node="C", dropoff_node="D")
    sara = RiderTripSpec(rider_id="sara", pickup_node="A", dropoff_node="D")

    mn = service.evaluate_pair(maryam, navid)
    ms = service.evaluate_pair(maryam, sara)

    assert mn is not None and ms is not None
    assert mn.saved_time_sec == pytest.approx(60.0)
    assert ms.saved_time_sec == pytest.approx(180.0)
    assert ms.score > mn.score
