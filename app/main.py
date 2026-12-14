from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.edges_router import router as edges_router
from app.api.rides_router import router as rides_router
from app.api.routes_router import router as routes_router
from app.core.clock import Clock, SystemClock
from app.core.config import DEFAULT_DB_PATH, QUEUE_SWEEP_INTERVAL_SEC
from app.core.exceptions import (
    EdgeNotFoundError,
    InvalidMapError,
    InvalidRideRequestError,
    NoRouteError,
    RideNotFoundError,
)
from app.db.map_repository import MapRepository
from app.services.carpool_service import CarpoolService
from app.services.graph_service import GraphService
from app.services.queue_service import RideQueueService


def create_app(
    db_path: str | Path = DEFAULT_DB_PATH,
    clock: Clock | None = None,
    enable_background_sweeper: bool = True,
) -> FastAPI:
    repository = MapRepository(db_path)
    graph_service = GraphService(repository)
    carpool_service = CarpoolService(graph_service)
    active_clock = clock if clock is not None else SystemClock()
    queue_service = RideQueueService(
        graph_service=graph_service,
        carpool_service=carpool_service,
        clock=active_clock,
    )

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        task: asyncio.Task | None = None
        if enable_background_sweeper:
            async def sweeper() -> None:
                while True:
                    await asyncio.sleep(QUEUE_SWEEP_INTERVAL_SEC)
                    queue_service.process_queue()

            task = asyncio.create_task(sweeper())
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task

    app = FastAPI(
        title="ride-matcher",
        description="Traffic-aware route planning and real-time ride-matching service",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.state.map_repository = repository
    app.state.graph_service = graph_service
    app.state.carpool_service = carpool_service
    app.state.queue_service = queue_service
    app.state.clock = active_clock

    @app.exception_handler(NoRouteError)
    async def no_route_handler(_: Request, exc: NoRouteError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(EdgeNotFoundError)
    async def edge_not_found_handler(_: Request, exc: EdgeNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(RideNotFoundError)
    async def ride_not_found_handler(_: Request, exc: RideNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InvalidMapError)
    async def invalid_map_handler(_: Request, exc: InvalidMapError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(InvalidRideRequestError)
    async def invalid_ride_handler(_: Request, exc: InvalidRideRequestError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    app.include_router(routes_router)
    app.include_router(edges_router)
    app.include_router(rides_router)
    return app


app = create_app()