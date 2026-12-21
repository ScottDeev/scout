from app.tools.urls import canonicalize, domain_of


def test_canonicalize_drops_tracking_fragment_and_trailing_slash():
    url = "HTTPS://WWW.Example.com/Article/?utm_source=x&b=2&a=1&fbclid=abc#section"
    assert canonicalize(url) == "https://www.example.com/Article?a=1&b=2"


def test_canonicalize_keeps_path_case_and_real_params():
    assert canonicalize("https://nafdac.gov.ng/Drugs?id=7") == "https://nafdac.gov.ng/Drugs?id=7"


def test_canonicalize_removes_default_port_and_keeps_root():
    assert canonicalize("https://example.com:443") == "https://example.com/"


def test_domain_of_strips_www():
    assert domain_of("https://www.who.int/news") == "who.int"
