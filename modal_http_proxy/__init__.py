"""
modal-http-proxy
================
Run Modal CLI (and any grpclib-based app) through an HTTP CONNECT proxy.

Quick start
-----------
Install::

    pip install modal-http-proxy

Use in place of ``modal``::

    modal-proxy deploy my_app.py
    modal-proxy app list
    modal-proxy run my_function

Or apply the patch programmatically before any Modal imports::

    from modal_http_proxy import apply_patch
    apply_patch()           # reads HTTPS_PROXY / HTTP_PROXY automatically
    # … now import modal and use it normally …

Environment variables
---------------------
``MODAL_HTTP_PROXY``
    Preferred proxy URL.  Falls back to ``HTTPS_PROXY`` / ``https_proxy`` /
    ``HTTP_PROXY`` / ``http_proxy`` if not set.

Supported proxy URL formats::

    host:port
    http://host:port
    http://user:pass@host:port
"""

from modal_http_proxy._patch import apply_patch

__all__ = ["apply_patch"]
__version__ = "0.1.0"
