# scraper/chunked_coordinator.py
"""
Chunked Scraping Coordinator - Scrapes in chunks and uploads automatically
Features:
- Scrape 20 products at a time
- Upload to Shopify after each chunk
- Skip already uploaded products
- Persistent tracking across sessions
"""

import time
import threading
from typing import List, Dict

from scraper.coordinator import WiloScraperCoordinator
from scraper.persistence.upload_tracker import UploadTracker
from gui.widgets.shopify_config import ShopifyClient
from utils.logger import get_logger


class ChunkedCoordinator(WiloScraperCoordinator):
    """
    Enhanced coordinator with chunked scraping and auto-upload
    """
    
    def __init__(self, settings):
        super().__init__(settings)
        
        # Upload tracker
        self.upload_tracker = UploadTracker(
            tracker_path=getattr(settings, 'upload_tracker_path', 'data/upload_tracker.json')
        )
        
        # Shopify client (optional - only if configured)
        self.shopify_client = None
        if self._has_shopify_config():
            try:
                self.shopify_client = ShopifyClient(
                    getattr(settings, 'shopify_shop_url', ''),
                    getattr(settings, 'shopify_access_token', '')
                )
                self.logger.info("✅ Shopify client initialized")
            except Exception as e:
                self.logger.warning(f"Shopify client not available: {e}")
        
        # Chunk settings
        self.chunk_size = getattr(settings, 'chunk_size', 20)
        self.auto_upload = getattr(settings, 'auto_upload_chunks', True)
        
        # Chunk statistics
        self.chunk_stats = {
            'chunks_processed': 0,
            'products_scraped': 0,
            'products_uploaded': 0,
            'products_skipped': 0,
            'upload_failures': 0
        }
    
    def _has_shopify_config(self) -> bool:
        """Check if Shopify is configured"""
        shop_url = getattr(self.settings, 'shopify_shop_url', '')
        token = getattr(self.settings, 'shopify_access_token', '')
        return bool(shop_url and token)
    
    def start_scraping(self, max_products=None):
        """
        Start chunked scraping with auto-upload
        
        Args:
            max_products: Total products to scrape (None = unlimited)
        """
        try:
            self.is_running = True
            self.sku_generator.reset()
            self._variant_seen.clear()
            self.chunk_stats = {k: 0 for k in self.chunk_stats.keys()}
            
            # Setup browser
            if not self.browser_manager.setup_driver():
                raise Exception("Failed to setup browser")
            
            # Initialize components
            self._init_components()
            
            # Get catalog list
            if not self.catalog_list:
                self.logger.warning("No catalog URLs configured, using default")
                self.catalog_list = [{
                    'url': self.current_catalog_url,
                    'stichworts': []
                }]
            
            # Process catalogs in chunks
            all_products = []
            
            for catalog_idx, catalog in enumerate(self.catalog_list, 1):
                if not self.is_running:
                    break
                
                catalog_url = catalog['url']
                stichworts = catalog.get('stichworts', [])
                
                self.logger.info("=" * 80)
                self.logger.info(f"CATALOG {catalog_idx}/{len(self.catalog_list)}")
                self.logger.info(f"URL: {catalog_url}")
                self.logger.info(f"Filters: {len(stichworts)}")
                
                if not stichworts:
                    # No filters - scrape entire catalog in chunks
                    products = self._scrape_catalog_chunked(
                        catalog_url, "", max_products, catalog_idx
                    )
                    all_products.extend(products)
                else:
                    # Process each filter
                    for filter_idx, stichwort in enumerate(stichworts, 1):
                        if not self.is_running:
                            break
                        
                        products = self._scrape_catalog_chunked(
                            catalog_url, stichwort, max_products,
                            catalog_idx, filter_idx, len(stichworts)
                        )
                        all_products.extend(products)
            
            # Print final statistics
            self._print_final_stats()
            
            return all_products
            
        except Exception as e:
            self.logger.error(f"Chunked scraping failed: {e}")
            if self.progress_callback:
                self.progress_callback(f"Scraping failed: {e}", stop_progress=True)
            return []
        finally:
            self.browser_manager.quit()
            self.db_manager.close()
    
    def _scrape_catalog_chunked(self, catalog_url: str, filter_text: str,
                                max_products, catalog_idx: int,
                                filter_idx: int = 0, total_filters: int = 1):
        """
        Scrape catalog in chunks with auto-upload after each chunk
        """
        self._current_filter = filter_text
        
        # Navigate and apply filter
        self.catalog_nav.navigate_to_catalog(catalog_url)
        
        if filter_text:
            try:
                self.filter_manager.apply_filter(filter_text)
                time.sleep(2)
            except Exception as e:
                self.logger.warning(f"Filter application failed: {e}")
        
        # Save state
        self.resume_manager.save_state(
            phase="catalog_chunked",
            catalog_url=catalog_url,
            applied_filter=filter_text
        )
        
        # Extract products in chunks
        all_products = []
        chunk_buffer = []
        
        unlimited = (max_products is None) or (int(max_products) <= 0)
        
        i = 0
        processed = 0
        consecutive_failures = 0
        max_failures = 3
        
        while True:
            self.check_pause()
            if not self.is_running:
                break
            
            if (not unlimited) and (processed >= int(max_products)):
                break
            
            # Find cards
            cards = self.catalog_nav.find_product_cards()
            
            if not cards:
                consecutive_failures += 1
                if consecutive_failures >= max_failures:
                    self.logger.info("No more cards found")
                    break
                self.catalog_nav.scroll_to_load_more_cards()
                continue
            
            if i >= len(cards):
                if unlimited:
                    self.logger.info("Reached end of catalog")
                    break
                else:
                    self.catalog_nav.scroll_to_load_more_cards()
                    continue
            
            consecutive_failures = 0
            card = cards[i]
            
            # Extract card
            try:
                card_data = self.product_extractor.extract_card_data(card, i)
                card_data['applied_filter'] = self._current_filter
                card_data['catalog_url'] = catalog_url
                card_data['catalog_index'] = catalog_idx
                card_data['filter_index'] = filter_idx
                
                product_data = self._process_product_card(card, card_data, i)
                
                if product_data:
                    if isinstance(product_data, list):
                        # Multiple variants
                        for pd in product_data:
                            # Check if already uploaded
                            if self._should_skip_product(pd):
                                self.logger.info(
                                    f"⏭️  SKIPPED (already uploaded): {pd.get('sku')}"
                                )
                                self.chunk_stats['products_skipped'] += 1
                                continue
                            
                            chunk_buffer.append(pd)
                            self.chunk_stats['products_scraped'] += 1
                            
                            # Process chunk when full
                            if len(chunk_buffer) >= self.chunk_size:
                                uploaded = self._process_chunk(chunk_buffer)
                                all_products.extend(uploaded)
                                chunk_buffer = []
                                self.chunk_stats['chunks_processed'] += 1
                    else:
                        # Single product
                        if self._should_skip_product(product_data):
                            self.logger.info(
                                f"⏭️  SKIPPED (already uploaded): "
                                f"{product_data.get('sku')}"
                            )
                            self.chunk_stats['products_skipped'] += 1
                        else:
                            chunk_buffer.append(product_data)
                            self.chunk_stats['products_scraped'] += 1
                            
                            if len(chunk_buffer) >= self.chunk_size:
                                uploaded = self._process_chunk(chunk_buffer)
                                all_products.extend(uploaded)
                                chunk_buffer = []
                                self.chunk_stats['chunks_processed'] += 1
                
                processed += 1
            except Exception as e:
                self.logger.error(f"Error processing card {i + 1}: {e}")
            
            i += 1
            time.sleep(2)
        
        # Process remaining products in buffer
        if chunk_buffer:
            uploaded = self._process_chunk(chunk_buffer)
            all_products.extend(uploaded)
            self.chunk_stats['chunks_processed'] += 1
        
        return all_products
    
    def _should_skip_product(self, product: Dict) -> bool:
        """Check if product should be skipped (already uploaded)"""
        return self.upload_tracker.is_uploaded(
            sku=product.get('sku'),
            article_number=product.get('article_number'),
            product_url=product.get('product_url')
        )
    
    def _process_chunk(self, chunk: List[Dict]) -> List[Dict]:
        """
        Process a chunk of products:
        1. Log chunk info
        2. Upload to Shopify (if configured)
        3. Mark as uploaded in tracker
        
        Returns list of successfully uploaded products
        """
        chunk_num = self.chunk_stats['chunks_processed'] + 1
        
        self.logger.info("=" * 80)
        self.logger.info(f"📦 PROCESSING CHUNK #{chunk_num}")
        self.logger.info(f"   Products in chunk: {len(chunk)}")
        self.logger.info("=" * 80)
        
        if self.progress_callback:
            self.progress_callback(
                f"Processing chunk #{chunk_num} ({len(chunk)} products)..."
            )
        
        uploaded_products = []
        
        # Upload if Shopify is configured
        if self.auto_upload and self.shopify_client:
            for idx, product in enumerate(chunk, 1):
                try:
                    self.logger.info(
                        f"⬆️  Uploading {idx}/{len(chunk)}: {product.get('name')}"
                    )
                    
                    # Upload to Shopify
                    result = self.shopify_client.create_product(
                        product,
                        status='draft',
                        default_inventory=1000
                    )
                    
                    if result:
                        shopify_id = result.get('id')
                        self.logger.info(f"✅ Uploaded to Shopify (ID: {shopify_id})")
                        
                        # Mark in tracker
                        self.upload_tracker.mark_uploaded(product, shopify_id)
                        
                        # Mark in database
                        try:
                            self.db_manager.mark_uploaded(
                                product.get('sku'),
                                str(shopify_id)
                            )
                        except Exception as e:
                            self.logger.warning(f"DB mark failed: {e}")
                        
                        uploaded_products.append(product)
                        self.chunk_stats['products_uploaded'] += 1
                    else:
                        self.logger.error(f"❌ Upload failed")
                        self.chunk_stats['upload_failures'] += 1
                    
                    time.sleep(0.5)  # Rate limiting
                    
                except Exception as e:
                    self.logger.error(f"Upload error: {e}")
                    self.chunk_stats['upload_failures'] += 1
        else:
            # No upload - just mark as scraped
            self.logger.info("⏭️  Auto-upload disabled, skipping Shopify upload")
            uploaded_products = chunk
        
        self.logger.info(f"✅ Chunk #{chunk_num} complete")
        self.logger.info(f"   Uploaded: {len(uploaded_products)}/{len(chunk)}")
        
        return uploaded_products
    
    def _print_final_stats(self):
        """Print final scraping statistics"""
        stats = self.chunk_stats
        upload_stats = self.upload_tracker.get_upload_stats()
        
        self.logger.info("")
        self.logger.info("=" * 80)
        self.logger.info("📊 FINAL STATISTICS")
        self.logger.info("=" * 80)
        self.logger.info(f"Chunks processed: {stats['chunks_processed']}")
        self.logger.info(f"Products scraped: {stats['products_scraped']}")
        self.logger.info(f"Products uploaded: {stats['products_uploaded']}")
        self.logger.info(f"Products skipped: {stats['products_skipped']}")
        self.logger.info(f"Upload failures: {stats['upload_failures']}")
        self.logger.info("")
        self.logger.info(f"Total lifetime uploads: {upload_stats['total_uploaded']}")
        self.logger.info("=" * 80)
        
        if self.progress_callback:
            self.progress_callback(
                f"✅ Complete! Scraped: {stats['products_scraped']}, "
                f"Uploaded: {stats['products_uploaded']}, "
                f"Skipped: {stats['products_skipped']}",
                stop_progress=True
            )