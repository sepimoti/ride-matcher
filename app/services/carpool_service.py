from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import NoRouteError
from app.services.graph_service import GraphService, GraphSnapshot, PathResult

EPSILON = 1e-9


@dataclass(frozen=True)
class RiderTripSpec:
    rider_id: str
    pickup_node: str
    dropoff_node: str
    max_detour_pct: float = 25.0


@dataclass(frozen=True)
class StopAction:
    action: Literal["PICKUP", "DROPOFF"]
    rider_id: str
    node_id: str


@dataclass(frozen=True)
class RiderRideReport:
    rider_id: str
    solo_time_sec: float
    in_vehicle_time_sec: float
    detour_sec: float
    detour_pct: float


@dataclass(frozen=True)
class CarpoolEvaluation:
    stops: list[StopAction]
    path: list[str]
    total_driving_time_sec: float
    saved_time_sec: float
    shared_time_sec: float
    score: float
    rider_reports: dict[str, RiderRideReport]


class CarpoolService:
    def __init__(self, graph_service: GraphService) -> None:
        self.graph_service = graph_service

    @staticmethod
    def _merge_leg_paths(legs: list[PathResult]) -> list[str]:
        if not legs:
            return []
        merged = list(legs[0].path)
        for leg in legs[1:]:
            merged.extend(leg.path[1:])
        return merged

    @staticmethod
    def _compute_score(saved_time_sec: float, detour1_sec: float, detour2_sec: float) -> float:
        return saved_time_sec - 0.5 * (detour1_sec + detour2_sec)

    def evaluate_pair(
        self,
        rider1: RiderTripSpec,
        rider2: RiderTripSpec,
        snapshot: GraphSnapshot | None = None,
    ) -> CarpoolEvaluation | None:
        """Evaluate all 4 valid pickup/dropoff orders and return the best valid carpool, or None."""
        if rider1.rider_id == rider2.rider_id:
            return None

        snap = snapshot if snapshot is not None else self.graph_service.get_snapshot()

        try:
            solo1 = self.graph_service.find_path_between_nodes(
                rider1.pickup_node, rider1.dropoff_node, snap, optimize="time"
            )
            solo2 = self.graph_service.find_path_between_nodes(
                rider2.pickup_node, rider2.dropoff_node, snap, optimize="time"
            )
        except NoRouteError:
            return None

        if solo1.time_sec <= 0 or solo2.time_sec <= 0:
            return None

        p1 = StopAction("PICKUP", rider1.rider_id, rider1.pickup_node)
        d1 = StopAction("DROPOFF", rider1.rider_id, rider1.dropoff_node)
        p2 = StopAction("PICKUP", rider2.rider_id, rider2.pickup_node)
        d2 = StopAction("DROPOFF", rider2.rider_id, rider2.dropoff_node)

        candidate_orders: list[tuple[StopAction, StopAction, StopAction, StopAction]] = [
            (p1, p2, d1, d2),
            (p1, p2, d2, d1),
            (p2, p1, d1, d2),
            (p2, p1, d2, d1),
        ]

        # Cache fastest paths between node pairs within this evaluation
        leg_cache: dict[tuple[str, str], PathResult | None] = {}

        def get_leg(start_id: str, end_id: str) -> PathResult | None:
            key = (start_id, end_id)
            if key not in leg_cache:
                try:
                    leg_cache[key] = self.graph_service.find_path_between_nodes(
                        start_id, end_id, snap, optimize="time"
                    )
                except NoRouteError:
                    leg_cache[key] = None
            return leg_cache[key]

        best_eval: CarpoolEvaluation | None = None
        best_rank: tuple[float, float, float, tuple[tuple[str, str, str], ...]] | None = None

        for order in candidate_orders:
            leg0 = get_leg(order[0].node_id, order[1].node_id)  # P_first -> P_second
            leg1 = get_leg(order[1].node_id, order[2].node_id)  # P_second -> D_first (shared segment)
            leg2 = get_leg(order[2].node_id, order[3].node_id)  # D_first -> D_second

            if leg0 is None or leg1 is None or leg2 is None:
                continue

            # Both riders must share at least one edge together
            if len(leg1.path) < 2:
                continue

            legs = [leg0, leg1, leg2]
            total_driving_time = leg0.time_sec + leg1.time_sec + leg2.time_sec
            saved_time = (solo1.time_sec + solo2.time_sec) - total_driving_time
            if saved_time <= EPSILON:
                continue

            # Compute in-vehicle time for each rider (from their pickup index to their dropoff index)
            in_vehicle: dict[str, float] = {}
            for rider_id in (rider1.rider_id, rider2.rider_id):
                p_idx = next(
                    i for i, s in enumerate(order) if s.action == "PICKUP" and s.rider_id == rider_id
                )
                d_idx = next(
                    i for i, s in enumerate(order) if s.action == "DROPOFF" and s.rider_id == rider_id
                )
                in_vehicle[rider_id] = sum(legs[i].time_sec for i in range(p_idx, d_idx))

            max_allowed1 = solo1.time_sec * (1.0 + rider1.max_detour_pct / 100.0)
            max_allowed2 = solo2.time_sec * (1.0 + rider2.max_detour_pct / 100.0)

            if in_vehicle[rider1.rider_id] > max_allowed1 + EPSILON:
                continue
            if in_vehicle[rider2.rider_id] > max_allowed2 + EPSILON:
                continue

            detour1 = in_vehicle[rider1.rider_id] - solo1.time_sec
            detour2 = in_vehicle[rider2.rider_id] - solo2.time_sec
            score = self._compute_score(saved_time, detour1, detour2)

            order_key = tuple((s.action, s.rider_id, s.node_id) for s in order)
            # Lower tuple is better: higher score, higher savings, lower total driving time
            rank = (-round(score, 9), -round(saved_time, 9), round(total_driving_time, 9), order_key)

            if best_rank is None or rank < best_rank:
                best_rank = rank
                best_eval = CarpoolEvaluation(
                    stops=list(order),
                    path=self._merge_leg_paths(legs),
                    total_driving_time_sec=total_driving_time,
                    saved_time_sec=saved_time,
                    shared_time_sec=leg1.time_sec,
                    score=score,
                    rider_reports={
                        rider1.rider_id: RiderRideReport(
                            rider_id=rider1.rider_id,
                            solo_time_sec=solo1.time_sec,
                            in_vehicle_time_sec=in_vehicle[rider1.rider_id],
                            detour_sec=detour1,
                            detour_pct=(detour1 / solo1.time_sec) * 100.0,
                        ),
                        rider2.rider_id: RiderRideReport(
                            rider_id=rider2.rider_id,
                            solo_time_sec=solo2.time_sec,
                            in_vehicle_time_sec=in_vehicle[rider2.rider_id],
                            detour_sec=detour2,
                            detour_pct=(detour2 / solo2.time_sec) * 100.0,
                        ),
                    },
                )

        return best_eval
