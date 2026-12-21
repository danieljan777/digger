import httpx
import pytest

from digger.http import ApiError


def test_429_waits_retry_after_then_succeeds(client_factory, respx_mock):
    route = respx_mock.get("https://api.test/x").mock(side_effect=[
        httpx.Response(429, headers={"Retry-After": "3"}), httpx.Response(200, json={"ok": 1})])
    c, sleeps = client_factory()
    assert c.get_json("/x") == {"ok": 1} and sleeps == [3] and route.call_count == 2


def test_5xx_backoff_then_raises(client_factory, respx_mock):
    respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(503))
    c, sleeps = client_factory()
    with pytest.raises(ApiError) as e:
        c.get_json("/x")
    assert e.value.status == 503 and sleeps == [0.5, 1, 2, 4]


def test_cache_hit_skips_network(client_factory, respx_mock):
    route = respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(200, json={"a": 1}))
    c, _ = client_factory(cache_ttl_s=60)
    c.get_json("/x", {"q": "1"})
    assert c.get_json("/x", {"q": "1"}) == {"a": 1}
    assert route.call_count == 1


def test_min_interval_enforced(client_factory, respx_mock):
    respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(200, json={}))
    c, sleeps = client_factory(min_interval_s=1.1)
    c.get_json("/x")
    c.get_json("/x")
    assert any(s > 0 for s in sleeps)


def test_404_raises_without_retry(client_factory, respx_mock):
    route = respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(404))
    c, sleeps = client_factory()
    with pytest.raises(ApiError):
        c.get_json("/x")
    assert route.call_count == 1 and sleeps == []


def test_auth_header_and_send_json_204(client_factory, respx_mock):
    route = respx_mock.put("https://api.test/p").mock(return_value=httpx.Response(204))
    c, _ = client_factory(auth=lambda: "TOKEN")
    assert c.send_json("PUT", "/p", json={"a": 1}) is None
    assert route.calls.last.request.headers["Authorization"] == "Bearer TOKEN"


def test_get_bytes_absolute_url(client_factory, respx_mock):
    respx_mock.get("https://cdn.test/a.mp3").mock(return_value=httpx.Response(200, content=b"ID3"))
    c, _ = client_factory()
    assert c.get_bytes("https://cdn.test/a.mp3") == b"ID3"


def test_endless_429_gives_up(client_factory, respx_mock):
    respx_mock.get("https://api.test/x").mock(return_value=httpx.Response(429, headers={"Retry-After": "1"}))
    c, sleeps = client_factory()
    with pytest.raises(ApiError) as e:
        c.get_json("/x")
    assert e.value.status == 429 and sleeps == [1] * 5
