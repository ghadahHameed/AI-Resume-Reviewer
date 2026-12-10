import json
import socket

import pytest
import urllib3
from urllib3 import HTTPHeaderDict

from app.core.config import URL_MAX_REDIRECTS, URL_MAX_RESPONSE_SIZE
from app.core.exceptions import (
    InvalidURLError,
    NoExtractableTextError,
    URLFetchError
)
from app.services import url_parser
from app.services.url_parser import (
    FetchedPage,
    fetch_url,
    is_public_ip,
    page_to_text,
    parse_target,
    read_url,
    resolve_public_ip
)


PUBLIC_IP = "93.184.215.14"

JOB_WORDS = " ".join(["Responsible for building SQL reports."] * 10)


# ---------- Fakes: no real DNS or network ----------

class FakeResponse:

    def __init__(self, status=200, headers=None, body=b""):
        self.status = status
        self.headers = HTTPHeaderDict(headers or {"Content-Type": "text/html"})
        self.body = body

    def stream(self, amount):
        for start in range(0, len(self.body), amount):
            yield self.body[start:start + amount]

    def release_conn(self):
        pass


@pytest.fixture
def public_dns(monkeypatch):
    """Every hostname resolves to a public IP, literal IPs to themselves."""

    def fake_getaddrinfo(host, port, type=0):
        try:
            ip = str(url_parser.ipaddress.ip_address(host))
        except ValueError:
            ip = PUBLIC_IP

        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))]

    monkeypatch.setattr(url_parser.socket, "getaddrinfo", fake_getaddrinfo)


@pytest.fixture
def fake_server(monkeypatch, public_dns):
    """Queue of responses returned by send_request, plus the requests seen."""

    state = {"responses": [], "requests": []}

    def fake_send_request(target, ip):
        state["requests"].append((target, ip))
        return state["responses"].pop(0)

    monkeypatch.setattr(url_parser, "send_request", fake_send_request)

    return state


# ---------- parse_target ----------

def test_parse_target_https_default_port():
    target = parse_target("https://jobs.example.com/careers/123?ref=x")

    assert target.scheme == "https"
    assert target.hostname == "jobs.example.com"
    assert target.port == 443
    assert target.path == "/careers/123?ref=x"


@pytest.mark.parametrize(
    "url",
    [
        "ftp://example.com/job",
        "file:///etc/passwd",
        "https://example.com:8080/job",
        "http://example.com:22/",
        "https://user:pass@example.com/job",
        "not a url",
    ]
)
def test_parse_target_rejects_unsafe_urls(url):
    with pytest.raises(InvalidURLError):
        parse_target(url)


# ---------- is_public_ip ----------

@pytest.mark.parametrize(
    "ip",
    [
        "127.0.0.1",          # loopback
        "10.0.0.5",           # private
        "172.16.0.1",         # private
        "192.168.1.1",        # private (home router)
        "169.254.169.254",    # cloud metadata (link-local)
        "100.64.0.1",         # carrier-grade NAT
        "0.0.0.0",            # unspecified
        "224.0.0.1",          # multicast
        "::1",                # IPv6 loopback
        "fc00::1",            # IPv6 private
        "fe80::1%eth0",       # IPv6 link-local with zone
        "::ffff:127.0.0.1",   # IPv4-mapped loopback
    ]
)
def test_internal_addresses_are_blocked(ip):
    assert not is_public_ip(ip)


@pytest.mark.parametrize("ip", ["8.8.8.8", PUBLIC_IP, "2606:4700::1111"])
def test_public_addresses_are_allowed(ip):
    assert is_public_ip(ip)


# ---------- resolve_public_ip ----------

def fake_dns(monkeypatch, ips):
    monkeypatch.setattr(
        url_parser.socket,
        "getaddrinfo",
        lambda host, port, type=0: [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", (ip, port))
            for ip in ips
        ]
    )


def test_resolve_public_ip(monkeypatch):
    fake_dns(monkeypatch, [PUBLIC_IP])

    assert resolve_public_ip("jobs.example.com", 443) == PUBLIC_IP


def test_hostname_pointing_to_internal_ip_is_blocked(monkeypatch):
    fake_dns(monkeypatch, ["127.0.0.1"])

    with pytest.raises(InvalidURLError):
        resolve_public_ip("evil.example.com", 443)


def test_hostname_with_any_internal_ip_is_blocked(monkeypatch):
    fake_dns(monkeypatch, [PUBLIC_IP, "10.0.0.5"])

    with pytest.raises(InvalidURLError):
        resolve_public_ip("mixed.example.com", 443)


def test_unknown_hostname(monkeypatch):

    def failing_getaddrinfo(host, port, type=0):
        raise socket.gaierror("not found")

    monkeypatch.setattr(url_parser.socket, "getaddrinfo", failing_getaddrinfo)

    with pytest.raises(URLFetchError):
        resolve_public_ip("does-not-exist.example", 443)


# ---------- fetch_url ----------

def test_fetch_connects_to_the_validated_ip(fake_server):
    fake_server["responses"] = [FakeResponse(body=b"<p>Hi</p>")]

    page = fetch_url("https://jobs.example.com/1")

    target, ip = fake_server["requests"][0]

    assert ip == PUBLIC_IP                    # IP pinning
    assert target.hostname == "jobs.example.com"
    assert page.body == b"<p>Hi</p>"


def test_fetch_follows_safe_redirect(fake_server):
    fake_server["responses"] = [
        FakeResponse(302, {"Location": "/jobs/2"}),
        FakeResponse(body=b"<p>Job</p>")
    ]

    fetch_url("https://jobs.example.com/1")

    assert fake_server["requests"][1][0].path == "/jobs/2"


def test_redirect_to_internal_address_is_blocked(fake_server):
    fake_server["responses"] = [
        FakeResponse(302, {"Location": "http://169.254.169.254/latest/meta-data/"})
    ]

    with pytest.raises(InvalidURLError):
        fetch_url("https://jobs.example.com/1")

    # The internal address was never requested
    assert len(fake_server["requests"]) == 1


def test_too_many_redirects(fake_server):
    fake_server["responses"] = [
        FakeResponse(302, {"Location": "/again"})
        for _ in range(URL_MAX_REDIRECTS + 1)
    ]

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/1")


def test_error_status(fake_server):
    fake_server["responses"] = [FakeResponse(404)]

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/missing")


def test_non_html_content_is_rejected(fake_server):
    fake_server["responses"] = [
        FakeResponse(headers={"Content-Type": "application/pdf"}, body=b"%PDF")
    ]

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/file.pdf")


def test_declared_large_response_is_rejected(fake_server):
    fake_server["responses"] = [
        FakeResponse(headers={
            "Content-Type": "text/html",
            "Content-Length": str(URL_MAX_RESPONSE_SIZE + 1)
        })
    ]

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/1")


def test_streamed_large_response_is_rejected(fake_server):
    # No Content-Length header: the limit is enforced while reading
    fake_server["responses"] = [
        FakeResponse(body=b"a" * (URL_MAX_RESPONSE_SIZE + 1))
    ]

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/1")


def test_connection_errors_are_wrapped(monkeypatch, public_dns):

    def failing_send_request(target, ip):
        raise urllib3.exceptions.ConnectTimeoutError("timed out")

    monkeypatch.setattr(url_parser, "send_request", failing_send_request)

    with pytest.raises(URLFetchError):
        fetch_url("https://jobs.example.com/1")


def test_literal_internal_ip_url_is_blocked():
    # Real resolution of a literal IP: no network needed
    with pytest.raises(InvalidURLError):
        fetch_url("http://127.0.0.1/admin")


# ---------- page_to_text ----------

def html_page(html: str) -> FetchedPage:
    return FetchedPage("text/html", "utf-8", html.encode())


def test_job_posting_json_ld_is_preferred():
    posting = {
        "@context": "https://schema.org",
        "@type": "JobPosting",
        "title": "Data Analyst",
        "description": "<p>Analyze data with <b>SQL</b>.</p>",
        "skills": ["Python", "Tableau"]
    }

    html = f"""
    <html><body>
      <nav>Home | About | Login</nav>
      <script type="application/ld+json">{json.dumps(posting)}</script>
      <p>Cookie banner text</p>
    </body></html>
    """

    text = page_to_text(html_page(html))

    assert "Job title: Data Analyst" in text
    assert "SQL" in text
    assert "Python" in text
    assert "Cookie banner" not in text
    assert "Login" not in text


def test_job_posting_inside_graph():
    data = {"@graph": [{"@type": "Organization"},
                       {"@type": "JobPosting", "title": "ML Engineer"}]}

    html = f'<script type="application/ld+json">{json.dumps(data)}</script>'

    assert "ML Engineer" in page_to_text(html_page(html))


def test_visible_text_fallback_removes_noise():
    html = """
    <html><body>
      <header>Site header</header>
      <nav>Menu</nav>
      <main><h1>Backend Developer</h1><p>Required: Python</p></main>
      <script>trackUser()</script>
      <footer>Copyright</footer>
    </body></html>
    """

    text = page_to_text(html_page(html))

    assert "Backend Developer" in text
    assert "Required: Python" in text

    for noise in ["Site header", "Menu", "trackUser", "Copyright"]:
        assert noise not in text


def test_plain_text_page():
    page = FetchedPage("text/plain", "utf-8", b"Hiring: Data Analyst")

    assert page_to_text(page) == "Hiring: Data Analyst"


def test_broken_json_ld_falls_back_to_visible_text():
    html = """
    <script type="application/ld+json">{ not valid json</script>
    <main><p>Hiring a Data Engineer</p></main>
    """

    assert "Hiring a Data Engineer" in page_to_text(html_page(html))


# ---------- read_url ----------

def test_read_url_returns_job_text(fake_server):
    fake_server["responses"] = [
        FakeResponse(body=f"<main><p>{JOB_WORDS}</p></main>".encode())
    ]

    assert "SQL reports" in read_url("https://jobs.example.com/1")


def test_read_url_with_too_little_text(fake_server):
    # e.g. a login wall or a JavaScript-only page
    fake_server["responses"] = [
        FakeResponse(body=b"<main><p>Please sign in to continue</p></main>")
    ]

    with pytest.raises(NoExtractableTextError, match="paste the text"):
        read_url("https://www.linkedin.com/jobs/view/1")


# ---------- Real network (live) ----------

@pytest.mark.live
def test_live_fetch_public_page():
    # Exercises real DNS, IP pinning and HTTPS certificate verification
    page = fetch_url("https://example.com/")

    assert page.content_type == "text/html"
    assert b"Example Domain" in page.body
