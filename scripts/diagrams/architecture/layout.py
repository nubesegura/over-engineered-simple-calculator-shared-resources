"""Shared canvas of the architecture page: zones and the slots where a scene may place its nodes.

Every scene draws its own nodes (ids carry a scene prefix), but all scenes share these zones, so a
node is always drawn inside the boundary it really lives in. A zone is shown only while one of its
nodes is visible.
"""

from typing import Any

SIZE = [1400, 800]
NODE = [196, 56]

ZONES: list[dict[str, Any]] = [
    {"id": "out", "x": 10, "y": 10, "w": 200, "h": 780, "label": "Owner, internet and GitHub"},
    {
        "id": "aws",
        "x": 220,
        "y": 10,
        "w": 1170,
        "h": 780,
        "label": "AWS account of the environment (one per environment), Region us-east-2",
        "icon": "region",
    },
    {
        "id": "other",
        "x": 1140,
        "y": 44,
        "w": 242,
        "h": 738,
        "label": "Other repos, foundation",
        "inner": True,
    },
]


def _slot(x: int, y: int, w: int) -> dict[str, int]:
    return {"x": x, "y": y, "w": w}


def OUT(y: int) -> dict[str, int]:  # noqa: N802 - slot helpers read like coordinates in the scene files
    """Left column: owner, browser, GitHub, the owner's machine."""
    return _slot(18, y, 184)


def C(col: int, y: int) -> dict[str, int]:  # noqa: N802
    """Resources of this repository inside the account: columns 0 to 3, 196 wide, 32 apart."""
    return _slot(232 + 228 * col, y, NODE[0])


def X(x: int, y: int) -> dict[str, int]:  # noqa: N802
    """Resource of this repository at a free x (between 232 and 916).

    Used when a scene needs wider gaps for labels.
    """
    return _slot(x, y, NODE[0])


def OTH(y: int) -> dict[str, int]:  # noqa: N802
    """Resources of other repositories or of the account foundation (grey dashed zone, right)."""
    return _slot(1150, y, 224)


# x of the free corridor between column 3 and the zone of other repositories
# (vertical lines run here).
LANE_X = 1130
