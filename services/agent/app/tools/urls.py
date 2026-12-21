"""URL helpers: canonical form for de-duplication, and the domain for display."""
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

TRACKING_PARAMS = {"fbclid", "gclid", "msclkid", "mc_cid", "mc_eid", "ref", "ref_src"}


def canonicalize(url: str) -> str:
    """Same page → same string: lowercase scheme and host, no fragment, no tracking params, no trailing slash."""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    path = parts.path.rstrip("/") or "/"
    netloc = parts.netloc.lower().removesuffix(":443").removesuffix(":80")
    return urlunsplit((parts.scheme.lower(), netloc, path, urlencode(sorted(query)), ""))


def domain_of(url: str) -> str:
    return (urlsplit(url).hostname or "").removeprefix("www.")
