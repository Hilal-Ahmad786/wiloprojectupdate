"""
Enhanced Shopify API client with product upload functionality
"""

import requests
import json
import time
import re
from typing import List, Dict, Optional
from utils.logger import get_logger

class ShopifyClient:
    """Enhanced Shopify API client for product management"""
    
    def __init__(self, settings):
        self.settings = settings
        self.logger = get_logger(__name__)
        
        # Build API URL
        shop_url = settings.shopify_shop_url
        if not shop_url.startswith('http'):
            if not shop_url.endswith('.myshopify.com'):
                shop_url = f"{shop_url}.myshopify.com"
            shop_url = f"https://{shop_url}"
        
        self.base_url = f"{shop_url}/admin/api/2024-01"
        self.headers = {
            'X-Shopify-Access-Token': settings.shopify_access_token,
            'Content-Type': 'application/json'
        }
        
        # Rate limiting
        self.last_request_time = 0
        self.min_request_interval = 0.5  # 500ms between requests
    
    # ---------------------------
    # Core HTTP
    # ---------------------------
    def _make_request(self, method: str, endpoint: str, data: Optional[Dict] = None) -> Optional[Dict]:
        """Make rate-limited API request"""
        try:
            current_time = time.time()
            time_since_last = current_time - self.last_request_time
            if time_since_last < self.min_request_interval:
                time.sleep(self.min_request_interval - time_since_last)
            
            url = f"{self.base_url}/{endpoint}"
            
            if method.upper() == 'GET':
                response = requests.get(url, headers=self.headers)
            elif method.upper() == 'POST':
                response = requests.post(url, headers=self.headers, json=data)
            elif method.upper() == 'PUT':
                response = requests.put(url, headers=self.headers, json=data)
            elif method.upper() == 'DELETE':
                response = requests.delete(url, headers=self.headers)
            else:
                raise ValueError(f"Unsupported HTTP method: {method}")
            
            self.last_request_time = time.time()
            
            if response.status_code == 429:
                retry_after = int(response.headers.get('Retry-After', 2))
                self.logger.warning(f"Rate limited, waiting {retry_after} seconds...")
                time.sleep(retry_after)
                return self._make_request(method, endpoint, data)
            
            if response.status_code >= 400:
                self.logger.error(f"API error {response.status_code}: {response.text}")
                return None
            
            if response.text:
                return response.json()
            return {}
            
        except Exception as e:
            self.logger.error(f"Request failed: {e}")
            return None
    
    def test_connection(self) -> bool:
        """Test Shopify API connectivity"""
        try:
            result = self._make_request('GET', 'shop.json')
            if result and 'shop' in result:
                self.logger.info(f"✅ Connected to Shopify shop: {result['shop'].get('name')}")
                return True
            else:
                self.logger.error("❌ Failed to connect to Shopify")
                return False
        except Exception as e:
            self.logger.error(f"❌ Connection test failed: {e}")
            return False
    
    # ---------------------------
    # Product creation
    # ---------------------------
    def create_product(self, product_data: Dict) -> Optional[Dict]:
        """Create a single product in Shopify"""
        try:
            shopify_product = self._transform_to_shopify_format(product_data)
            payload = {'product': shopify_product}
            result = self._make_request('POST', 'products.json', data=payload)
            
            if result and 'product' in result:
                self.logger.info(f"✅ Created product: {result['product'].get('title')}")
                return result['product']
            else:
                self.logger.error("❌ Failed to create product")
                return None
        except Exception as e:
            self.logger.error(f"Error creating product: {e}")
            return None
    
    def create_products_bulk(self, products: List[Dict]) -> Dict:
        """Create multiple products; returns summary with successes/failures"""
        results = {
            'created': [],
            'failed': [],
            'error_count': 0,
            'success_count': 0,
            'total': len(products)
        }
        try:
            for p in products:
                created = self.create_product(p)
                if created:
                    results['created'].append(created)
                    results['success_count'] += 1
                else:
                    results['failed'].append(p)
                    results['error_count'] += 1
            
            self.logger.info("Bulk upload finished:")
            self.logger.info(f"   Success: {results['success_count']}")
            self.logger.info(f"   Failed: {results['error_count']}")
            self.logger.info(f"   Total: {results['total']}")
            return results
        except Exception as e:
            self.logger.error(f"❌ Bulk upload failed: {e}")
            results['failed'] = products
            results['error_count'] = len(products)
            return results
    
    def _find_existing_product(self, product_data: Dict) -> Optional[Dict]:
        """(Optional) Check if product already exists in Shopify (by title)"""
        try:
            title = product_data.get('name', '')
            if not title:
                return None
            # Shopify Search API could be used here; left as a no-op for brevity.
            return None
        except Exception as e:
            self.logger.error(f"Error searching for product: {e}")
            return None
    
    def _transform_to_shopify_format(self, wilo_product: Dict) -> Dict:
        """Transform Wilo product data to Shopify product format"""
        try:
            name = wilo_product.get('name', 'Wilo Pump')
            category = wilo_product.get('category', 'Pumps')
            subcategory = wilo_product.get('subcategory', 'Standard')
            specifications = wilo_product.get('specifications', {})
            
            # Build enhanced description (respects scraper output & rules)
            full_description = self._build_product_description(wilo_product)
            
            shopify_product = {
                'title': name,
                'body_html': full_description,
                'vendor': 'Wilo',
                'product_type': subcategory,
                'tags': self._generate_tags(wilo_product),
                'status': 'draft',
                'variants': [{
                    'title': 'Default',
                    'price': '0.00',
                    'inventory_management': 'shopify',
                    'inventory_quantity': 0,
                    'requires_shipping': True,
                    'taxable': True,
                    'sku': self._generate_sku(wilo_product)
                }],
                'options': [{
                    'name': 'Title',
                    'values': ['Default']
                }]
            }
            
            images = wilo_product.get('product_images', []) or []
            if images:
                shopify_product['images'] = [{'src': url} for url in images if isinstance(url, str) and url.strip()]
            
            metafields = self._create_metafields(wilo_product)
            if metafields:
                shopify_product['metafields'] = metafields
            
            return shopify_product
        except Exception as e:
            self.logger.error(f"Error transforming product: {e}")
            return {
                'title': wilo_product.get('name', 'Wilo Pump'),
                'body_html': f"<p>{(wilo_product.get('description','') or 'Wilo Produkt')}</p>",
                'vendor': 'Wilo',
                'product_type': wilo_product.get('subcategory', 'Standard'),
                'status': 'draft',
                'variants': [{
                    'title': 'Default', 'price': '0.00',
                    'inventory_management': 'shopify', 'inventory_quantity': 0,
                    'requires_shipping': True, 'taxable': True
                }]
            }
    
    def _build_product_description(self, product: Dict) -> str:
        """Build Shopify-ready HTML description from scraped content, honoring rules:
        - No product name header
        - No "Application/Anwendung" or "Product Type/Produkttyp" lines
        - Advantages title in German ("Ihre Vorteile")
        - Technical specs as bordered tables (same rows as scraped)
        - No "About Wilo" company blurb
        """
        try:
            # Prefer the scraper's full_description when present
            full_desc = (product or {}).get('full_description') or ''
            def _strip_meta_lines(text: str) -> str:
                if not text:
                    return text
                pattern = re.compile(r'(?im)^\s*(Application|Anwendung|Product\s*Type|Produkttyp)\s*:\s*.*\s*$')
                return re.sub(pattern, '', text)

            def _escape_html(s: str) -> str:
                if s is None:
                    return ''
                return s.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

            def _remove_about_wilo(block: str) -> str:
                if not block:
                    return block
                # Drop common "About Wilo" sections
                block = re.sub(r'(?is)<h3[^>]*>\s*About\s+Wilo\s*</h3>.*?(?=(<h\d|$))', '', block)
                block = re.sub(r'(?is)\b(Über\s+Wilo|About\s+Wilo)\b.*$', '', block)
                return block

            # If full_desc exists, just sanitize and return it
            if full_desc and full_desc.strip():
                cleaned = _strip_meta_lines(full_desc)
                cleaned = _remove_about_wilo(cleaned)
                return cleaned.strip()

            # Otherwise, rebuild from pieces
            short_desc = (product or {}).get('short_description') or ''
            advantages = (product or {}).get('advantages') or []
            tables = (product or {}).get('technical_specifications') or []

            parts = []

            # Short description (already cleaned in scraper, but sanitize again defensively)
            sd = _strip_meta_lines(short_desc or '')
            sd = re.sub(r'\s+', ' ', sd).strip()
            if sd and len(sd) > 20:
                parts.append(f"<div class='product-intro'>{_escape_html(sd)}</div>")

            # Advantages (German heading)
            if advantages:
                parts.append("<h3>Ihre Vorteile</h3>")
                parts.append("<ul>")
                for adv in advantages:
                    adv = (adv or '').strip()
                    if adv and len(adv) > 15:
                        parts.append(f"<li>{_escape_html(adv)}</li>")
                parts.append("</ul>")

            # Technical tables with borders
            if tables:
                parts.append("<h3>Technische Spezifikationen</h3>")
                table_style = "width:100%;border-collapse:collapse;margin:8px 0;"
                td_key = "border:1px solid #e5e7eb;padding:8px;text-align:left;width:45%;vertical-align:top;"
                td_val = "border:1px solid #e5e7eb;padding:8px;text-align:left;width:55%;vertical-align:top;"

                for t in tables:
                    title = (t.get('title') or '').strip()
                    data = t.get('data', {}) or {}
                    if title:
                        parts.append(f"<h4>{_escape_html(title)}</h4>")
                    parts.append(f"<table style=\"{table_style}\"><tbody>")
                    for k, v in data.items():
                        k_html = _escape_html((k or '').strip())
                        v_html = _escape_html((v or '').strip())
                        parts.append(f"<tr><td style=\"{td_key}\"><strong>{k_html}</strong></td><td style=\"{td_val}\">{v_html}</td></tr>")
                    parts.append("</tbody></table>")

            html = "\n".join(parts)
            html = _strip_meta_lines(html)
            html = _remove_about_wilo(html)
            return html.strip() or "<p></p>"
        except Exception as e:
            self.logger.error(f"Error building product description: {e}")
            # Fallback to a minimal description
            return "<p></p>"
    
    # ---------------------------
    # Helpers
    # ---------------------------
    def _generate_tags(self, product: Dict) -> str:
        """Generate product tags from extracted info"""
        tags = []
        try:
            if product.get('category'):
                tags.append(product['category'])
            if product.get('subcategory'):
                tags.append(product['subcategory'])
            
            name = product.get('name', '')
            if name:
                parts = [p.strip() for p in re.split(r'[\s\-_/]+', name) if p.strip()]
                tags.extend([p for p in parts if len(p) >= 2])
            
            for adv in product.get('advantages', []) or []:
                if isinstance(adv, str) and len(adv.split()) <= 5:
                    tags.append(adv)
            
            for tbl in product.get('technical_specifications', []) or []:
                title = (tbl.get('title') or '').strip()
                if title:
                    tags.append(title)
            
            cleaned = []
            seen = set()
            for t in tags:
                t = re.sub(r'[^a-zA-Z0-9äöüÄÖÜß\-\s]', '', str(t))
                t = re.sub(r'\s+', ' ', t).strip()
                if t and t.lower() not in seen:
                    cleaned.append(t)
                    seen.add(t.lower())
            return ", ".join(cleaned[:50])
        except Exception as e:
            self.logger.error(f"Error generating tags: {e}")
            return ""
    
    def _generate_sku(self, product: Dict) -> str:
        """Generate SKU for the product"""
        try:
            name = product.get('name', 'WILO')
            series = product.get('specifications', {}).get('series', '')
            base = (series or name).upper()
            base = re.sub(r'[^A-Z0-9\-]+', '-', base).strip('-')
            sku = f"WILO-{base}"
            sku = ''.join(c for c in sku if c.isalnum() or c in '-_')
            return sku[:50]
        except Exception as e:
            self.logger.error(f"Error generating SKU: {e}")
            return f"WILO-{int(time.time())}"
    
    def _create_metafields(self, product: Dict) -> List[Dict]:
        """Create metafields for additional product data"""
        metafields = []
        try:
            if product.get('category'):
                metafields.append({
                    'namespace': 'custom',
                    'key': 'category',
                    'value': product['category'],
                    'type': 'single_line_text_field'
                })
            if product.get('subcategory'):
                metafields.append({
                    'namespace': 'custom',
                    'key': 'subcategory',
                    'value': product['subcategory'],
                    'type': 'single_line_text_field'
                })
            if product.get('product_url'):
                metafields.append({
                    'namespace': 'custom',
                    'key': 'source_url',
                    'value': product['product_url'],
                    'type': 'url'
                })
            if product.get('extracted_at'):
                metafields.append({
                    'namespace': 'custom',
                    'key': 'extracted_at',
                    'value': product['extracted_at'],
                    'type': 'single_line_text_field'
                })
            return metafields
        except Exception as e:
            self.logger.error(f"Error creating metafields: {e}")
            return []
