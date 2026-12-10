import ipaddress
import json
import socket
import time
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import certifi
import urllib3
from bs4 import BeautifulSoup

from app.core.config import (
    URL_ALLOWED_CONTENT_TYPES,
    URL_ALLOWED_PORTS,
    URL_MAX_REDIRECTS,
    URL_MAX_RESPONSE_SIZE,
    URL_MIN_JOB_WORDS,
    URL_TIMEOUT_SECONDS
)
from app.core.exceptions import (
    InvalidURLError,
    NoExtractableTextError,
    URLFetchError
)
from app.core.validators import validate_url


FALLBACK_MESSAGE = (
    "Couldn't read the job description from this link. "
    "Please paste the text or upload a screenshot instead."
)

REDIRECT_STATUSES = {301, 302, 303, 307, 308}


@dataclass
class Target:
    scheme: str
    hostname: str
    port: int
    path: str


@dataclass
class FetchedPage:
    content_type: str
    charset: str | None
    body: bytes


# ---------- Step 1: is the URL itself allowed? ----------

def parse_target(url: str) -> Target:

    validate_url(url)   # http/https + hostname

    parsed = urlparse(url)

    if parsed.username or parsed.password:
        raise InvalidURLError("URLs with credentials are not allowed")

    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
    except ValueError as e:
        raise InvalidURLError("Invalid URL port") from e

    if port not in URL_ALLOWED_PORTS:
        raise InvalidURLError("Only standard web ports are allowed")

    path = parsed.path or "/"

    if parsed.query:
        path += "?" + parsed.query

    return Target(parsed.scheme, parsed.hostname, port, path)


# ---------- Step 2: does the hostname point to the public internet? ----------

def is_public_ip(ip_text: str) -> bool:

    # Remove an IPv6 zone such as "fe80::1%eth0"
    ip = ipaddress.ip_address(ip_text.split("%")[0])

    # "::ffff:127.0.0.1" is really 127.0.0.1
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped

    # is_global is False for loopback, private, link-local (cloud metadata
    # 169.254.169.254), shared, reserved and unspecified addresses.
    return ip.is_global and not ip.is_multicast


def resolve_public_ip(hostname: str, port: int) -> str:

    try:
        infos = socket.getaddrinfo(hostname, port, type=socket.SOCK_STREAM)
    except (socket.gaierror, UnicodeError) as e:
        raise URLFetchError("Could not find this website") from e

    ips = list(dict.fromkeys(info[4][0] for info in infos))

    if not ips:
        raise URLFetchError("Could not find this website")

    # If any address is internal, reject the whole hostname.
    if not all(is_public_ip(ip) for ip in ips):
        raise InvalidURLError("This address is not allowed")

    return ips[0]


# ---------- Step 3: connect to the exact IP that was checked ----------

def send_request(target: Target, ip: str) -> urllib3.BaseHTTPResponse:

    # Connecting to the validated IP (not the hostname) prevents DNS
    # rebinding. HTTPS still verifies the certificate for the hostname.
    timeout = urllib3.Timeout(
        connect=URL_TIMEOUT_SECONDS,
        read=URL_TIMEOUT_SECONDS
    )

    if target.scheme == "https":
        pool = urllib3.HTTPSConnectionPool(
            ip,
            target.port,
            timeout=timeout,
            retries=False,
            cert_reqs="CERT_REQUIRED",
            ca_certs=certifi.where(),
            server_hostname=target.hostname,
            assert_hostname=target.hostname
        )
    else:
        pool = urllib3.HTTPConnectionPool(
            ip,
            target.port,
            timeout=timeout,
            retries=False
        )

    default_port = 443 if target.scheme == "https" else 80

    host_header = (
        target.hostname
        if target.port == default_port
        else f"{target.hostname}:{target.port}"
    )

    return pool.urlopen(
        "GET",
        target.path,
        headers={
            "Host": host_header,
            "User-Agent": "AI-Resume-Reviewer/1.0",
            "Accept": "text/html,application/xhtml+xml,text/plain"
        },
        redirect=False,
        preload_content=False,
        assert_same_host=False
    )


def read_limited(response, started_at: float) -> bytes:

    declared = response.headers.get("Content-Length")

    if declared and declared.isdigit() and int(declared) > URL_MAX_RESPONSE_SIZE:
        raise URLFetchError("The web page is too large")

    chunks = []
    size = 0

    for chunk in response.stream(64 * 1024):

        size += len(chunk)

        if size > URL_MAX_RESPONSE_SIZE:
            raise URLFetchError("The web page is too large")

        # Total time limit, not only per read
        if time.monotonic() - started_at > URL_TIMEOUT_SECONDS * 2:
            raise URLFetchError("The website took too long to respond")

        chunks.append(chunk)

    return b"".join(chunks)


def _content_type(response) -> tuple[str, str | None]:

    header = response.headers.get("Content-Type", "")
    parts = [part.strip() for part in header.split(";")]

    charset = None

    for part in parts[1:]:
        if part.lower().startswith("charset="):
            charset = part.split("=", 1)[1].strip("\"' ") or None

    return parts[0].lower(), charset


def fetch_url(url: str) -> FetchedPage:

    started_at = time.monotonic()

    for _ in range(URL_MAX_REDIRECTS + 1):

        # Every hop (including redirects) is validated again.
        target = parse_target(url)
        ip = resolve_public_ip(target.hostname, target.port)

        try:
            response = send_request(target, ip)

            try:
                if response.status in REDIRECT_STATUSES:
                    location = response.headers.get("Location")

                    if not location:
                        raise URLFetchError("The website returned a broken redirect")

                    url = urljoin(url, location)
                    continue

                if response.status != 200:
                    raise URLFetchError(
                        f"The website returned an error ({response.status})"
                    )

                content_type, charset = _content_type(response)

                if content_type not in URL_ALLOWED_CONTENT_TYPES:
                    raise URLFetchError("The link does not point to a web page")

                body = read_limited(response, started_at)

                return FetchedPage(content_type, charset, body)

            finally:
                response.release_conn()

        except urllib3.exceptions.HTTPError as e:
            # Timeouts, SSL/certificate errors, refused connections...
            raise URLFetchError("Could not connect to the website") from e

    raise URLFetchError("The link redirects too many times")


# ---------- Step 4: turn the page into job description text ----------

def _html_to_text(html: str) -> str:
    return BeautifulSoup(html, "html.parser").get_text("\n")


def _value_to_text(value) -> str:

    if isinstance(value, str):
        return _html_to_text(value)

    if isinstance(value, dict):
        return _value_to_text(
            value.get("description") or value.get("name") or ""
        )

    if isinstance(value, list):
        return "\n".join(_value_to_text(item) for item in value)

    return ""


def _find_job_posting(data):

    if isinstance(data, list):
        for item in data:
            found = _find_job_posting(item)
            if found:
                return found

    elif isinstance(data, dict):
        types = data.get("@type")
        types = types if isinstance(types, list) else [types]

        if "JobPosting" in types:
            return data

        if "@graph" in data:
            return _find_job_posting(data["@graph"])

    return None


JOB_POSTING_FIELDS = [
    ("title", "Job title"),
    ("description", None),
    ("responsibilities", "Responsibilities"),
    ("qualifications", "Qualifications"),
    ("skills", "Skills"),
    ("experienceRequirements", "Experience"),
    ("educationRequirements", "Education"),
]


def job_posting_text(soup: BeautifulSoup) -> str | None:
    # Many career sites embed structured data (schema.org/JobPosting).
    for script in soup.find_all("script", type="application/ld+json"):

        try:
            data = json.loads(script.string or "")
        except json.JSONDecodeError:
            continue

        posting = _find_job_posting(data)

        if not posting:
            continue

        lines = []

        for field, label in JOB_POSTING_FIELDS:
            text = _value_to_text(posting.get(field)).strip()

            if text:
                lines.append(f"{label}: {text}" if label else text)

        if lines:
            return "\n".join(lines)

    return None


NOISE_TAGS = [
    "script", "style", "noscript", "template", "svg", "iframe",
    "nav", "header", "footer", "aside", "form"
]


def page_to_text(page: FetchedPage) -> str:

    if page.content_type == "text/plain":
        return page.body.decode(page.charset or "utf-8", errors="replace")

    soup = BeautifulSoup(page.body, "html.parser", from_encoding=page.charset)

    structured = job_posting_text(soup)

    if structured:
        return structured

    for tag in soup(NOISE_TAGS):
        tag.decompose()

    container = soup.find("main") or soup.find("article") or soup.body or soup

    return container.get_text("\n")


def read_url(url: str) -> str:

    page = fetch_url(url)
    text = page_to_text(page)

    if len(text.split()) < URL_MIN_JOB_WORDS:
        raise NoExtractableTextError(FALLBACK_MESSAGE)

    return text
