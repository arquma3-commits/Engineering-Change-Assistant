"""Impact tracing: walk up the BOM from a changed part (multi-level where-used).

The walk is breadth-first, so each assembly is first reached at its shortest level. A visited
set means every part is processed once, so shared parts are listed once.

Loops are BOM errors. A visited set alone would stop an endless loop, but the walk would still
follow the faulty link once and list assemblies that are not really affected. So the link that
closes each loop (the one pointing back up, found by searching down from the top) is skipped,
and the loop is reported as a data warning.
"""
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path

import pandas as pd

DATA_DIR = Path(__file__).resolve().parents[2] / "data"


@dataclass
class AffectedPart:
    part_id: str
    name: str
    type: str
    lifecycle_state: str
    level: int  # 1 = direct parent, 2 = grandparent, ...
    path: list  # shortest route from the changed part up to this part


@dataclass
class Impact:
    part_id: str
    affected: list
    warnings: list

    @property
    def products(self):
        return [a for a in self.affected if a.type == "product"]


def find_cycles(children, roots):
    """Return each loop as a list of part IDs from parent to child, e.g. [A, B, C, A].

    The search starts at the top-level parts, so the last link of each loop (C -> A) is the
    one that points back up the BOM.
    """
    cycles, state, stack = [], {}, []

    def visit(node):
        state[node] = "active"
        stack.append(node)
        for child in children.get(node, []):
            if state.get(child) == "active":
                cycles.append(stack[stack.index(child):] + [child])
            elif child not in state:
                visit(child)
        stack.pop()
        state[node] = "done"

    for node in list(roots) + list(children):  # remaining nodes only matter for loops with no top
        if node not in state:
            visit(node)
    return cycles


class Bom:
    def __init__(self, parts, bom):
        self.parts = parts.fillna("").set_index("part_id")
        self.parents = defaultdict(list)
        self.children = defaultdict(list)
        for parent, child in zip(bom["parent_id"], bom["child_id"]):
            self.parents[child].append(parent)
            self.children[parent].append(child)
        roots = [p for p in self.children if p not in self.parents]
        self.cycles = find_cycles(self.children, roots)
        self.ignored_links = {(cycle[-2], cycle[-1]) for cycle in self.cycles}

    @classmethod
    def load(cls, data_dir=DATA_DIR):
        data_dir = Path(data_dir)
        return cls(pd.read_csv(data_dir / "parts.csv", dtype=str), pd.read_csv(data_dir / "bom.csv", dtype=str))

    def name(self, part_id):
        return self.parts.at[part_id, "name"]

    def where_used(self, part_id):
        if part_id not in self.parts.index:
            raise KeyError(f"Unknown part: {part_id}")

        paths = {part_id: [part_id]}
        queue = deque([part_id])
        while queue:
            current = queue.popleft()
            for parent in self.parents.get(current, []):
                if (parent, current) in self.ignored_links:
                    continue
                if parent in paths:  # already reached by a route at least as short
                    continue
                paths[parent] = paths[current] + [parent]
                queue.append(parent)

        affected = []
        for pid, path in paths.items():
            if pid == part_id:
                continue
            row = self.parts.loc[pid]
            affected.append(AffectedPart(pid, row["name"], row["type"], row["lifecycle_state"],
                                         level=len(path) - 1, path=path))
        affected.sort(key=lambda a: (a.level, a.part_id))

        warnings = [f"BOM loop: {' -> '.join(cycle)} (each part lists the next one as a child). "
                    f"The link {cycle[-2]} -> {cycle[-1]} points back up the BOM and was ignored."
                    for cycle in self.cycles if set(cycle) & paths.keys()]
        return Impact(part_id, affected, warnings)
