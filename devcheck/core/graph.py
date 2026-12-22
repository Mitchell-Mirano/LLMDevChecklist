"""Generic directed dependency graph for reference and dead-code analysis."""

from collections import deque
from typing import Dict, Iterable, List, Set


class DependencyGraph:
    """Directed graph mapping source nodes to the nodes they import or reference."""

    def __init__(self) -> None:
        self._edges: Dict[str, Set[str]] = {}
        self._reverse_edges: Dict[str, Set[str]] = {}

    def add_node(self, node: str) -> None:
        self._edges.setdefault(node, set())
        self._reverse_edges.setdefault(node, set())

    def add_edge(self, source: str, target: str) -> None:
        self.add_node(source)
        self.add_node(target)
        self._edges[source].add(target)
        self._reverse_edges[target].add(source)

    @property
    def nodes(self) -> Set[str]:
        return set(self._edges.keys())

    def incoming(self, node: str) -> Set[str]:
        return set(self._reverse_edges.get(node, set()))

    def outgoing(self, node: str) -> Set[str]:
        return set(self._edges.get(node, set()))

    def reachable_from(self, entry_points: Iterable[str]) -> Set[str]:
        """Return all nodes reachable from the given entry points via BFS."""
        visited: Set[str] = set()
        queue = deque(ep for ep in entry_points if ep in self._edges)
        while queue:
            current = queue.popleft()
            if current in visited:
                continue
            visited.add(current)
            for neighbor in self._edges.get(current, ()):
                if neighbor not in visited:
                    queue.append(neighbor)
        return visited

    def find_unreferenced(self, entry_points: Iterable[str]) -> List[str]:
        """Return sorted nodes that are neither entry points nor reachable from them."""
        reachable = self.reachable_from(entry_points)
        return sorted(node for node in self._edges if node not in reachable)
