"""Shared canvas of the architecture page: zones and the slots where a scene may place its nodes.

Every scene draws its own nodes (ids carry a scene prefix), but all scenes share these zones, so a
node is always drawn inside the boundary it really lives in. A zone is shown only while one of its
nodes is visible. Since spec 006 the DNS records live in another account (shared services), owned by
the DNS repository: they get their own zone at the bottom.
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
        "h": 606,
        "label": "AWS account of the environment (one per environment), Region us-east-2",
        "icon": "region",
    },
    {
        "id": "other",
        "x": 1140,
        "y": 44,
        "w": 242,
        "h": 564,
        "label": "Other repos, foundation",
        "inner": True,
    },
    {
        "id": "dns",
        "x": 220,
        "y": 626,
        "w": 1170,
        "h": 164,
        "label": "Shared-services account: DNS repository (other repository)",
    },
]


def _slot(x: int, y: int, w: int) -> dict[str, int]:
    return {"x": x, "y": y, "w": w}


def OUT(y: int) -> dict[str, int]:  # noqa: N802 - slot helpers read like coordinates in the scene files
    """Left column: owner, browser, GitHub."""
    return _slot(18, y, 184)


def X(x: int, y: int) -> dict[str, int]:  # noqa: N802
    """Resource of this repository in the account of the environment, at a free x (232 to 916)."""
    return _slot(x, y, NODE[0])


def OTH(y: int) -> dict[str, int]:  # noqa: N802
    """Resources of other repositories or of the foundation (grey zone, right; y 60 to 548)."""
    return _slot(1150, y, 224)


def DNS(x: int) -> dict[str, int]:  # noqa: N802
    """The DNS repository and its records, in the shared-services account (bottom zone)."""
    return _slot(x, 708, NODE[0])


# x of the free corridor between the resources of this repository and the zone of other repositories
# (vertical lines run here).
LANE_X = 1130
