from unittest.mock import Mock, patch

from django.test import TestCase
from webtools.InventoryInterface import get_clearance_sheds


class GetClearanceShedsParseTest(TestCase):
    @patch("webtools.InventoryInterface.requests.get")
    def test_parses_valid_cards_and_filters_non_sheds(self, mock_get):
        # Minimal HTML with two cards: one shed, one non-shed (filtered out)
        html = """
        <ul>
          <li class="product_cat-clearance-sheds">
            <div class="container-image-and-badge"><span>Sold</span></div>
            <h2 class="woocommerce-loop-product__title">10x16 Shed – Nice One</h2>
            <span class="gtm4wp_productdata"
                  data-gtm4wp_product_data='{"sku":"LS777777"}'></span>
            <a class="woocommerce-LoopProduct-link" href="https://example.com/shed-1"></a>
            <img src="https://example.com/shed-1.jpg"/>
          </li>
          <li class="product_cat-clearance-sheds">
            <h2 class="woocommerce-loop-product__title">Poly Chair – Clearance Item</h2>
            <span class="gtm4wp_productdata"
                  data-gtm4wp_product_data='{"sku":"CHAIR001"}'></span>
            <a class="woocommerce-LoopProduct-link" href="https://example.com/chair"></a>
            <img src="https://example.com/chair.jpg"/>
          </li>
        </ul>
        """
        mock_resp = Mock(status_code=200, text=html)
        mock_resp.raise_for_status = Mock()
        mock_get.return_value = mock_resp

        items = get_clearance_sheds()
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["serial"], "LS777777")
        self.assertEqual(items[0]["title"], "10x16 Shed – Nice One")
        self.assertTrue(items[0]["is_clearance"])
        self.assertEqual(items[0]["status"], "Sold")
        self.assertEqual(items[0]["url"], "https://example.com/shed-1")
        self.assertEqual(items[0]["image"], "https://example.com/shed-1.jpg")

    @patch("webtools.InventoryInterface.requests.get")
    def test_skips_cards_missing_required_fields(self, mock_get):
        # Missing product data span => skipped
        html = """
        <ul>
          <li class="product_cat-clearance-sheds">
            <h2 class="woocommerce-loop-product__title">10x16 Shed – Missing Data</h2>
            <a class="woocommerce-LoopProduct-link" href="https://example.com/shed-2"></a>
            <img src="https://example.com/shed-2.jpg"/>
          </li>
        </ul>
        """
        mock_resp = Mock(status_code=200, text=html)
        mock_resp.raise_for_status = Mock()
        mock_get.return_value = mock_resp

        items = get_clearance_sheds()
        self.assertEqual(items, [])
