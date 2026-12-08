from __future__ import annotations

from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


def _origin(url: str) -> tuple[str, str | None, int | None]:
    parts = urlsplit(url)
    default_port = {"http": 80, "https": 443}.get(parts.scheme)
    return parts.scheme, parts.hostname, parts.port if parts.port is not None else default_port


class GatewayRedirectHandler(HTTPRedirectHandler):
    """Keep bearer credentials bound to the gateway that received the original request."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        auth = req.get_header("Authorization")
        if auth and _origin(req.full_url) != _origin(newurl):
            raise HTTPError(req.full_url, code, "Authenticated gateway redirect changed origin", headers, fp)
        redirect = super().redirect_request(req, fp, code, msg, headers, newurl)
        if auth and redirect is not None:
            redirect.add_unredirected_header("Authorization", auth)
        return redirect


def open_gateway_request(request: Request, *, timeout: float, bypass_proxy: bool = False):
    handlers = [ProxyHandler({})] if bypass_proxy else []
    return build_opener(*handlers, GatewayRedirectHandler()).open(request, timeout=timeout)
