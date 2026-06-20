"""
Route Optimizer — shortest round-trip across multiple field locations.

Given a list of geographic stops (name, latitude, longitude), this tool computes
the shortest single-vehicle route that starts at a depot, visits every stop
exactly once, and returns to the depot — the classic Travelling Salesman Problem.
Distances use the Haversine (great-circle) formula and the tour is solved with
Google OR-Tools.

Originally built to plan daily field-visit routes across 50+ retail outlets,
cutting travel distance and time.

Usage:
    python route_optimizer.py
    python route_optimizer.py --data my_stops.csv --depot 0

CSV format (see sample_locations.csv):
    name,latitude,longitude
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path

import pandas as pd
from ortools.constraint_solver import pywrapcp, routing_enums_pb2

EARTH_RADIUS_KM = 6371.0


def haversine_km(a: tuple[float, float], b: tuple[float, float]) -> float:
    """Great-circle distance between two (lat, lng) points, in kilometres."""
    lat1, lon1 = map(math.radians, a)
    lat2, lon2 = map(math.radians, b)
    dlat, dlon = lat2 - lat1, lon2 - lon1
    h = math.sin(dlat / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon / 2) ** 2
    return 2 * EARTH_RADIUS_KM * math.asin(math.sqrt(h))


def load_locations(csv_path: str) -> tuple[list[str], list[tuple[float, float]]]:
    """Read stops from a CSV with columns: name, latitude, longitude."""
    df = pd.read_csv(csv_path)
    df.columns = [c.strip().lower() for c in df.columns]
    names = df["name"].astype(str).tolist()
    coords = list(zip(df["latitude"].astype(float), df["longitude"].astype(float)))
    return names, coords


def build_distance_matrix(coords: list[tuple[float, float]]) -> list[list[int]]:
    """Symmetric distance matrix in metres (OR-Tools needs integer costs)."""
    n = len(coords)
    return [
        [int(round(haversine_km(coords[i], coords[j]) * 1000)) for j in range(n)]
        for i in range(n)
    ]


def solve(coords: list[tuple[float, float]], depot: int = 0, time_limit_s: int = 5):
    """Return (ordered node indices incl. return to depot, total distance km)."""
    matrix = build_distance_matrix(coords)
    manager = pywrapcp.RoutingIndexManager(len(matrix), 1, depot)
    routing = pywrapcp.RoutingModel(manager)

    def distance_callback(from_index: int, to_index: int) -> int:
        return matrix[manager.IndexToNode(from_index)][manager.IndexToNode(to_index)]

    transit = routing.RegisterTransitCallback(distance_callback)
    routing.SetArcCostEvaluatorOfAllVehicles(transit)

    params = pywrapcp.DefaultRoutingSearchParameters()
    params.first_solution_strategy = routing_enums_pb2.FirstSolutionStrategy.PATH_CHEAPEST_ARC
    params.local_search_metaheuristic = (
        routing_enums_pb2.LocalSearchMetaheuristic.GUIDED_LOCAL_SEARCH
    )
    params.time_limit.FromSeconds(time_limit_s)

    solution = routing.SolveWithParameters(params)
    if not solution:
        return None, 0.0

    order, total_m, index = [], 0, routing.Start(0)
    while not routing.IsEnd(index):
        order.append(manager.IndexToNode(index))
        nxt = solution.Value(routing.NextVar(index))
        total_m += routing.GetArcCostForVehicle(index, nxt, 0)
        index = nxt
    order.append(manager.IndexToNode(index))  # back to depot
    return order, total_m / 1000.0


def maps_url(order: list[int], coords: list[tuple[float, float]]) -> str:
    """A clickable Google Maps directions link for the optimized order."""
    pts = "/".join(f"{coords[i][0]},{coords[i][1]}" for i in order)
    return "https://www.google.com/maps/dir/" + pts


def main() -> None:
    here = Path(__file__).parent
    parser = argparse.ArgumentParser(description="Optimize a round-trip route across field locations.")
    parser.add_argument("--data", default=str(here / "sample_locations.csv"),
                        help="CSV with columns: name, latitude, longitude")
    parser.add_argument("--depot", type=int, default=0, help="Index of the start/end location")
    parser.add_argument("--time-limit", type=int, default=5, help="Solver time limit (seconds)")
    args = parser.parse_args()

    names, coords = load_locations(args.data)
    order, total_km = solve(coords, args.depot, args.time_limit)
    if order is None:
        print("No solution found.")
        return

    print(f"Optimized route across {len(names)} stops — total {total_km:.1f} km\n")
    for step, node in enumerate(order):
        depot_tag = " (depot)" if node == args.depot and step in (0, len(order) - 1) else ""
        print(f"{step + 1:>3}. {names[node]}{depot_tag}")
    print("\nGoogle Maps directions:\n" + maps_url(order, coords))


if __name__ == "__main__":
    main()
