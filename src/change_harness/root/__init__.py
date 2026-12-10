"""Root domain: root signatures, custody, establishment records, grants, and pins.

The canonical modules live here. The historical flat paths
(``change_harness.root_sign``, ``change_harness.root_establishment``,
``change_harness.establishment_records``, ``change_harness.grants``,
``change_harness.pin``, ``change_harness.pin_lines``, and
``change_harness.root_custody``) remain re-exporting compatibility shims. The
root policy drafter and root approval evaluation stay in their existing
custody/verification modules; this package does not import them.
"""

from __future__ import annotations

__all__ = [
    "establishment_records",
    "grants",
    "pin",
    "pin_lines",
    "root_custody",
    "root_establishment",
    "root_sign",
]
