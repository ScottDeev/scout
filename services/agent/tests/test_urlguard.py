import pytest

from app.tools.urlguard import BlockedURL, HostNotFound, UrlGuard, is_public


def fake_resolver(table: dict[str, list[str]]):
    async def resolve(host: str) -> list[str]:
        if host not in table:
            raise OSError("no such host")
        return table[host]
    return resolve


@pytest.mark.parametrize("address", [
    "127.0.0.1", "10.0.0.5", "172.16.3.4", "192.168.1.1", "169.254.169.254",   # metadata endpoint
    "100.64.0.1", "0.0.0.0", "::1", "fd00::1", "fe80::1", "::ffff:127.0.0.1", "224.0.0.1",
])
def test_reserved_addresses_are_not_public(address):
    assert not is_public(address)


@pytest.mark.parametrize("address", ["8.8.8.8", "102.89.32.10", "2606:4700:4700::1111"])
def test_public_addresses(address):
    assert is_public(address)


async def test_url_not_from_search_is_blocked():
    guard = UrlGuard(fake_resolver({"example.com": ["93.184.215.14"]}))
    with pytest.raises(BlockedURL, match="not returned by a search"):
        await guard.check_allowed("https://example.com/page")


async def test_allowed_url_matches_after_canonicalizing():
    guard = UrlGuard(fake_resolver({"example.com": ["93.184.215.14"]}))
    guard.allow("https://example.com/page/?utm_source=tavily")
    await guard.check_allowed("https://EXAMPLE.com/page")


async def test_allowed_url_resolving_to_private_address_is_blocked():
    guard = UrlGuard(fake_resolver({"intranet.example": ["10.1.2.3"]}))
    guard.allow("http://intranet.example/admin")
    with pytest.raises(BlockedURL, match="private or reserved"):
        await guard.check_allowed("http://intranet.example/admin")


async def test_any_private_answer_blocks_the_host():
    guard = UrlGuard(fake_resolver({"mixed.example": ["93.184.215.14", "127.0.0.1"]}))
    with pytest.raises(BlockedURL):
        await guard.check_destination("https://mixed.example/")


@pytest.mark.parametrize("url", ["file:///etc/passwd", "ftp://example.com/x", "gopher://example.com"])
async def test_non_http_schemes_are_blocked(url):
    with pytest.raises(BlockedURL, match="scheme"):
        await UrlGuard(fake_resolver({})).check_destination(url)


async def test_unresolvable_host_is_not_found_rather_than_blocked():
    with pytest.raises(HostNotFound):
        await UrlGuard(fake_resolver({})).check_destination("https://nowhere.invalid/")
