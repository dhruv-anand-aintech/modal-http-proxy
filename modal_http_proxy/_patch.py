"""
Core patch: route grpclib connections through an HTTP CONNECT proxy.

grpclib uses asyncio's loop.create_connection() directly.
We replace Channel._create_connection() with a version that:
  1. Opens a raw TCP socket to the HTTP CONNECT proxy
  2. Sends CONNECT host:port HTTP/1.1  (with Proxy-Authorization if needed)
  3. Reads the 200 response
  4. Hands the already-tunnelled socket to asyncio for TLS + H2

The system CA store is used (not certifi) so that TLS-intercepting corporate
proxies whose CA is installed system-wide are trusted automatically.
"""
from __future__ import annotations

import asyncio
import base64
import socket
import ssl as _ssl_mod
import urllib.parse
from typing import Optional


def _parse_proxy(raw: str) -> tuple[str, int, Optional[str]]:
    """
    Parse a proxy URL into (host, port, Proxy-Authorization-header-value).

    Handles:
      host:port
      http://host:port
      http://user:pass@host:port
    """
    if "://" not in raw:
        raw = "http://" + raw
    p = urllib.parse.urlparse(raw)
    host = p.hostname
    port = p.port or 8080
    auth: Optional[str] = None
    if p.username:
        cred = (
            urllib.parse.unquote(p.username)
            + ":"
            + urllib.parse.unquote(p.password or "")
        )
        auth = "Basic " + base64.b64encode(cred.encode()).decode()
    return host, port, auth


def _make_patched_create_connection(proxy_host: str, proxy_port: int,
                                    proxy_auth: Optional[str]):
    """Return a replacement for grpclib.client.Channel._create_connection."""

    async def _proxied_create_connection(self):  # noqa: ANN001
        # Unix-socket paths are local — no proxy needed.
        if self._path is not None:
            _, protocol = await self._loop.create_unix_connection(
                self._protocol_factory,
                self._path,
                ssl=self._ssl,
                server_hostname=(
                    self._config.ssl_target_name_override
                    if self._ssl is not None else None
                ),
            )
            return protocol

        host = self._host
        port = self._port
        loop = asyncio.get_event_loop()

        # ── Step 1: raw TCP socket → proxy ──────────────────────────────────
        raw_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        raw_sock.setblocking(False)
        try:
            await loop.sock_connect(raw_sock, (proxy_host, proxy_port))
        except OSError as exc:
            raw_sock.close()
            raise ConnectionError(
                f"[modal-http-proxy] Cannot reach proxy "
                f"{proxy_host}:{proxy_port}: {exc}"
            ) from exc

        # ── Step 2: HTTP CONNECT request ─────────────────────────────────────
        lines = [
            f"CONNECT {host}:{port} HTTP/1.1",
            f"Host: {host}:{port}",
        ]
        if proxy_auth:
            lines.append(f"Proxy-Authorization: {proxy_auth}")
        lines.append("\r\n")
        await loop.sock_sendall(raw_sock, "\r\n".join(lines).encode())

        # ── Step 3: Read proxy response ──────────────────────────────────────
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = await loop.sock_recv(raw_sock, 4096)
            if not chunk:
                raw_sock.close()
                raise ConnectionError(
                    "[modal-http-proxy] Proxy closed connection during CONNECT"
                )
            buf += chunk

        status_line = buf.split(b"\r\n")[0]
        if b" 200" not in status_line:
            raw_sock.close()
            raise ConnectionError(
                "[modal-http-proxy] HTTP CONNECT failed: "
                + status_line.decode(errors="replace")
            )

        # ── Step 4: TLS + gRPC over the tunnelled socket ─────────────────────
        # Use the system CA store (not certifi) so TLS-intercepting proxies
        # whose CA is installed system-wide are trusted automatically.
        # Set ALPN to h2 so HTTP/2 is negotiated (required for gRPC).
        if self._ssl is not None and self._ssl is not False:
            ssl_ctx = _ssl_mod.create_default_context()
            ssl_ctx.set_alpn_protocols(["h2"])
        else:
            ssl_ctx = None

        server_hostname = (
            self._config.ssl_target_name_override or host
            if ssl_ctx is not None else None
        )

        _, protocol = await loop.create_connection(
            self._protocol_factory,
            ssl=ssl_ctx,
            sock=raw_sock,
            server_hostname=server_hostname,
        )
        return protocol

    return _proxied_create_connection


def apply_patch(proxy_url: Optional[str] = None,
                verbose: bool = True) -> bool:
    """
    Monkey-patch grpclib so all gRPC connections go through an HTTP CONNECT proxy.

    Parameters
    ----------
    proxy_url : str, optional
        Proxy URL in any of these formats::

            host:port
            http://host:port
            http://user:pass@host:port

        If omitted, the value is read from the first set environment variable
        in this order: ``MODAL_HTTP_PROXY``, ``HTTPS_PROXY``, ``https_proxy``,
        ``HTTP_PROXY``, ``http_proxy``.

    verbose : bool
        Print a one-line confirmation when the patch is applied.

    Returns
    -------
    bool
        True if the patch was applied, False if no proxy was found/configured.

    Raises
    ------
    ImportError
        If grpclib is not installed (i.e. modal is not installed).
    """
    import os

    raw = proxy_url or (
        os.environ.get("MODAL_HTTP_PROXY")
        or os.environ.get("HTTPS_PROXY")
        or os.environ.get("https_proxy")
        or os.environ.get("HTTP_PROXY")
        or os.environ.get("http_proxy")
    )

    if not raw:
        return False

    import grpclib.client  # noqa: PLC0415

    host, port, auth = _parse_proxy(raw)

    grpclib.client.Channel._create_connection = _make_patched_create_connection(
        host, port, auth
    )

    if verbose:
        print(
            f"[modal-http-proxy] gRPC → HTTP CONNECT proxy {host}:{port}",
            flush=True,
        )

    return True
