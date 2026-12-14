from __future__ import annotations

import heapq
import math
from dataclasses import dataclass
from typing import Literal

from app.core.exceptions import InvalidMapError, NoRouteError
from app.db.map_repository import EdgeRecord, MapRepository, NodeRecord

OptimizeMode = Literal["distance", "time"]


@dataclass(frozen=True)
class GraphSnapshot:
    nodes: dict[str, NodeRecord]
    adjacency: dict[str, list[EdgeRecord]]


@dataclass(frozen=True)
class PathResult:
    from_node: str
    to_node: str
    path: list[str]
    distance_m: float
    time_sec: float


class GraphService:
    def __init__(self, repository: MapRepository) -> None:
        self.repository = repository

    def get_snapshot(self) -> GraphSnapshot:
        node_list, edge_list = self.repository.get_map_snapshot()
        if not node_list:
            raise InvalidMapError("Map is empty. Please import a map first.")

        nodes = {n.id: n for n in node_list}
        adjacency: dict[str, list[EdgeRecord]] = {node_id: [] for node_id in nodes}
        for edge in edge_list:
            if edge.from_node in adjacency:
                adjacency[edge.from_node].append(edge)

        return GraphSnapshot(nodes=nodes, adjacency=adjacency)

    @staticmethod
    def find_nearest_node(
        point: tuple[float, float],
        snapshot: GraphSnapshot,
    ) -> NodeRecord:
        px, py = point
        return min(
            snapshot.nodes.values(),
            key=lambda node: (math.hypot(node.x - px, node.y - py), node.id),
        )

    @staticmethod
    def find_path_between_nodes(
        start_id: str,
        end_id: str,
        snapshot: GraphSnapshot,
        optimize: OptimizeMode = "distance",
    ) -> PathResult:
        if start_id == end_id:
            return PathResult(
                from_node=start_id,
                to_node=end_id,
                path=[start_id],
                distance_m=0.0,
                time_sec=0.0,
            )

        pq: list[tuple[float, str]] = [(0.0, start_id)]
        best_cost: dict[str, float] = {start_id: 0.0}
        prev_edge: dict[str, EdgeRecord] = {}

        while pq:
            current_cost, current_node = heapq.heappop(pq)
            if current_cost > best_cost.get(current_node, math.inf):
                continue
            if current_node == end_id:
                break

            for edge in snapshot.adjacency.get(current_node, []):
                weight = (
                    edge.distance_m
                    if optimize == "distance"
                    else edge.base_time_sec * edge.traffic_factor
                )
                next_cost = current_cost + weight
                if next_cost < best_cost.get(edge.to_node, math.inf):
                    best_cost[edge.to_node] = next_cost
                    prev_edge[edge.to_node] = edge
                    heapq.heappush(pq, (next_cost, edge.to_node))

        if end_id not in prev_edge:
            raise NoRouteError(f"No route exists from '{start_id}' to '{end_id}'.")

        path_nodes: list[str] = [end_id]
        total_distance = 0.0
        total_time = 0.0
        cursor = end_id

        while cursor != start_id:
            edge = prev_edge[cursor]
            total_distance += edge.distance_m
            total_time += edge.base_time_sec * edge.traffic_factor
            cursor = edge.from_node
            path_nodes.append(cursor)

        path_nodes.reverse()
        return PathResult(
            from_node=start_id,
            to_node=end_id,
            path=path_nodes,
            distance_m=total_distance,
            time_sec=total_time,
        )

    def plan_route(
        self,
        start: tuple[float, float],
        destination: tuple[float, float],
        optimize: OptimizeMode = "distance",
    ) -> PathResult:
        snapshot = self.get_snapshot()
        start_node = self.find_nearest_node(start, snapshot)
        end_node = self.find_nearest_node(destination, snapshot)
        return self.find_path_between_nodes(
            start_id=start_node.id,
            end_id=end_node.id,
            snapshot=snapshot,
            optimize=optimize,
        )
