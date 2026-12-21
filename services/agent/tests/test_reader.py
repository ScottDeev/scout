import httpx
import pytest
import respx

from app.core.config import Settings
from app.tools.reader import HttpReader
from app.tools.urlguard import UrlGuard

ARTICLE = """<html><head><title>NAFDAC warns on fake antimalarials</title></head><body>
<nav>Home | News</nav>
<article><h1>NAFDAC warns on fake antimalarials</h1>
<p>The agency said falsified artemether-lumefantrine packs were found in three states.</p>
<p>Patients were told to check the scratch code on each pack before buying it from a pharmacy.</p>
<p>Officials added that suspected products should be reported to the nearest NAFDAC office.</p>
</article><footer>Copyright</footer></body></html>"""

PUBLIC = "93.184.215.14"


def make_reader(dns: dict[str, list[str]], allowed: list[str], **limits) -> HttpReader:
    async def resolve(host: str) -> list[str]:
        if host not in dns:
            raise OSError("no such host")
        return dns[host]
    guard = UrlGuard(resolve)
    for url in allowed:
        guard.allow(url)
    settings = Settings(_env_file=None, **limits)
    client = httpx.AsyncClient(follow_redirects=False)
    return HttpReader(guard, settings, client=client)


@respx.mock
async def test_reads_main_text_and_title():
    respx.get("https://news.example/fake-drugs").respond(200, html=ARTICLE)
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/fake-drugs"])
    page = await reader.read("https://news.example/fake-drugs")
    assert page.status == "ok"
    assert "scratch code" in page.text
    assert "Home | News" not in page.text
    assert page.title == "NAFDAC warns on fake antimalarials"
    assert page.content_hash and page.char_count == len(page.text)


async def test_url_not_from_search_is_blocked_without_a_request():
    reader = make_reader({"news.example": [PUBLIC]}, [])
    with respx.mock(assert_all_called=False) as mock:
        route = mock.get("https://news.example/x").respond(200, html=ARTICLE)
        page = await reader.read("https://news.example/x")
    assert page.status == "blocked"
    assert not route.called


@respx.mock
async def test_redirect_to_private_address_is_blocked():
    respx.get("https://news.example/go").respond(302, headers={"location": "http://internal.example/secrets"})
    secrets = respx.get("http://internal.example/secrets").respond(200, text="top secret")
    reader = make_reader({"news.example": [PUBLIC], "internal.example": ["10.0.0.8"]},
                         ["https://news.example/go"])
    page = await reader.read("https://news.example/go")
    assert page.status == "blocked"
    assert "private" in page.reason
    assert not secrets.called


@respx.mock
async def test_public_redirect_is_followed():
    respx.get("https://news.example/old").respond(301, headers={"location": "/new"})
    respx.get("https://news.example/new").respond(200, html=ARTICLE)
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/old"])
    page = await reader.read("https://news.example/old")
    assert page.status == "ok"
    assert page.final_url == "https://news.example/new"


@respx.mock
async def test_too_many_redirects_fails():
    for i in range(5):
        respx.get(f"https://news.example/r{i}").respond(302, headers={"location": f"/r{i + 1}"})
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/r0"])
    page = await reader.read("https://news.example/r0")
    assert page.status == "failed"
    assert page.reason == "too many redirects"


@respx.mock
@pytest.mark.parametrize(("response", "reason"), [
    (httpx.Response(404), "HTTP 404"),
    (httpx.Response(200, content=b"PK\x03\x04", headers={"content-type": "application/zip"}),
     "unsupported content type application/zip"),
])
async def test_unusable_pages_fail_with_a_reason(response, reason):
    respx.get("https://news.example/doc").mock(return_value=response)
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/doc"])
    page = await reader.read("https://news.example/doc")
    assert (page.status, page.reason) == ("failed", reason)


@respx.mock
async def test_oversized_page_fails():
    respx.get("https://news.example/big").respond(200, html=ARTICLE * 50)
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/big"], page_max_bytes=1000)
    page = await reader.read("https://news.example/big")
    assert page.status == "failed"
    assert "size limit" in page.reason


@respx.mock
async def test_timeout_fails_without_raising():
    respx.get("https://slow.example/").mock(side_effect=httpx.ReadTimeout("slow"))
    reader = make_reader({"slow.example": [PUBLIC]}, ["https://slow.example/"])
    page = await reader.read("https://slow.example/")
    assert (page.status, page.reason) == ("failed", "ReadTimeout")


@respx.mock
async def test_text_is_truncated_to_the_limit():
    respx.get("https://news.example/long").respond(200, text="word " * 1000)
    reader = make_reader({"news.example": [PUBLIC]}, ["https://news.example/long"], page_max_chars=100)
    page = await reader.read("https://news.example/long")
    assert len(page.text) == 100
    assert page.char_count == 5000


@respx.mock
async def test_reads_pdf_text_and_title():
    from tests.pdfdata import make_pdf
    respx.get("https://who.example/report.pdf").respond(
        200, content=make_pdf("Falsified antimalarials were found in 3 states", "WHO report"),
        headers={"content-type": "application/pdf"})
    reader = make_reader({"who.example": [PUBLIC]}, ["https://who.example/report.pdf"])
    page = await reader.read("https://who.example/report.pdf")
    assert page.status == "ok"
    assert "Falsified antimalarials" in page.text
    assert page.title == "WHO report"


@respx.mock
async def test_pdf_labelled_as_generic_binary_is_still_read():
    from tests.pdfdata import make_pdf
    respx.get("https://who.example/doc.pdf").respond(
        200, content=make_pdf("Pharmacovigilance report"), headers={"content-type": "application/octet-stream"})
    reader = make_reader({"who.example": [PUBLIC]}, ["https://who.example/doc.pdf"])
    assert (await reader.read("https://who.example/doc.pdf")).status == "ok"


@respx.mock
async def test_corrupt_pdf_fails_with_a_reason():
    respx.get("https://who.example/bad.pdf").respond(
        200, content=b"%PDF-1.4 this is not really a pdf", headers={"content-type": "application/pdf"})
    reader = make_reader({"who.example": [PUBLIC]}, ["https://who.example/bad.pdf"])
    page = await reader.read("https://who.example/bad.pdf")
    assert page.status == "failed"
    assert page.reason.startswith(("unreadable PDF", "no readable text"))


async def test_dead_domain_is_failed_not_blocked():
    reader = make_reader({}, ["https://gone.example/page"])
    page = await reader.read("https://gone.example/page")
    assert (page.status, page.reason) == ("failed", "host not found")


@respx.mock
async def test_bot_check_page_is_failed_not_ok():
    respx.get("https://papers.example/a").respond(
        200, html="<html><head><title>Checking your browser</title></head><body><p>Checking your browser "
                  "before accessing papers.example. Please wait.</p></body></html>")
    reader = make_reader({"papers.example": [PUBLIC]}, ["https://papers.example/a"])
    page = await reader.read("https://papers.example/a")
    assert (page.status, page.reason) == ("failed", "bot check page")


def test_long_article_mentioning_cookies_is_not_a_bot_check():
    from app.tools.reader import looks_like_bot_check
    assert not looks_like_bot_check("Efavirenz study", "Cookies must be enabled. " + "Real findings. " * 200)
