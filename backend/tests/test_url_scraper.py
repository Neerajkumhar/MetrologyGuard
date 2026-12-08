import httpx


def test_url_scraper_jsonld_blocked_and_timeout():
    from app.scraper.url_inspector import inspect_product_url

    html_ok = """
    <html>
      <head>
        <meta property="og:title" content="Organic Spice Mix 200g" />
        <meta property="og:image" content="https://shop.example.com/img/front.png" />
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Organic Spice Mix 200g",
            "brand": {"@type": "Brand", "name": "PureSpice"},
            "image": ["https://shop.example.com/img/front.png", "https://shop.example.com/img/back.png"],
            "offers": {"@type": "Offer", "price": "149", "priceCurrency": "INR"}
          }
        </script>
      </head>
      <body>
        <table>
          <tr><th>Manufacturer</th><td>PureSpice Foods Pvt Ltd, Jaipur 302001</td></tr>
          <tr><th>Net Quantity</th><td>200 g</td></tr>
          <tr><th>Customer Care</th><td>1800-120-9900</td></tr>
        </table>
      </body>
    </html>
    """
    fake_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64

    def handler_ok(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".png"):
            return httpx.Response(200, content=fake_png, headers={"content-type": "image/png"})
        return httpx.Response(200, text=html_ok, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler_ok)) as client:
        res_ok = inspect_product_url("https://shop.example.com/item/1", client=client)

    assert res_ok.fetch_status == "ok"
    assert res_ok.product_name == "Organic Spice Mix 200g"
    assert res_ok.brand == "PureSpice"
    assert "PureSpice Foods" in res_ok.listing_fields.get("manufacturer", "")
    assert res_ok.listing_fields.get("net_quantity") == "200 g"
    assert len(res_ok.downloaded_images) == 2

    # 2) HTTP 403 or CAPTCHA HTML -> fetch_status == "blocked", 0 images
    def handler_blocked(request: httpx.Request) -> httpx.Response:
        return httpx.Response(403, text="<html><body>Verify you are human - cf-challenge</body></html>")

    with httpx.Client(transport=httpx.MockTransport(handler_blocked)) as client:
        res_blk = inspect_product_url("https://shop.example.com/item/blocked", client=client)

    assert res_blk.fetch_status == "blocked"
    assert res_blk.downloaded_images == []

    # 3) TimeoutException -> fetch_status == "blocked" gracefully without raising
    def handler_timeout(request: httpx.Request) -> httpx.Response:
        raise httpx.TimeoutException("timed out", request=request)

    with httpx.Client(transport=httpx.MockTransport(handler_timeout)) as client:
        res_to = inspect_product_url("https://shop.example.com/item/slow", client=client)

    assert res_to.fetch_status == "blocked"
    assert res_to.downloaded_images == []

    # 4) SSRF guard rejects private localhost URLs and redirects to private IPs
    res_local = inspect_product_url("http://127.0.0.1:8000/secret")
    assert res_local.fetch_status == "error"

    def handler_redirect_ssrf(request: httpx.Request) -> httpx.Response:
        return httpx.Response(302, headers={"Location": "http://127.0.0.1:8000/admin"})

    with httpx.Client(transport=httpx.MockTransport(handler_redirect_ssrf)) as client:
        res_redir = inspect_product_url("https://shop.example.com/redir", client=client)
    assert res_redir.fetch_status == "error"

    # 5) HTTP 200 product page mentioning recaptcha in footer must NOT false-block
    html_footer_captcha = html_ok.replace("</body>", "<footer>protected by recaptcha</footer></body>")

    def handler_footer(request: httpx.Request) -> httpx.Response:
        if request.url.path.endswith(".png"):
            return httpx.Response(200, content=fake_png, headers={"content-type": "image/png"})
        return httpx.Response(200, text=html_footer_captcha, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler_footer)) as client:
        res_ok_footer = inspect_product_url("https://shop.example.com/item/footer", client=client)
    assert res_ok_footer.fetch_status == "ok"


def test_url_scraper_flipkart_gallery_back_images_and_icon_filtering():
    from app.scraper.url_inspector import inspect_product_url

    flipkart_html = """
    <html>
      <head>
        <meta property="og:title" content="Rajbaan Masala Chai 250g" />
        <script type="application/ld+json">
          {
            "@context": "https://schema.org",
            "@type": "Product",
            "name": "Rajbaan Masala Chai 250g",
            "image": "https://rukminim2.flixcart.com/image/416/416/xif0q/tea/front-pack.jpg?q=70"
          }
        </script>
      </head>
      <body>
        <img src="https://static-assets-web.flixcart.com/fk-p-linchpin-web/fk-cp-zion/img/veg-icon.svg" alt="Veg" />
        <img src="https://rukminim2.flixcart.com/www/100/100/promos/fssai-badge.png" alt="FSSAI" />
        <img src="https://rukminim2.flixcart.com/image/128/128/xif0q/tea/front-pack.jpg?q=70" />
        <img src="https://rukminim2.flixcart.com/image/128/128/xif0q/tea/back-pack.jpg?q=70" />
        <img data-src="https://rukminim2.flixcart.com/image/416/416/xif0q/tea/ingredients.jpg?q=70" />
        <script>
          window.__INITIAL_STATE__ = {
            "images": [
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/front-pack.jpg?q={@quality}",
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/back-pack.jpg?q={@quality}",
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/mrp-sticker.jpg?q={@quality}",
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/nutrition.jpg?q={@quality}",
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/usage.jpg?q={@quality}",
              "https://rukminim2.flixcart.com/image/{@width}/{@height}/xif0q/tea/side-panel.jpg?q={@quality}"
            ]
          };
        </script>
      </body>
    </html>
    """
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
    requested_urls: list[str] = []

    def handler_fk(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        requested_urls.append(u)
        if request.url.path.endswith(".jpg") or request.url.path.endswith(".png"):
            return httpx.Response(200, content=fake_jpg, headers={"content-type": "image/jpeg"})
        return httpx.Response(200, text=flipkart_html, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler_fk)) as client:
        res = inspect_product_url("https://www.flipkart.com/rajbaan-masala-chai/p/itm123", client=client)

    assert res.fetch_status == "ok"
    assert len(res.downloaded_images) == 7
    assert any("back-pack" in u for u in requested_urls)
    assert any("mrp-sticker" in u for u in requested_urls)
    assert any("side-panel" in u for u in requested_urls)
    assert all("832/832" in u for u in requested_urls if "xif0q/tea" in u)
    assert not any("veg-icon" in u or "fssai-badge" in u for u in requested_urls)


def test_url_scraper_amazon_colorimages_no_css_and_visual_dedup():
    import cv2
    import numpy as np
    from app.scraper.url_inspector import inspect_product_url

    def _make_photo(w: int, h: int, seed_color: int) -> bytes:
        im = np.full((h, w, 3), 240, dtype=np.uint8)
        cv2.rectangle(im, (w // 6, h // 6), (w * 5 // 6, h * 5 // 6), (seed_color, 40, 200 - seed_color), -1)
        cv2.putText(im, f"PKG {seed_color}", (w // 4, h // 2), cv2.FONT_HERSHEY_SIMPLEX, max(0.5, w / 500.0), (255, 255, 255), 2)
        ok, buf = cv2.imencode(".jpg", im)
        assert ok
        return buf.tobytes()

    hi_1 = _make_photo(800, 800, 30)
    dup_low_1 = _make_photo(300, 300, 30)  # visually identical to hi_1 at lower res!
    hi_2 = _make_photo(800, 800, 150)
    hi_3 = _make_photo(900, 700, 90)

    am_html = """
    <html>
      <head>
        <title>Rajbaan Chai : Amazon.in</title>
        <link rel="stylesheet" href="https://m.media-amazon.com/images/I/011Z7ejCvBL.css?AUIClients/" />
        <script src="https://m.media-amazon.com/images/I/01OfyCPc0uL.js?AUIClients/"></script>
      </head>
      <body>
        <img src="https://m.media-amazon.com/images/I/51dupLow1L.jpg" />
        <script>
          var data = {
            'colorImages': { 'initial': A.$.parseJSON('[{"hiRes":"https://m.media-amazon.com/images/I/61photoOneL._SL1024_.jpg","thumb":"https://m.media-amazon.com/images/I/51dupLow1L._SX38_SY50_CR,0,0,38,50_.jpg","large":"https://m.media-amazon.com/images/I/51dupLow1L.jpg","main":{"https://m.media-amazon.com/images/I/61photoOneL._SX342_.jpg":[342,342]}},{"hiRes":"https://m.media-amazon.com/images/I/71photoTwoL._SL1024_.jpg","thumb":"https://m.media-amazon.com/images/I/71photoTwoL._SX38_SY50_.jpg"},{"hiRes":"https://m.media-amazon.com/images/I/71backPackL._SL1024_.jpg","thumb":"https://m.media-amazon.com/images/I/71backPackL._SX38_SY50_.jpg"}]') }
          };
        </script>
      </body>
    </html>
    """
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        requested.append(u)
        if "61photoOneL" in u:
            return httpx.Response(200, content=hi_1, headers={"content-type": "image/jpeg"})
        if "51dupLow1L" in u:
            return httpx.Response(200, content=dup_low_1, headers={"content-type": "image/jpeg"})
        if "71photoTwoL" in u:
            return httpx.Response(200, content=hi_2, headers={"content-type": "image/jpeg"})
        if "71backPackL" in u:
            return httpx.Response(200, content=hi_3, headers={"content-type": "image/jpeg"})
        return httpx.Response(200, text=am_html, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = inspect_product_url("https://www.amazon.in/dp/B0HTYQS5MD", client=client)

    assert res.fetch_status == "ok"
    # Zero .js/.css or _SX38_SY50_ tiny thumb requests
    assert not any(u.endswith(".css") or u.endswith(".js") or "_SX38_SY50_" in u for u in requested)
    # 51dupLow1L visually matches 61photoOneL -> deduplicated down to 3 unique high-res photos!
    assert len(res.downloaded_images) == 3
    assert all(len(data) >= min(len(hi_1), len(hi_2), len(hi_3)) for _, data in res.downloaded_images)


def test_url_scraper_flipkart_dedup_across_hosts_and_resolutions():
    from app.scraper.url_inspector import inspect_product_url

    fk_html = """
    <html><body>
      <img src="https://rukminim1.flixcart.com/image/416/416/xif0q/tea/same-front.jpg?q=70" />
      <img src="https://rukminim2.flixcart.com/image/832/832/xif0q/tea/same-front.jpg?q=70" />
      <img src="https://rukminim2.flixcart.com/image/1500/1500/xif0q/tea/same-front.jpg?q=70" />
      <img src="https://rukminim2.flixcart.com/image/832/832/xif0q/tea/back-pack.jpg?q=70" />
    </body></html>
    """
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        requested.append(u)
        if ".jpg" in u:
            return httpx.Response(200, content=fake_jpg, headers={"content-type": "image/jpeg"})
        return httpx.Response(200, text=fk_html, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = inspect_product_url("https://www.flipkart.com/tea/p/itm1", client=client)

    assert res.fetch_status == "ok"
    assert len(res.downloaded_images) == 2
    assert len([u for u in requested if "same-front" in u]) == 1
    assert len([u for u in requested if "back-pack" in u]) == 1


def test_url_scraper_amazon_basis_price_and_detail_bullets():
    from app.scraper.url_inspector import inspect_product_url

    am_html = """
    <html>
      <head><title>Tata Tea Agni 1kg : Amazon.in</title></head>
      <body>
        <span class="basisPrice"><span class="a-offscreen">₹340</span></span>
        <span class="a-price"><span class="a-offscreen">₹313.00</span></span>
        <div id="detailBullets_feature_div">
          <ul>
            <li><span><span>Manufacturer</span><span>: Tata Consumer Products Limited</span></span></li>
            <li><span><span>Net Quantity</span><span>: 1000.0 Grams</span></span></li>
            <li><span><span>Generic Name</span><span>: Tea</span></span></li>
          </ul>
        </div>
        <img src="https://m.media-amazon.com/images/I/51icon._SR165,165_.jpg" />
        <img src="https://m.media-amazon.com/images/G/01/grey-pixel.gif" />
        <img src="https://m.media-amazon.com/images/I/71front._SL1200_.jpg" />
      </body>
    </html>
    """
    fake_jpg = b"\xff\xd8\xff\xe0" + b"\x00" * 64
    requested: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        u = str(request.url)
        requested.append(u)
        if ".jpg" in u:
            return httpx.Response(200, content=fake_jpg, headers={"content-type": "image/jpeg"})
        return httpx.Response(200, text=am_html, headers={"content-type": "text/html"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        res = inspect_product_url("https://www.amazon.in/dp/B0C3ZTZJGT", client=client)

    assert res.fetch_status == "ok"
    assert "340" in res.listing_fields.get("mrp", "")
    assert res.listing_fields.get("net_quantity") == "1000.0 Grams"
    assert res.listing_fields.get("generic_name") == "Tea"
    assert len(res.downloaded_images) == 1
    assert not any("_SR165" in u or "grey-pixel" in u for u in requested)


def test_url_scraper_detects_amazon_http200_captcha_and_empty_shell_as_blocked():
    from app.scraper.url_inspector import inspect_product_url

    captcha_html = """
    <html>
      <head><title>Amazon.in</title></head>
      <body>
        <!-- To discuss automated access to Amazon data please contact api-services-support@amazon.com -->
        <h4>Click the button below to continue shopping</h4>
        <form method="get" action="/errors_page/validateCaptcha">
          <button type="submit">Continue shopping</button>
        </form>
      </body>
    </html>
    """
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=captcha_html))) as client:
        res = inspect_product_url("https://www.amazon.in/dp/B0C3ZTZJGT", client=client)
    assert res.fetch_status == "blocked"
    assert res.reason

    empty_shell_html = "<html><head><title>Amazon.in</title></head><body><div>Loading...</div></body></html>"
    with httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=empty_shell_html))) as client:
        res_empty = inspect_product_url("https://www.amazon.in/dp/B0C3ZTZJGT", client=client)
    assert res_empty.fetch_status == "blocked"

