"""Root domain: root signatures, establishment records, grants, and pin lines.

The canonical modules live here. The historical flat paths
(``change_harness.root_sign``, ``change_harness.root_establishment``,
``change_harness.establishment_records``, ``change_harness.grants``,
``change_harness.pin``, and ``change_harness.pin_lines``) remain re-exporting
compatibility shims. Root custody, the root policy drafter, and root approval
stay in their existing custody/verification modules; this package does not
import them.
"""

from __future__ import annotations

__all__ = [
    "establishment_records",
    "grants",
    "pin",
    "pin_lines",
    "root_establishment",
    "root_sign",
]
