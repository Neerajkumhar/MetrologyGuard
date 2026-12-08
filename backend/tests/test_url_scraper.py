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
