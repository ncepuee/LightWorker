from urllib.error import HTTPError
from urllib.request import Request

import pytest

from lightworker.gateway_http import GatewayRedirectHandler


def test_gateway_redirect_preserves_authorization_only_on_its_origin():
    handler = GatewayRedirectHandler()
    req = Request("https://gateway.example/v1", headers={"Authorization": "Bearer fixture"})
    allowed = handler.redirect_request(req, None, 302, "Moved", {}, "https://GATEWAY.example:443/v2")
    assert allowed.get_header("Authorization") == "Bearer fixture"

    for target in ("https://other.example/v1", "https://gateway.example:8443/v1", "http://gateway.example/v1"):
        with pytest.raises(HTTPError, match="changed origin"):
            handler.redirect_request(allowed, None, 302, "Moved", {}, target)
