from __future__ import annotations

import threading
import uuid
from dataclasses import dataclass
from typing import Literal

from app.core.clock import Clock
from app.core.config import IMMEDIATE_ACCEPT_SCORE, URGENCY_REMAINING_SEC
from app.core.exceptions import InvalidRideRequestError, NoRouteError, RideNotFoundError
from app.services.carpool_service import CarpoolEvaluation, CarpoolService, RiderTripSpec
from app.services.graph_service import GraphService

RideStatus = Literal["WAITING", "MATCHED", "EXPIRED"]


@dataclass
class SharedRideRecord:
    shared_ride_id: str
    ride_ids: tuple[str, str]
    matched_at: float
    evaluation: CarpoolEvaluation


@dataclass
class RideRequestRecord:
    id: str
    rider_id: str
    pickup_node: str
    dropoff_node: str
    solo_time_sec: float
    max_detour_pct: float
    max_wait_sec: float
    created_at: float
    expires_at: float
    status: RideStatus = "WAITING"
    shared_ride_id: str | None = None


class RideQueueService:
    def __init__(
        self,
        graph_service: GraphService,
        carpool_service: CarpoolService,
        clock: Clock,
        immediate_accept_score: float = IMMEDIATE_ACCEPT_SCORE,
        urgency_remaining_sec: float = URGENCY_REMAINING_SEC,
    ) -> None:
        self.graph_service = graph_service
        self.carpool_service = carpool_service
        self.clock = clock
        self.immediate_accept_score = immediate_accept_score
        self.urgency_remaining_sec = urgency_remaining_sec

        self._lock = threading.Lock()
        self._rides: dict[str, RideRequestRecord] = {}
        self._shared_rides: dict[str, SharedRideRecord] = {}

    def submit_ride(
        self,
        rider_id: str,
        start: tuple[float, float],
        destination: tuple[float, float],
        max_detour_pct: float,
        max_wait_sec: float,
    ) -> RideRequestRecord:
        snapshot = self.graph_service.get_snapshot()
        start_node = self.graph_service.find_nearest_node(start, snapshot)
        end_node = self.graph_service.find_nearest_node(destination, snapshot)

        try:
            solo = self.graph_service.find_path_between_nodes(
                start_node.id, end_node.id, snapshot, optimize="time"
            )
        except NoRouteError as exc:
            raise InvalidRideRequestError(str(exc)) from exc

        if solo.time_sec <= 0:
            raise InvalidRideRequestError(
                "Solo travel time must be greater than zero (start and destination mapped to the same node)."
            )

        with self._lock:
            now = self.clock.now()
            ride_id = uuid.uuid4().hex
            record = RideRequestRecord(
                id=ride_id,
                rider_id=rider_id,
                pickup_node=start_node.id,
                dropoff_node=end_node.id,
                solo_time_sec=solo.time_sec,
                max_detour_pct=max_detour_pct,
                max_wait_sec=max_wait_sec,
                created_at=now,
                expires_at=now + max_wait_sec,
                status="WAITING",
            )
            self._rides[ride_id] = record
            self._process_queue_locked(now, snapshot)
            return record

    def process_queue(self) -> None:
        """Expire overdue requests and match eligible waiting pairs."""
        with self._lock:
            now = self.clock.now()
            self._expire_overdue_locked(now)
            waiting = [r for r in self._rides.values() if r.status == "WAITING"]
            if len(waiting) < 2:
                return
            snapshot = self.graph_service.get_snapshot()
            self._match_waiting_locked(now, snapshot)

    def get_ride(self, ride_id: str) -> tuple[RideRequestRecord, SharedRideRecord | None]:
        with self._lock:
            now = self.clock.now()
            self._expire_overdue_locked(now)
            waiting = [r for r in self._rides.values() if r.status == "WAITING"]
            if len(waiting) >= 2:
                snapshot = self.graph_service.get_snapshot()
                self._match_waiting_locked(now, snapshot)

            record = self._rides.get(ride_id)
            if record is None:
                raise RideNotFoundError(f"Ride request '{ride_id}' not found.")
            shared = (
                self._shared_rides.get(record.shared_ride_id)
                if record.shared_ride_id is not None
                else None
            )
            return record, shared

    def _process_queue_locked(self, now: float, snapshot) -> None:
        self._expire_overdue_locked(now)
        self._match_waiting_locked(now, snapshot)

    def _expire_overdue_locked(self, now: float) -> None:
        for ride in self._rides.values():
            if ride.status == "WAITING" and now >= ride.expires_at:
                ride.status = "EXPIRED"

    def _match_waiting_locked(self, now: float, snapshot) -> None:
        while True:
            waiting = [r for r in self._rides.values() if r.status == "WAITING"]
            if len(waiting) < 2:
                break

            candidates: list[tuple[tuple[float, float, str, str], RideRequestRecord, RideRequestRecord, CarpoolEvaluation]] = []

            for i in range(len(waiting)):
                for j in range(i + 1, len(waiting)):
                    r1, r2 = waiting[i], waiting[j]
                    # Both riders must still be strictly before their deadline
                    if now >= r1.expires_at or now >= r2.expires_at:
                        continue

                    evaluation = self.carpool_service.evaluate_pair(
                        RiderTripSpec(
                            rider_id=r1.rider_id,
                            pickup_node=r1.pickup_node,
                            dropoff_node=r1.dropoff_node,
                            max_detour_pct=r1.max_detour_pct,
                        ),
                        RiderTripSpec(
                            rider_id=r2.rider_id,
                            pickup_node=r2.pickup_node,
                            dropoff_node=r2.dropoff_node,
                            max_detour_pct=r2.max_detour_pct,
                        ),
                        snapshot=snapshot,
                    )
                    if evaluation is None:
                        continue

                    min_remaining = min(r1.expires_at - now, r2.expires_at - now)
                    is_immediate = evaluation.score >= self.immediate_accept_score
                    is_urgent = min_remaining <= self.urgency_remaining_sec

                    if is_immediate or is_urgent:
                        # Prefer higher score, then higher savings, then deterministic IDs
                        rank = (
                            -round(evaluation.score, 9),
                            -round(evaluation.saved_time_sec, 9),
                            min(r1.id, r2.id),
                            max(r1.id, r2.id),
                        )
                        candidates.append((rank, r1, r2, evaluation))

            if not candidates:
                break

            candidates.sort(key=lambda item: item[0])
            _, best_r1, best_r2, best_eval = candidates[0]

            shared_id = uuid.uuid4().hex
            shared_record = SharedRideRecord(
                shared_ride_id=shared_id,
                ride_ids=(best_r1.id, best_r2.id),
                matched_at=now,
                evaluation=best_eval,
            )
            self._shared_rides[shared_id] = shared_record

            # Atomically update both requests under the same lock
            best_r1.status = "MATCHED"
            best_r1.shared_ride_id = shared_id
            best_r2.status = "MATCHED"
            best_r2.shared_ride_id = shared_id
