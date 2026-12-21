import httpx
import pytest
import respx

from app.core.config import Settings
from app.tools.literature import EFETCH_URL, NcbiReader, RoutingReader, ncbi_record
from app.tools.urlguard import UrlGuard

PMC_XML = """<pmc-articleset><article><front><article-meta>
<title-group><article-title>CYP2B6 genotype and efavirenz exposure</article-title></title-group>
<abstract><p>Slow metabolisers had higher plasma levels.</p></abstract></article-meta></front>
<body><sec><title>Results</title><p>The 516G&gt;T allele frequency was 0.38.</p></sec></body>
</article></pmc-articleset>"""

PUBMED_XML = """<PubmedArticleSet><PubmedArticle><MedlineCitation><Article>
<ArticleTitle>Allele frequencies of CYP2B6 in Nigerians</ArticleTitle>
<Abstract><AbstractText Label="BACKGROUND">Polymorphisms matter.</AbstractText>
<AbstractText Label="RESULTS">The T allele was common.</AbstractText></Abstract>
</Article></MedlineCitation></PubmedArticle></PubmedArticleSet>"""


@pytest.mark.parametrize(("url", "expected"), [
    ("https://pmc.ncbi.nlm.nih.gov/articles/PMC8462442/", ("pmc", "8462442")),
    ("https://www.ncbi.nlm.nih.gov/pmc/articles/PMC5843229", ("pmc", "5843229")),
    ("https://pubmed.ncbi.nlm.nih.gov/26938766/", ("pubmed", "26938766")),
    ("http://www.ncbi.nlm.nih.gov/pubmed/24522178", ("pubmed", "24522178")),
    ("https://www.ncbi.nlm.nih.gov/books/NBK1234/", None),
    ("https://evil.example/articles/PMC123", None),
])
def test_ncbi_record(url, expected):
    assert ncbi_record(url) == expected


def reader_allowing(*urls: str) -> NcbiReader:
    guard = UrlGuard()
    for url in urls:
        guard.allow(url)
    return NcbiReader(guard, Settings(_env_file=None), client=httpx.AsyncClient())


@respx.mock
async def test_pmc_article_is_read_through_efetch():
    route = respx.get(EFETCH_URL, params={"db": "pmc", "id": "8462442"}).respond(200, text=PMC_XML)
    url = "https://pmc.ncbi.nlm.nih.gov/articles/PMC8462442/"
    page = await reader_allowing(url).read(url)
    assert route.called
    assert (page.status, page.fetched_via) == ("ok", "ncbi")
    assert page.title == "CYP2B6 genotype and efavirenz exposure"
    assert "Slow metabolisers" in page.text and "0.38" in page.text


@respx.mock
async def test_pubmed_abstract_keeps_section_labels():
    respx.get(EFETCH_URL, params={"db": "pubmed", "id": "26938766"}).respond(200, text=PUBMED_XML)
    url = "https://pubmed.ncbi.nlm.nih.gov/26938766/"
    page = await reader_allowing(url).read(url)
    assert page.text == "BACKGROUND: Polymorphisms matter.\n\nRESULTS: The T allele was common."


async def test_ncbi_reader_respects_the_allow_list():
    page = await reader_allowing().read("https://pubmed.ncbi.nlm.nih.gov/26938766/")
    assert page.status == "blocked"


@respx.mock
async def test_ncbi_errors_become_failed_pages():
    respx.get(EFETCH_URL).respond(503)
    url = "https://pubmed.ncbi.nlm.nih.gov/1/"
    page = await reader_allowing(url).read(url)
    assert (page.status, page.reason) == ("failed", "HTTP 503")


class Recorder:
    def __init__(self):
        self.urls = []

    async def read(self, url):
        self.urls.append(url)
        return "general"


async def test_routing_sends_only_ncbi_urls_to_ncbi():
    general = Recorder()
    ncbi = reader_allowing()
    router = RoutingReader(ncbi, general)
    assert await router.read("https://who.example/report") == "general"
    assert (await router.read("https://pubmed.ncbi.nlm.nih.gov/5/")).status == "blocked"
    assert general.urls == ["https://who.example/report"]
