from dataclasses import dataclass, field
import ipaddress
import json
import socket
from typing import Literal, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import extruct
import httpx


_BLOCKED_MARKERS = (
    "cf-challenge",
    "verify you are human",
    "captcha",
    "recaptcha",
    "hcaptcha",
    "robot check",
    "automated access",
    "access denied",
)

_SPEC_KEY_MAP = {
    "manufacturer": "manufacturer",
    "mfd by": "manufacturer",
    "packer": "packer",
    "importer": "importer",
    "net quantity": "net_quantity",
    "net weight": "net_quantity",
    "item weight": "net_quantity",
    "weight": "net_quantity",
    "volume": "net_quantity",
    "mrp": "mrp",
    "price": "mrp",
    "maximum retail price": "mrp",
    "customer care": "consumer_care",
    "consumer care": "consumer_care",
    "helpline": "consumer_care",
    "country of origin": "country_of_origin",
    "manufacture date": "mfg_date",
    "date of manufacture": "mfg_date",
    "packed on": "mfg_date",
}


@dataclass
class ScrapedListing:
    fetch_status: Literal["ok", "blocked", "error"]
    reason: Optional[str]
    url: str
    product_name: Optional[str] = None
    brand: Optional[str] = None
    listing_fields: dict[str, str] = field(default_factory=dict)
    downloaded_images: list[tuple[str, bytes]] = field(default_factory=list)


def _is_safe_public_url(url: str, resolve_dns: bool = True) -> tuple[bool, str]:
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        return False, "Invalid HTTP/HTTPS URL"
    host = parsed.hostname.lower()
    if host in {"localhost", "127.0.0.1", "::1", "0.0.0.0"}:
        return False, "Localhost URLs are not permitted"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False, "Private network IP addresses are not permitted"
        return True, ""
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(host, None)
            for info in infos:
                addr = info[4][0]
                ip = ipaddress.ip_address(addr)
                if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                    return False, "Host resolves to a restricted private IP"
        except socket.gaierror:
            # Allow httpx request layer to report DNS failure cleanly
            pass
    return True, ""


def _looks_blocked(status_code: int, html: str) -> bool:
    if status_code in {403, 429}:
        return True
    lower = html.lower()
    if status_code in {401, 503} and any(m in lower for m in _BLOCKED_MARKERS):
        return True
    # Only classify HTTP 200 as blocked when it looks like a dedicated challenge page, not a full product page
    if len(html) < 60000 and any(m in lower for m in ("cf-challenge", "verify you are human", "robot check", "just a moment...")):
        return True
    return False


def _get_with_safe_redirects(
    http: httpx.Client,
    start_url: str,
    resolve_dns: bool,
    max_hops: int = 5,
) -> httpx.Response:
    current = start_url
    for _ in range(max_hops + 1):
        safe, err = _is_safe_public_url(current, resolve_dns=resolve_dns)
        if not safe:
            raise ValueError(err)
        resp = http.get(current, follow_redirects=False)
        if resp.status_code in {301, 302, 303, 307, 308} and resp.headers.get("location"):
            current = urljoin(current, resp.headers["location"])
            continue
        return resp
    raise ValueError("Too many redirects")


def _extract_json_ld_product(html: str, base_url: str) -> dict:
    try:
        data = extruct.extract(html, base_url=base_url, syntaxes=["json-ld"], uniform=True)
        for item in data.get("json-ld", []):
            item_type = str(item.get("@type", "")).lower()
            if "product" in item_type:
                return item
    except Exception:
        pass

    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", attrs={"type": "application/ld+json"}):
        try:
            raw = json.loads(tag.string or "{}")
            candidates = raw if isinstance(raw, list) else [raw]
            for c in candidates:
                if isinstance(c, dict) and "product" in str(c.get("@type", "")).lower():
                    return c
        except Exception:
            continue
    return {}


def inspect_product_url(url: str, client: httpx.Client | None = None) -> ScrapedListing:
    """Fetch a public e-commerce product page respectfully and extract metadata + images."""
    safe, err = _is_safe_public_url(url, resolve_dns=(client is None))
    if not safe:
        return ScrapedListing(fetch_status="error", reason=err, url=url)

    headers = {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36",
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "en-IN,en;q=0.9",
    }

    owns_client = client is None
    http = client or httpx.Client(timeout=15.0, follow_redirects=False, headers=headers)
    try:
        try:
            resp = _get_with_safe_redirects(http, url, resolve_dns=(client is None))
        except ValueError as ssrf_err:
            return ScrapedListing(fetch_status="error", reason=str(ssrf_err), url=url)
        html = resp.text or ""
        if _looks_blocked(resp.status_code, html):
            return ScrapedListing(
                fetch_status="blocked",
                reason=f"Storefront blocked automated request (HTTP {resp.status_code} or anti-bot challenge). Use screenshot/text fallback.",
                url=url,
            )
        if resp.status_code >= 400:
            return ScrapedListing(
                fetch_status="error",
                reason=f"Failed to fetch URL (HTTP {resp.status_code}).",
                url=url,
            )

        soup = BeautifulSoup(html, "html.parser")
        product_ld = _extract_json_ld_product(html, str(resp.url))

        product_name = product_ld.get("name")
        if not product_name:
            og_title = soup.find("meta", attrs={"property": "og:title"})
            if og_title and og_title.get("content"):
                product_name = og_title["content"].strip()
            elif soup.title and soup.title.string:
                product_name = soup.title.string.strip()

        brand = None
        ld_brand = product_ld.get("brand")
        if isinstance(ld_brand, dict):
            brand = ld_brand.get("name")
        elif isinstance(ld_brand, str):
            brand = ld_brand

        listing_fields: dict[str, str] = {}
        offers = product_ld.get("offers")
        if isinstance(offers, list) and offers:
            offers = offers[0]
        if isinstance(offers, dict) and offers.get("price"):
            curr = offers.get("priceCurrency", "INR")
            listing_fields["mrp"] = f"MRP {curr} {offers['price']}"

        # Parse specification tables and definition lists (prefer richer spec MRP if present)
        for row in soup.find_all("tr"):
            cells = row.find_all(["th", "td"])
            if len(cells) >= 2:
                k = " ".join(cells[0].get_text(" ", strip=True).split()).lower().rstrip(":")
                v = " ".join(cells[1].get_text(" ", strip=True).split())
                mapped = _SPEC_KEY_MAP.get(k)
                if mapped and v:
                    if mapped not in listing_fields or (mapped == "mrp" and "incl" in v.lower()):
                        listing_fields[mapped] = v

        for dt in soup.find_all("dt"):
            dd = dt.find_next_sibling("dd")
            if dd:
                k = " ".join(dt.get_text(" ", strip=True).split()).lower().rstrip(":")
                v = " ".join(dd.get_text(" ", strip=True).split())
                mapped = _SPEC_KEY_MAP.get(k)
                if mapped and v:
                    if mapped not in listing_fields or (mapped == "mrp" and "incl" in v.lower()):
                        listing_fields[mapped] = v

        # Collect up to 5 candidate product images
        image_urls: list[str] = []
        ld_images = product_ld.get("image")
        if isinstance(ld_images, str):
            image_urls.append(ld_images)
        elif isinstance(ld_images, list):
            image_urls.extend(str(u) for u in ld_images if isinstance(u, str))

        og_img = soup.find("meta", attrs={"property": "og:image"})
        if og_img and og_img.get("content"):
            image_urls.append(og_img["content"])

        deduped_urls: list[str] = []
        for raw_u in image_urls:
            abs_u = urljoin(str(resp.url), raw_u.strip())
            if abs_u not in deduped_urls:
                deduped_urls.append(abs_u)
            if len(deduped_urls) >= 5:
                break

        downloaded: list[tuple[str, bytes]] = []
        for idx, img_url in enumerate(deduped_urls):
            try:
                img_resp = _get_with_safe_redirects(http, img_url, resolve_dns=(client is None))
                if img_resp.status_code == 200 and img_resp.content:
                    downloaded.append((f"url_image_{idx + 1}.png", img_resp.content))
            except (httpx.HTTPError, ValueError):
                continue

        return ScrapedListing(
            fetch_status="ok",
            reason=None,
            url=str(resp.url),
            product_name=product_name,
            brand=brand,
            listing_fields=listing_fields,
            downloaded_images=downloaded,
        )
    except httpx.TimeoutException:
        return ScrapedListing(
            fetch_status="blocked",
            reason="Request timed out while fetching product URL. Use screenshot/text fallback.",
            url=url,
        )
    except httpx.HTTPError as exc:
        return ScrapedListing(fetch_status="error", reason=f"HTTP error: {exc}", url=url)
    finally:
        if owns_client:
            http.close()
