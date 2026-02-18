"""
CLI entry point: ``modal-proxy <modal-args...>``

Applies the HTTP CONNECT proxy patch to grpclib, then hands off
all arguments to modal's own CLI unchanged.

Examples
--------
::

    modal-proxy deploy modal/clip_endpoint.py
    modal-proxy app list
    modal-proxy run my_script.py::my_function
    modal-proxy serve my_app.py

Environment
-----------
The proxy is read from ``MODAL_HTTP_PROXY`` (preferred) or the standard
``HTTPS_PROXY`` / ``https_proxy`` / ``HTTP_PROXY`` / ``http_proxy`` vars.

To override at call time::

    MODAL_HTTP_PROXY=http://proxy.corp.example.com:8080 modal-proxy deploy ...
"""
from __future__ import annotations

import os
import sys


def main() -> None:
    # ── Strip proxy env vars before modal reads them ─────────────────────────
    # Modal doesn't understand proxy URLs and will try to treat HTTPS_PROXY as
    # a server URL, causing confusing IDNA / connection errors.
    # We save the value, remove it, then apply our own patch.
    proxy_url = (
        os.environ.pop("MODAL_HTTP_PROXY", None)
        or os.environ.pop("HTTPS_PROXY", None)
        or os.environ.pop("https_proxy", None)
        or os.environ.pop("HTTP_PROXY", None)
        or os.environ.pop("http_proxy", None)
    )
    # Also remove variants that could confuse Modal
    for _v in ("GLOBAL_AGENT_HTTP_PROXY", "GLOBAL_AGENT_HTTPS_PROXY"):
        os.environ.pop(_v, None)

    # ── Apply the grpclib patch ───────────────────────────────────────────────
    from modal_http_proxy._patch import apply_patch

    if not apply_patch(proxy_url=proxy_url, verbose=True):
        print(
            "[modal-http-proxy] WARNING: no proxy URL found — "
            "running modal without proxy patch.\n"
            "Set MODAL_HTTP_PROXY=http://host:port to enable.",
            file=sys.stderr,
        )

    # ── Hand off to modal's CLI ───────────────────────────────────────────────
    # Import after the patch so any modal import-time gRPC setup is also patched.
    from modal.__main__ import main as modal_main  # noqa: PLC0415

    sys.exit(modal_main())


if __name__ == "__main__":
    main()
