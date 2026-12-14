from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.routes_router import router as routes_router
from app.core.config import DEFAULT_DB_PATH
from app.core.exceptions import (
    EdgeNotFoundError,
    InvalidMapError,
    InvalidRideRequestError,
    NoRouteError,
)
from app.db.map_repository import MapRepository
from app.services.graph_service import GraphService
from app.api.edges_router import router as edges_router


def create_app(db_path: str | Path = DEFAULT_DB_PATH) -> FastAPI:
    app = FastAPI(
        title="ride-matcher",
        description="Traffic-aware route planning and real-time ride-matching service",
        version="0.1.0",
    )

    repository = MapRepository(db_path)
    app.state.map_repository = repository
    app.state.graph_service = GraphService(repository)

    @app.exception_handler(NoRouteError)
    async def no_route_handler(_: Request, exc: NoRouteError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(EdgeNotFoundError)
    async def edge_not_found_handler(_: Request, exc: EdgeNotFoundError) -> JSONResponse:
        return JSONResponse(status_code=404, content={"detail": str(exc)})

    @app.exception_handler(InvalidMapError)
    async def invalid_map_handler(_: Request, exc: InvalidMapError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(InvalidRideRequestError)
    async def invalid_ride_handler(_: Request, exc: InvalidRideRequestError) -> JSONResponse:
        return JSONResponse(status_code=400, content={"detail": str(exc)})

    app.include_router(routes_router)
    app.include_router(edges_router)
    return app


app = create_app()
