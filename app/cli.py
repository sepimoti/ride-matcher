from __future__ import annotations

import argparse
import sys
from pathlib import Path

from app.core.config import DEFAULT_DB_PATH
from app.core.exceptions import InvalidMapError
from app.db.map_repository import MapRepository


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="ride-matcher CLI")
    subparsers = parser.add_subparsers(dest="command", required=True)

    import_parser = subparsers.add_parser(
        "import-map",
        help="Validate and import a JSON map file into SQLite.",
    )
    import_parser.add_argument(
        "map_file",
        type=Path,
        help="Path to the map JSON file (e.g., data/sample-map.json).",
    )
    import_parser.add_argument(
        "--db-path",
        type=Path,
        default=DEFAULT_DB_PATH,
        help=f"Path to SQLite database file (default: {DEFAULT_DB_PATH}).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "import-map":
        repo = MapRepository(args.db_path)
        try:
            node_count, edge_count = repo.import_map_from_file(args.map_file)
        except InvalidMapError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            return 1

        print(
            f"Successfully imported {node_count} nodes and {edge_count} edges into '{args.db_path}'."
        )
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
