# modal-http-proxy

Run [Modal](https://modal.com) CLI through an HTTP CONNECT proxy.

Modal's CLI uses gRPC (HTTP/2) which doesn't natively support HTTP CONNECT
proxies.  This package monkey-patches `grpclib` — the transport layer Modal
uses — so every gRPC connection is tunnelled through your proxy first.

Works in **corporate networks**, **Anthropic sandbox environments**, and
anywhere else where outbound connections require an HTTP CONNECT proxy.

## Install

```bash
pip install modal-http-proxy
```

## Usage

Use `modal-proxy` everywhere you'd use `modal`:

```bash
modal-proxy deploy my_app.py
modal-proxy app list
modal-proxy run my_function.py::my_fn
modal-proxy serve my_app.py
```

The proxy is read automatically from standard environment variables:

| Variable | Priority |
|---|---|
| `MODAL_HTTP_PROXY` | 1st (preferred) |
| `HTTPS_PROXY` / `https_proxy` | 2nd |
| `HTTP_PROXY` / `http_proxy` | 3rd |

### Override proxy at call time

```bash
MODAL_HTTP_PROXY=http://proxy.corp.example.com:8080 modal-proxy deploy my_app.py
```

### Authenticated proxies

Include credentials in the URL:

```bash
export MODAL_HTTP_PROXY="http://username:password@proxy.example.com:8080"
modal-proxy deploy my_app.py
```

## Programmatic use

Apply the patch before any Modal imports in your own scripts:

```python
from modal_http_proxy import apply_patch

apply_patch()          # reads proxy from env vars automatically
# or
apply_patch("http://proxy.example.com:8080")

import modal

app = modal.App("my-app")
# ... rest of your Modal code unchanged
```

## How it works

Modal uses [`grpclib`](https://github.com/vmagamedov/grpclib) for all
communication with `api.modal.com:443`.  `grpclib` opens raw TCP connections
via `asyncio.BaseEventLoop.create_connection` without any proxy support.

This package replaces `grpclib.client.Channel._create_connection` with a
version that:

1. Opens a raw TCP socket to the HTTP CONNECT proxy
2. Sends `CONNECT api.modal.com:443 HTTP/1.1` (with `Proxy-Authorization` if credentials are present)
3. Reads the `200 Connection established` response
4. Passes the already-tunnelled socket to asyncio's `create_connection` with `ssl=` and `server_hostname=` intact → TLS handshake + gRPC work as normal

The patch also uses the **system CA store** (not certifi) so that
TLS-intercepting proxies whose CA certificate is installed system-wide are
trusted automatically — no certificate errors.

## TLS-intercepting proxies

Some corporate/cloud proxies (including Anthropic's sandbox proxy) perform
TLS inspection — they present their own certificate instead of the origin
server's.  As long as the proxy's CA certificate is installed in the system
trust store (which it typically is in managed environments), `modal-proxy`
handles this transparently.

## Requirements

- Python 3.9+
- `modal >= 0.60`
- `grpclib >= 0.4`

## License

MIT
