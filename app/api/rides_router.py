from __future__ import annotations

from fastapi import APIRouter, Request, status

from app.schemas.ride_schemas import (
    RideCreateRequest,
    RideCreateResponse,
    RiderReportResponse,
    RideStatusResponse,
    SharedRideDetailsResponse,
    StopActionResponse,
)

router = APIRouter(tags=["rides"])


@router.post("/rides", response_model=RideCreateResponse, status_code=status.HTTP_201_CREATED)
def create_ride(payload: RideCreateRequest, request: Request) -> RideCreateResponse:
    queue_service = request.app.state.queue_service
    record = queue_service.submit_ride(
        rider_id=payload.rider_id,
        start=payload.start,
        destination=payload.destination,
        max_detour_pct=payload.max_detour_pct,
        max_wait_sec=payload.max_wait_sec,
    )
    return RideCreateResponse(
        id=record.id,
        status=record.status,
        created_at=record.created_at,
        expires_at=record.expires_at,
    )


@router.get("/rides/{ride_id}", response_model=RideStatusResponse)
def get_ride_status(ride_id: str, request: Request) -> RideStatusResponse:
    queue_service = request.app.state.queue_service
    record, shared = queue_service.get_ride(ride_id)

    shared_response: SharedRideDetailsResponse | None = None
    if shared is not None:
        ev = shared.evaluation
        shared_response = SharedRideDetailsResponse(
            shared_ride_id=shared.shared_ride_id,
            matched_at=shared.matched_at,
            stops=[
                StopActionResponse(
                    action=s.action,
                    rider_id=s.rider_id,
                    node_id=s.node_id,
                )
                for s in ev.stops
            ],
            path=ev.path,
            total_driving_time_sec=ev.total_driving_time_sec,
            saved_time_sec=ev.saved_time_sec,
            shared_time_sec=ev.shared_time_sec,
            score=ev.score,
            riders=[
                RiderReportResponse(
                    rider_id=rep.rider_id,
                    solo_time_sec=rep.solo_time_sec,
                    in_vehicle_time_sec=rep.in_vehicle_time_sec,
                    detour_sec=rep.detour_sec,
                    detour_pct=rep.detour_pct,
                )
                for rep in ev.rider_reports.values()
            ],
        )

    return RideStatusResponse(
        id=record.id,
        rider_id=record.rider_id,
        from_node=record.pickup_node,
        to_node=record.dropoff_node,
        solo_time_sec=record.solo_time_sec,
        max_detour_pct=record.max_detour_pct,
        max_wait_sec=record.max_wait_sec,
        status=record.status,
        created_at=record.created_at,
        expires_at=record.expires_at,
        shared_ride_id=record.shared_ride_id,
        shared_ride=shared_response,
    )
