from __future__ import annotations

import json
import sys
from pathlib import Path

PLAN = Path(__file__).resolve().parents[1] / "docs" / "plan.json"
STATUSES = {"done", "active", "planned", "blocked"}


def load() -> dict:
    return json.loads(PLAN.read_text(encoding="utf-8"))


def check(plan: dict) -> list[str]:
    errors: list[str] = []
    nodes = plan.get("nodes", [])
    ids = [node.get("id") for node in nodes]
    if len(ids) != len(set(ids)):
        errors.append("duplicate node id")
    known = set(ids)
    current = plan.get("current")
    if current not in known:
        errors.append(f"current node does not exist: {current}")
    by_id = {node["id"]: node for node in nodes if node.get("id")}

    for node in nodes:
        node_id = node.get("id")
        if not node_id:
            errors.append("node without id")
            continue
        if node.get("status") not in STATUSES:
            errors.append(f"{node_id}: invalid status")
        for dep in node.get("depends_on", []):
            if dep not in known:
                errors.append(f"{node_id}: missing dependency {dep}")
        if node.get("status") == "done":
            if not node.get("evidence"):
                errors.append(f"{node_id}: done without evidence")
            for dep in node.get("depends_on", []):
                if by_id.get(dep, {}).get("status") != "done":
                    errors.append(f"{node_id}: done but dependency {dep} is not done")
        if node.get("status") == "active":
            for dep in node.get("depends_on", []):
                if by_id.get(dep, {}).get("status") != "done":
                    errors.append(f"{node_id}: active but dependency {dep} is not done")

    visiting: set[str] = set()
    visited: set[str] = set()

    def visit(node_id: str) -> None:
        if node_id in visiting:
            errors.append(f"cycle detected at {node_id}")
            return
        if node_id in visited:
            return
        visiting.add(node_id)
        for dep in by_id.get(node_id, {}).get("depends_on", []):
            visit(dep)
        visiting.remove(node_id)
        visited.add(node_id)

    for node_id in by_id:
        visit(node_id)
    return errors


def main(argv: list[str] | None = None) -> int:
    plan = load()
    errors = check(plan)
    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    current = plan["current"]
    node = next(item for item in plan["nodes"] if item["id"] == current)
    print(f"plan ok; current={current}: {node['title']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
