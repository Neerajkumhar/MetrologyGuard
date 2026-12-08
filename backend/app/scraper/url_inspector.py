from dataclasses import dataclass, field
import ipaddress
import json
import re
import socket
from typing import Literal, Optional
from urllib.parse import urljoin, urlparse

from bs4 import BeautifulSoup
import cv2
import extruct
import httpx
import numpy as np


_BLOCKED_MARKERS = (
    "cf-challenge",
    "verify you are human",
    "captcha",
    "validatecaptcha",
    "recaptcha",
    "hcaptcha",
    "robot check",
    "automated access",
    "api-services-support@amazon",
    "access denied",
)

_GENERIC_SHELL_TITLES = {
    "amazon.in",
    "amazon.com",
    "amazon",
    "flipkart",
    "flipkart.com",
    "access denied",
    "attention required",
    "just a moment...",
    "robot or human?",
}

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
    "generic name": "generic_name",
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


_NON_PRODUCT_URL_TOKENS = (
    ".svg",
    ".gif",
    ".css",
    ".js",
    "veg-icon",
    "non-veg-icon",
    "fssai-badge",
    "assured",
    "favicon",
    "sprite",
    "/promos/",
    "/fk-cp-zion/",
    "arrow",
    "loader",
    "placeholder",
    "grey-pixel",
    "transparent-pixel",
    "1x1",
)

_NON_PRODUCT_ALT_TOKENS = ("veg", "non-veg", "fssai", "flipkart assured", "icon", "badge", "logo")

_INLINE_CDN_RE = re.compile(
    r"https?:(?:\\/|/)+[^\s\"'<>\\&]+?\.(?:jpg|jpeg|png|webp)(?:\?[^\s\"'<>\\&]*)?",
    re.IGNORECASE,
)

_AMAZON_TINY_THUMB_RE = re.compile(
    r"\._(?:SX|SY|SS|US|UL|SR|AC_US|AC_SR|AC_UL|AC_SY)(\d+)(?:[_,][^.]*)?\.",
    re.IGNORECASE,
)
_AMAZON_MOD_RE = re.compile(r"(/images/I/[A-Za-z0-9+%-]+?)(?:\.[^./]+)?\.(jpg|jpeg|png|webp)$", re.IGNORECASE)
_HIRES_RE = re.compile(r'"hiRes"\s*:\s*"(https?://[^"]+)"', re.IGNORECASE)


def _normalize_cdn_image_url(raw_url: str, base_url: str) -> str:
    clean = raw_url.replace("\\/", "/").strip()
    abs_u = urljoin(base_url, clean)
    # Upgrade Flipkart template placeholders and any resolution path to 832x832 high-res
    abs_u = abs_u.replace("{@width}", "832").replace("{@height}", "832").replace("{@quality}", "70")
    abs_u = re.sub(r"(/image/)\d{2,4}/\d{2,4}(/)", r"\g<1>832/832\g<2>", abs_u)
    return abs_u


def _canonical_image_key(abs_u: str) -> str:
    parsed = urlparse(abs_u)
    host = parsed.netloc.lower()
    path = parsed.path.lower()
    if "flixcart.com" in host:
        norm_path = re.sub(r"^/image/\d+/\d+/", "/image/", path)
        return f"flixcart:{norm_path}"
    m_am = _AMAZON_MOD_RE.search(path)
    if "media-amazon.com" in host and m_am:
        return f"amazon:{m_am.group(1)}"
    return f"{host}{path}"


def _is_non_product_asset(url: str, alt_text: str = "") -> bool:
    lower_u = url.lower()
    if lower_u.startswith("data:"):
        return True
    if any(tok in lower_u for tok in _NON_PRODUCT_URL_TOKENS):
        return True
    m_tiny = _AMAZON_TINY_THUMB_RE.search(url)
    if m_tiny and int(m_tiny.group(1)) < 250:
        return True
    lower_alt = alt_text.strip().lower()
    if lower_alt and any(lower_alt == tok or f"{tok} " in lower_alt or f" {tok}" in lower_alt for tok in _NON_PRODUCT_ALT_TOKENS):
        if "/image/" not in lower_u and "/images/i/" not in lower_u:
            return True
    return False


def _deduplicate_downloaded_images(items: list[tuple[str, bytes]]) -> list[tuple[str, bytes]]:
    """Drop visually identical duplicate photos (e.g. same label in 2 resolutions), keeping highest res."""
    kept: list[tuple[str, bytes, int, Optional[np.ndarray]]] = []
    for fname, raw in items:
        arr = np.frombuffer(raw, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
        if img is None or img.size == 0:
            kept.append((fname, raw, len(raw), None))
            continue
        h, w = img.shape[:2]
        area = w * h
        sig = cv2.resize(img, (16, 16), interpolation=cv2.INTER_AREA).astype(np.float32)

        dup_idx: Optional[int] = None
        for idx, (_kf, _kr, _ka, ksig) in enumerate(kept):
            if ksig is None:
                continue
            if float(np.mean(np.abs(sig - ksig))) < 10.0:
                dup_idx = idx
                break

        if dup_idx is None:
            kept.append((fname, raw, area, sig))
        elif area > kept[dup_idx][2]:
            kept[dup_idx] = (fname, raw, area, sig)

    return [(fname, raw) for fname, raw, _, _ in kept]


def _pick_srcset_url(srcset: str) -> Optional[str]:
    candidates = [part.strip().split(" ")[0] for part in srcset.split(",") if part.strip()]
    return candidates[-1] if candidates else None


def _looks_blocked(status_code: int, html: str) -> bool:
    if status_code in {403, 429}:
        return True
    lower = html.lower()
    if status_code in {401, 503} and any(m in lower for m in _BLOCKED_MARKERS):
        return True
    # Only classify HTTP 200 as blocked when it looks like a compact challenge page, not a full product page
    if len(html) < 60000 and (
        any(
            m in lower
            for m in (
                "cf-challenge",
                "verify you are human",
                "robot check",
                "just a moment...",
                "validatecaptcha",
                "automated access",
                "api-services-support@amazon",
            )
        )
        or ("continue shopping" in lower and "captcha" in lower)
    ):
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

        # Extract Amazon basisPrice (M.R.P.) or selling price when JSON-LD omits price
        basis_el = soup.select_one(".basisPrice .a-offscreen")
        if basis_el and basis_el.get_text(strip=True):
            listing_fields["mrp"] = f"MRP {basis_el.get_text(strip=True)}"
        elif "mrp" not in listing_fields:
            price_el = soup.select_one(".a-price .a-offscreen")
            if price_el and price_el.get_text(strip=True):
                listing_fields["mrp"] = f"MRP {price_el.get_text(strip=True)}"

        # Parse specification tables, definition lists, and Amazon detailBullets lists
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

        for li in soup.select("#detailBullets_feature_div li, .detail-bullet-list li"):
            raw_li = li.get_text(" ", strip=True).replace("\u200e", "").replace("\u200f", "")
            if ":" not in raw_li:
                continue
            k_part, v_part = raw_li.split(":", 1)
            k = " ".join(k_part.split()).lower().rstrip(":")
            v = " ".join(v_part.split())
            mapped = _SPEC_KEY_MAP.get(k)
            if mapped and v and mapped not in listing_fields:
                listing_fields[mapped] = v

        # Collect up to 25 unique high-res candidate product images (Amazon hiRes, JSON-LD, OG, gallery, script CDN)
        raw_candidates: list[tuple[str, str]] = []

        # 1) Prioritize Amazon colorImages hiRes URLs when present (avoids sponsored/related product ads)
        hires_matches = _HIRES_RE.findall(html.replace("\\/", "/"))
        for hires_u in hires_matches:
            raw_candidates.append((hires_u, ""))

        ld_images = product_ld.get("image")
        if isinstance(ld_images, str):
            raw_candidates.append((ld_images, ""))
        elif isinstance(ld_images, list):
            for u in ld_images:
                if isinstance(u, str):
                    raw_candidates.append((u, ""))

        og_img = soup.find("meta", attrs={"property": "og:image"})
        if og_img and og_img.get("content"):
            raw_candidates.append((og_img["content"], ""))

        if not hires_matches:
            for img_tag in soup.find_all(["img", "source"]):
                alt = str(img_tag.get("alt") or "")
                for attr in ("data-old-hires", "data-src", "src"):
                    val = img_tag.get(attr)
                    if isinstance(val, str) and val.strip():
                        raw_candidates.append((val, alt))
                for s_attr in ("srcset", "data-srcset"):
                    srcset = img_tag.get(s_attr)
                    if isinstance(srcset, str) and srcset.strip():
                        picked = _pick_srcset_url(srcset)
                        if picked:
                            raw_candidates.append((picked, alt))

            for script_tag in soup.find_all("script"):
                script_text = script_tag.string or script_tag.get_text() or ""
                if not script_text:
                    continue
                for match in _INLINE_CDN_RE.findall(script_text):
                    if any(cdn in match.lower() for cdn in ("flixcart.com/image", "media-amazon.com/images/i", "ssl-images-amazon.com/images/i")):
                        raw_candidates.append((match, ""))

        deduped_urls: list[str] = []
        seen_keys: set[str] = set()
        for raw_u, alt in raw_candidates:
            abs_u = _normalize_cdn_image_url(raw_u, str(resp.url))
            if _is_non_product_asset(abs_u, alt):
                continue
            canon_key = _canonical_image_key(abs_u)
            if canon_key in seen_keys or abs_u in deduped_urls:
                continue
            seen_keys.add(canon_key)
            deduped_urls.append(abs_u)
            if len(deduped_urls) >= 25:
                break

        downloaded: list[tuple[str, bytes]] = []
        for idx, img_url in enumerate(deduped_urls):
            try:
                img_resp = _get_with_safe_redirects(http, img_url, resolve_dns=(client is None))
                ctype = (img_resp.headers.get("content-type") or "").lower()
                if "svg" in ctype or "javascript" in ctype or "css" in ctype or "html" in ctype:
                    continue
                if img_resp.status_code == 200 and img_resp.content:
                    downloaded.append((f"url_image_{idx + 1}.png", img_resp.content))
            except (httpx.HTTPError, ValueError):
                continue

        downloaded = _deduplicate_downloaded_images(downloaded)

        title_norm = (product_name or "").strip().lower()
        if not downloaded and not listing_fields and (not title_norm or title_norm in _GENERIC_SHELL_TITLES):
            return ScrapedListing(
                fetch_status="blocked",
                reason="Storefront returned an empty or anti-bot shell page without product details or images. Use screenshot/text fallback.",
                url=str(resp.url),
            )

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
