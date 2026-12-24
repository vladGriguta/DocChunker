"""Nests a flat list of document elements, for every input format."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any


def build_hierarchy(elements: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Place elements under their headings and list items under their parents.

    - A heading holds everything up to the next heading of the same or a
      higher rank.
    - A list item holds the deeper items below it, also when they belong to
      another list (bullets under a numbered step).
    - A paragraph marked ``continues_list`` belongs to the item above it. Any
      other paragraph or table ends the list.
    """
    roots: list[dict[str, Any]] = []
    open_nodes: list[dict[str, Any]] = []  # from the outermost to the current one

    def attach(node: dict[str, Any]) -> None:
        (open_nodes[-1]["children"] if open_nodes else roots).append(node)

    def close_lists() -> None:
        while open_nodes and open_nodes[-1]["type"] in ("list_item", "list_container"):
            open_nodes.pop()

    for element in elements:
        node = {**element, "children": []}
        continues_list = node.pop("continues_list", False)

        if node["type"] == "heading":
            close_lists()
            while open_nodes and open_nodes[-1]["level"] >= node["level"]:
                open_nodes.pop()
            attach(node)
            open_nodes.append(node)

        elif node["type"] == "list_item":
            level, num_id = node["level"], node["num_id"]
            # Close items that this one is not nested under.
            while open_nodes and open_nodes[-1]["type"] in ("list_item", "list_container") \
                    and open_nodes[-1]["level"] >= level:
                same_list = (open_nodes[-1]["type"] == "list_container"
                             and open_nodes[-1]["level"] == level
                             and open_nodes[-1]["num_id"] == num_id)
                if same_list:
                    break
                open_nodes.pop()
            top = open_nodes[-1] if open_nodes else None
            if not (top and top["type"] == "list_container" and top["level"] == level
                    and top["num_id"] == num_id):
                container = {"type": "list_container", "level": level,
                             "num_id": num_id, "children": []}
                attach(container)
                open_nodes.append(container)
            attach(node)
            open_nodes.append(node)

        elif continues_list and open_nodes and open_nodes[-1]["type"] == "list_item":
            attach(node)

        else:
            close_lists()
            attach(node)

    return roots
