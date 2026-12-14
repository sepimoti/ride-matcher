from __future__ import annotations

import json
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

from pydantic import ValidationError

from app.core.exceptions import InvalidMapError
from app.db.database import get_connection, init_db
from app.schemas.map_schemas import MapDataSchema
from app.core.exceptions import EdgeNotFoundError, InvalidMapError


@dataclass(frozen=True)
class NodeRecord:
    id: str
    x: float
    y: float


@dataclass(frozen=True)
class EdgeRecord:
    from_node: str
    to_node: str
    distance_m: float
    base_time_sec: float
    traffic_factor: float


class MapRepository:
    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path) if str(db_path) != ":memory:" else db_path
        init_db(self.db_path)

    def import_map(self, map_data: MapDataSchema) -> tuple[int, int]:
        """Replace map data atomically so re-importing is idempotent."""
        with closing(get_connection(self.db_path)) as conn:
            with conn:
                conn.execute("DELETE FROM edges;")
                conn.execute("DELETE FROM nodes;")

                conn.executemany(
                    "INSERT INTO nodes (id, x, y) VALUES (?, ?, ?);",
                    [(n.id, n.x, n.y) for n in map_data.nodes],
                )
                conn.executemany(
                    """
                    INSERT INTO edges (from_node, to_node, distance_m, base_time_sec, traffic_factor)
                    VALUES (?, ?, ?, ?, ?);
                    """,
                    [
                        (e.from_node, e.to_node, e.distance_m, e.base_time_sec, e.traffic_factor)
                        for e in map_data.edges
                    ],
                )

        return len(map_data.nodes), len(map_data.edges)

    def import_map_from_file(self, file_path: str | Path) -> tuple[int, int]:
        path = Path(file_path)
        try:
            raw_text = path.read_text(encoding="utf-8")
        except OSError as exc:
            raise InvalidMapError(f"Could not read map file '{path}': {exc}") from exc

        try:
            payload = json.loads(raw_text)
        except json.JSONDecodeError as exc:
            raise InvalidMapError(f"Invalid JSON in map file '{path}': {exc}") from exc

        try:
            map_data = MapDataSchema.model_validate(payload)
        except ValidationError as exc:
            raise InvalidMapError(f"Map validation failed: {exc}") from exc

        return self.import_map(map_data)

    def get_all_nodes(self) -> list[NodeRecord]:
        with closing(get_connection(self.db_path)) as conn:
            rows = conn.execute("SELECT id, x, y FROM nodes ORDER BY id;").fetchall()
            return [NodeRecord(id=r["id"], x=r["x"], y=r["y"]) for r in rows]

    def get_all_edges(self) -> list[EdgeRecord]:
        with closing(get_connection(self.db_path)) as conn:
            rows = conn.execute(
                """
                SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor
                FROM edges
                ORDER BY from_node, to_node;
                """
            ).fetchall()
            return [
                EdgeRecord(
                    from_node=r["from_node"],
                    to_node=r["to_node"],
                    distance_m=r["distance_m"],
                    base_time_sec=r["base_time_sec"],
                    traffic_factor=r["traffic_factor"],
                )
                for r in rows
            ]

    def get_counts(self) -> tuple[int, int]:
        with closing(get_connection(self.db_path)) as conn:
            node_count = conn.execute("SELECT COUNT(*) FROM nodes;").fetchone()[0]
            edge_count = conn.execute("SELECT COUNT(*) FROM edges;").fetchone()[0]
            return int(node_count), int(edge_count)

    def get_map_snapshot(self) -> tuple[list[NodeRecord], list[EdgeRecord]]:
        """Read nodes and edges together from a single connection for consistency."""
        with closing(get_connection(self.db_path)) as conn:
            node_rows = conn.execute("SELECT id, x, y FROM nodes ORDER BY id;").fetchall()
            edge_rows = conn.execute(
                """
                SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor
                FROM edges
                ORDER BY from_node, to_node;
                """
            ).fetchall()

        nodes = [NodeRecord(id=r["id"], x=r["x"], y=r["y"]) for r in node_rows]
        edges = [
            EdgeRecord(
                from_node=r["from_node"],
                to_node=r["to_node"],
                distance_m=r["distance_m"],
                base_time_sec=r["base_time_sec"],
                traffic_factor=r["traffic_factor"],
            )
            for r in edge_rows
        ]
        return nodes, edges

    def update_edge_traffic_factor(
        self,
        from_node: str,
        to_node: str,
        traffic_factor: float,
    ) -> EdgeRecord:
        if traffic_factor < 1:
            raise InvalidMapError("trafficFactor must be >= 1.")

        with closing(get_connection(self.db_path)) as conn:
            with conn:
                cursor = conn.execute(
                    """
                    UPDATE edges
                    SET traffic_factor = ?
                    WHERE from_node = ? AND to_node = ?;
                    """,
                    (traffic_factor, from_node, to_node),
                )
                if cursor.rowcount == 0:
                    raise EdgeNotFoundError(
                        f"Directed edge '{from_node}' -> '{to_node}' not found."
                    )

            row = conn.execute(
                """
                SELECT from_node, to_node, distance_m, base_time_sec, traffic_factor
                FROM edges
                WHERE from_node = ? AND to_node = ?;
                """,
                (from_node, to_node),
            ).fetchone()

        return EdgeRecord(
            from_node=row["from_node"],
            to_node=row["to_node"],
            distance_m=row["distance_m"],
            base_time_sec=row["base_time_sec"],
            traffic_factor=row["traffic_factor"],
        )