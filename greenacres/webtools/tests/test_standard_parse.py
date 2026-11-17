from unittest.mock import Mock, patch

from webtools import webtools_colab


@patch("webtools.webtools_colab.requests.get")
def test_standard_scraper_prefers_product_sku_over_photo_serial(mock_get):
    html = """
    <ul>
      <li class="product">
        <a class="woocommerce-LoopProduct-link" href="https://example.com/shed">
          <div class="container-image-and-badge">
            <img src="https://example.com/uploads/LS264191_photo.jpg"
                 alt="LS264191_12x14-painted-cape-cod-shed."/>
            <span>Available</span>
          </div>
          <span class="gtm4wp_productdata"
                data-gtm4wp_product_data='{"sku":"LS254191"}'></span>
        </a>
      </li>
    </ul>
    """
    mock_get.return_value = Mock(content=html.encode())

    items = webtools_colab.run()

    assert len(items) == 1
    assert items[0]["serial"] == "LS254191"
    assert items[0]["img_link"] == "https://example.com/uploads/LS264191_photo.jpg"


@patch("webtools.webtools_colab.requests.get")
def test_standard_scraper_falls_back_to_photo_serial_when_sku_missing(mock_get):
    html = """
    <ul>
      <li class="product">
        <a class="woocommerce-LoopProduct-link" href="https://example.com/shed">
          <div class="container-image-and-badge">
            <img src="https://example.com/uploads/LS264191_photo.jpg"
                 alt="LS264191_12x14-painted-cape-cod-shed."/>
            <span>Available</span>
          </div>
        </a>
      </li>
    </ul>
    """
    mock_get.return_value = Mock(content=html.encode())

    items = webtools_colab.run()

    assert len(items) == 1
    assert items[0]["serial"] == "LS264191"


@patch("webtools.webtools_colab.requests.get")
def test_standard_scraper_includes_product_without_badge_wrapper(mock_get):
    """A product remains linkable when the website omits its optional badge."""
    html = """
    <ul>
      <li class="product">
        <a class="woocommerce-LoopProduct-link"
           href="https://example.com/product/8x12-painted-a-frame-copy/">
          <img src="https://example.com/uploads/LS264088_photo.jpg"
               alt="LS264088_8x12 Painted A-Frame-1."/>
        </a>
        <span class="gtm4wp_productdata"
              data-gtm4wp_product_data='{"sku":"LS264088"}'></span>
      </li>
    </ul>
    """
    mock_get.return_value = Mock(content=html.encode())

    items = webtools_colab.run()

    assert items == [
        {
            "serial": "LS264088",
            "description": "LS264088_8x12 Painted A-Frame-1",
            "status": "",
            "img_link": "https://example.com/uploads/LS264088_photo.jpg",
            "url": "https://example.com/product/8x12-painted-a-frame-copy/",
        }
    ]

