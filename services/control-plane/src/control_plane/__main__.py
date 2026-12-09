"""Standalone control-plane entrypoint.

The core ``ch`` CLI intentionally stays usable without server dependencies.
The one product image, however, should start the service without borrowing the
core CLI. This module is that separate process entrypoint.
"""

from __future__ import annotations

import os


def main() -> int:
    import uvicorn

    host = os.environ.get("CHANGE_HARNESS_HOST", "0.0.0.0")
    port = int(os.environ.get("CHANGE_HARNESS_PORT", "8765"))
    uvicorn.run(
        "control_plane.api.app:create_app",
        factory=True,
        host=host,
        port=port,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
