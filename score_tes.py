#!/usr/bin/env python3
"""Calculate ZeTEA Task Execution Score from one prediction JSON file."""

import argparse
import json
from collections import Counter, defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path


def read_graph(graph: object) -> tuple[set[int], list[tuple[int, int]]]:
    if not isinstance(graph, dict):
        raise ValueError("graph must be an object")
    nodes = graph.get("nodes")
    if not isinstance(nodes, list) or not nodes or any(
        type(node) is not int or node <= 0 for node in nodes
    ):
        raise ValueError("graph.nodes must be a non-empty array of positive integer IDs")
    node_ids = set(nodes)
    if len(node_ids) != len(nodes):
        raise ValueError("graph.nodes contains duplicate IDs")

    raw_edges = graph.get("edges")
    if not isinstance(raw_edges, list):
        raise ValueError("graph.edges must be an array of prerequisite pairs")
    edges = []
    sorter = TopologicalSorter()
    for edge in raw_edges:
        if not isinstance(edge, list) or len(edge) != 2 or any(
            type(node) is not int or node not in node_ids for node in edge
        ):
            raise ValueError(f"invalid graph edge {edge!r}; expected two required step IDs")
        source, target = edge
        edges.append((source, target))
        sorter.add(target, source)
    if len(set(edges)) != len(edges):
        raise ValueError("graph.edges contains duplicate dependencies")
    try:
        sorter.prepare()
    except CycleError as error:
        raise ValueError("graph.edges contains a dependency cycle") from error
    return node_ids, edges


def prediction_events(segments: object, nodes: set[int]) -> list[tuple[int, float]]:
    if not isinstance(segments, list):
        raise ValueError("segments must be an array of predictions")

    allowed_ids = nodes | {0, -1}
    aliases = {str(step): step for step in allowed_ids}
    aliases.update(background=0, unexpected=-1)
    events = []
    for index, segment in enumerate(segments):
        if not isinstance(segment, dict):
            raise ValueError(f"segments[{index}] must be an object")
        step = segment.get("matched_step_id", segment.get("matched_step"))
        if isinstance(step, str):
            step = aliases.get(step)
        if type(step) is not int or step not in allowed_ids:
            raise ValueError(f"segments[{index}] must identify a graph step, background, or outside action")
        has_error = segment.get("has_error")
        if type(has_error) is not bool:
            raise ValueError(f"segments[{index}].has_error must be a JSON boolean")
        if step != 0:
            events.append((step, 0.0 if has_error else 1.0))
    return events


def transitive_reachability(nodes: set[int], edges: list[tuple[int, int]]) -> dict[int, set[int]]:
    children = defaultdict(set)
    for source, target in edges:
        children[source].add(target)
    reachable = {node: set() for node in nodes}
    for source in nodes:
        frontier = list(children[source])
        while frontier:
            target = frontier.pop()
            if target in reachable[source]:
                continue
            reachable[source].add(target)
            frontier.extend(children[target])
    return reachable


def score_execution(
    nodes: set[int], edges: list[tuple[int, int]], events: list[tuple[int, float]]
) -> dict[str, float | int]:
    """Score an ordered execution using the ZeTEA component definitions."""
    selected_credit = dict.fromkeys(nodes, 0.0)
    selected_position = {}
    counts = Counter(step for step, _ in events if step in nodes)
    outside = sum(step not in nodes for step, _ in events)

    for position, (step, credit) in enumerate(events):
        if step in nodes and credit > selected_credit[step]:
            selected_credit[step] = credit
            selected_position[step] = position
    completion = sum(selected_credit.values()) / len(nodes)

    reachable = transitive_reachability(nodes, edges)

    def comparable(left: int, right: int) -> bool:
        return right in reachable[left] or left in reachable[right]

    checked = satisfied = 0
    for source, target in edges:
        if target not in selected_position:
            continue
        checked += 1
        if source not in selected_position or selected_position[source] >= selected_position[target]:
            continue
        # The same-path rule rejects a comparable step between the endpoints.
        if any(
            selected_position[source] < position < selected_position[target]
            and comparable(step, source)
            and comparable(step, target)
            for step, position in selected_position.items()
        ):
            continue
        satisfied += 1
    dependency = satisfied / checked if checked else 1.0

    repeats = sum(count - 1 for count in counts.values())
    weighted_extra = outside + 0.3 * repeats
    redundancy = weighted_extra / (len(nodes) + weighted_extra)
    nonredundancy = 1.0 - redundancy
    denominator = dependency + nonredundancy
    harmonic = 2 * dependency * nonredundancy / denominator if denominator else 0.0
    return {
        "C": completion,
        "D": dependency,
        "R": redundancy,
        "TES": completion * harmonic,
        "checked_edges": checked,
        "satisfied_edges": satisfied,
        "repeat_occurrences": repeats,
        "outside_occurrences": outside,
    }


def score_predictions(
    prediction: object, graph_input: object = None, activity: str | None = None
) -> dict[str, float | int]:
    if not isinstance(prediction, dict):
        raise ValueError("prediction file must contain a JSON object")
    if activity is None:
        activity = prediction.get("activity")
    if activity is not None and (not isinstance(activity, str) or not activity.strip()):
        raise ValueError("activity must be a non-empty string")

    graph = prediction.get("graph") if graph_input is None else graph_input
    if isinstance(graph, dict) and "activities" in graph:
        activities = graph["activities"]
        if not isinstance(activities, dict) or not activities:
            raise ValueError("graph catalog activities must be a non-empty object")
        if activity is None or activity.strip().casefold() not in activities:
            choices = ", ".join(sorted(activities))
            raise ValueError(f"choose an activity in the prediction file or with --activity: {choices}")
        graph = activities[activity.strip().casefold()]

    nodes, edges = read_graph(graph)
    events = prediction_events(prediction.get("segments"), nodes)
    return score_execution(nodes, edges, events)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path, help="JSON file with ordered prediction segments")
    parser.add_argument("--graph", type=Path, help="task graph or activity graph catalog JSON")
    parser.add_argument("--activity", help="activity to select from the graph catalog")
    args = parser.parse_args()

    try:
        prediction = json.loads(args.predictions.read_text(encoding="utf-8"))
        graph = json.loads(args.graph.read_text(encoding="utf-8")) if args.graph else None
        if args.graph and not isinstance(graph, dict):
            raise ValueError("graph file must contain a JSON object")
        score = score_predictions(prediction, graph, args.activity)
    except (OSError, ValueError) as error:
        parser.error(str(error))

    print(f"Task Execution Score (TES):   {score['TES']:.6f}")
    print(f"Completion (C):               {score['C']:.6f}")
    print(f"Dependency satisfaction (D): {score['D']:.6f} "
          f"({score['satisfied_edges']}/{score['checked_edges']} checked edges satisfied)")
    print(f"Redundancy (R):               {score['R']:.6f} "
          f"(repeats: {score['repeat_occurrences']}, outside actions: {score['outside_occurrences']})")


if __name__ == "__main__":
    main()
