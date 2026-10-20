"""A small layered layout for imports that arrive without coordinates (for example from an AI agent).

The canvas has a full ELK layout; this keeps server-side imports readable without a browser, and the
user can still press 自動排版 afterwards.
"""
from __future__ import annotations

from collections import defaultdict

NODE_WIDTH = 190
NODE_HEIGHT = 130
LAYER_GAP = 90
ROW_GAP = 46


def layered_layout(keys: list[str], edges: list[tuple[str, str]], direction: str = "RIGHT") -> tuple[dict[str, tuple[int, int]], int, int]:
    """Return ({key: (x, y)}, width, height) with (0, 0) at the top-left of the block."""
    order = {key: index for index, key in enumerate(keys)}
    successors: dict[str, list[str]] = defaultdict(list)
    for source, target in edges:
        if source in order and target in order and source != target and target not in successors[source]:
            successors[source].append(target)

    # Drop back edges (cycles) with an iterative DFS so loops do not stretch the layering.
    forward: dict[str, list[str]] = defaultdict(list)
    state: dict[str, int] = {}
    for root in keys:
        if root in state:
            continue
        stack = [(root, iter(successors[root]))]
        state[root] = 1
        while stack:
            node, children = stack[-1]
            child = next(children, None)
            if child is None:
                state[node] = 2
                stack.pop()
            elif state.get(child) == 1:
                continue
            else:
                forward[node].append(child)
                if child not in state:
                    state[child] = 1
                    stack.append((child, iter(successors[child])))

    incoming: dict[str, list[str]] = defaultdict(list)
    for source, targets in forward.items():
        for target in targets:
            incoming[target].append(source)
    layer: dict[str, int] = {}
    pending = [key for key in keys if not incoming[key]]
    indegree = {key: len(incoming[key]) for key in keys}
    for key in pending:
        layer[key] = 0
    while pending:
        node = pending.pop(0)
        for target in forward[node]:
            layer[target] = max(layer.get(target, 0), layer[node] + 1)
            indegree[target] -= 1
            if indegree[target] == 0:
                pending.append(target)
    for key in keys:
        layer.setdefault(key, 0)

    layers: dict[int, list[str]] = defaultdict(list)
    for key in keys:
        layers[layer[key]].append(key)
    slot: dict[str, float] = {}
    for index in sorted(layers):
        members = layers[index]
        if index > 0:
            def barycenter(key: str) -> float:
                parents = [slot[parent] for parent in incoming[key] if parent in slot]
                return sum(parents) / len(parents) if parents else float(order[key])
            members.sort(key=lambda key: (barycenter(key), order[key]))
        for position, key in enumerate(members):
            slot[key] = position

    widest = max((len(members) for members in layers.values()), default=1)
    positions: dict[str, tuple[int, int]] = {}
    for index, members in layers.items():
        offset = (widest - len(members)) / 2
        for position, key in enumerate(members):
            along = index * ((NODE_WIDTH if direction == "RIGHT" else NODE_HEIGHT) + LAYER_GAP)
            across = (position + offset) * ((NODE_HEIGHT if direction == "RIGHT" else NODE_WIDTH) + ROW_GAP)
            positions[key] = (round(along), round(across)) if direction == "RIGHT" else (round(across), round(along))
    depth = max(layers) + 1 if layers else 1
    if direction == "RIGHT":
        return positions, depth * (NODE_WIDTH + LAYER_GAP), widest * (NODE_HEIGHT + ROW_GAP)
    return positions, widest * (NODE_WIDTH + ROW_GAP), depth * (NODE_HEIGHT + LAYER_GAP)
