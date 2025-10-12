# scraper/coordinator.py
"""
Coordinator - Main orchestrator for the scraping process
FIXED: Proper catalog return after each product card
"""

import time
import threading
from typing import Any, Callable, Dict, List, Optional, Union

from selenium.webdriver.common.by import By

from scraper.browser_manager import BrowserManager
from scraper.persistence.database_manager import DatabaseManager
from scraper.persistence.resume_manager import ResumeManager
from scraper.navigation.catalog_navigator import CatalogNavigator
from scraper.navigation.filter_manager import FilterManager
from scraper.navigation.tab_navigator import TabNavigator
from scraper.extractors.product_extractor import ProductExtractor
from scraper.extractors.media_extractor import MediaExtractor
from scraper.extractors.description_extractor import DescriptionExtractor
from scraper.extractors.technical_data_extractor import TechnicalDataExtractor
from scraper.extractors.variant_extractor import VariantExtractor
from scraper.stability.driver_health import DriverHealthMonitor
from scraper.stability.recovery_manager import RecoveryManager
from scraper.utils.sku_generator import SKUGenerator
from scraper.utils.url_utils import canonical_url
from scraper.utils.scroll_utils import ScrollManager
from utils.logger import get_logger


class WiloScraperCoordinator:
    """Main coordinator for Wilo catalog scraping"""

    # ==================== Lifecycle ====================

    def __init__(self, settings: Any):
        self.settings = settings
        self.logger = get_logger(__name__)

        # Core managers
        self.browser_manager = BrowserManager(settings)
        self.db_manager = DatabaseManager(
            getattr(settings, "scraper_db_path", "data/wilo_scraper.db")
        )
        self.resume_manager = ResumeManager(
            getattr(settings, "resume_path", "logs/.wilo_resume.json")
        )
        self.health_monitor = DriverHealthMonitor()
        self.recovery_manager = RecoveryManager(self.browser_manager, self.resume_manager)
        self.sku_generator = SKUGenerator()

        # Extractors and navigators (initialized after driver setup)
        self.catalog_nav: Optional[CatalogNavigator] = None
        self.filter_manager: Optional[FilterManager] = None
        self.tab_navigator: Optional[TabNavigator] = None
        self.product_extractor: Optional[ProductExtractor] = None
        self.media_extractor: Optional[MediaExtractor] = None
        self.description_extractor: Optional[DescriptionExtractor] = None
        self.technical_extractor: Optional[TechnicalDataExtractor] = None
        self.variant_extractor: Optional[VariantExtractor] = None
        self.scroll_manager: Optional[ScrollManager] = None

        # State
        self.is_running: bool = False
        self._paused: bool = False
        self._pause_lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()

        # Callbacks
        self.progress_callback: Optional[Callable[[str], None]] = None
        self.products_callback: Optional[Callable[[Dict[str, Any]], None]] = None

        # Configuration
        self.catalog_list: List[Dict[str, Any]] = []
        self.current_catalog_url: str = (
            "https://wilo.com/de/de/Katalog/de/anwendung/industrie/heizung/heizung"
        )
        self._current_filter: str = ""

        # De-duplication (also duplicated in DB, but kept here for fast checks if needed)
        self._variant_seen: set = set()

    def _init_components(self) -> None:
        """Initialize all components after driver is ready"""
        driver = self.browser_manager.get_driver()

        self.catalog_nav = CatalogNavigator(driver, self.browser_manager)
        self.filter_manager = FilterManager(driver)
        self.tab_navigator = TabNavigator(driver)
        self.product_extractor = ProductExtractor(driver)
        self.media_extractor = MediaExtractor(driver)
        self.description_extractor = DescriptionExtractor(driver)
        self.technical_extractor = TechnicalDataExtractor(driver)
        self.variant_extractor = VariantExtractor()
        self.scroll_manager = ScrollManager(driver)

    # ==================== Helpers ====================

    def _resume_state(self) -> Dict[str, Any]:
        """
        Safely obtain current resume state regardless of implementation details
        of ResumeManager (supports .state dict or .get_state()).
        """
        try:
            if hasattr(self.resume_manager, "get_state"):
                state = self.resume_manager.get_state()
                if state:
                    return state
        except Exception:
            pass
        return getattr(self.resume_manager, "state", {}) or {}

    def _progress(self, msg: str) -> None:
        if self.progress_callback:
            try:
                self.progress_callback(msg)
            except Exception:
                # Never crash on UI callback errors
                pass

    # ==================== Public API ====================

    def set_progress_callback(self, callback: Callable[[str], None]) -> None:
        """Set callback for progress updates"""
        self.progress_callback = callback

    def set_products_callback(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        """Set callback for product updates"""
        self.products_callback = callback

    def set_catalog_list(self, catalog_list: List[Dict[str, Any]]) -> None:
        """Set list of catalogs to scrape"""
        self.catalog_list = catalog_list or []
        if self.catalog_list:
            self.current_catalog_url = self.catalog_list[0]["url"]

    def start_scraping(self, max_products: Optional[int] = 2) -> List[Dict[str, Any]]:
        """Start the scraping process"""
        try:
            self.is_running = True
            self.sku_generator.reset()
            self._variant_seen.clear()

            # Setup browser
            if not self.browser_manager.setup_driver():
                raise RuntimeError("Failed to setup browser")

            # Initialize components
            self._init_components()

            # Determine scraping mode
            if self.catalog_list:
                return self._scrape_multiple_catalogs(max_products or 0)
            else:
                return self._scrape_single_catalog(max_products or 0)

        except Exception as e:
            self.logger.error(f"Scraping failed: {e}")
            if self.progress_callback:
                try:
                    self.progress_callback(f"Scraping failed: {e}")
                except Exception:
                    pass
            return []
        finally:
            # Always cleanup
            try:
                self.browser_manager.quit()
            finally:
                self.db_manager.close()

    def stop(self) -> None:
        """Stop scraping"""
        self.is_running = False
        self.logger.info("Stopping scraper...")

    def pause(self) -> None:
        """Pause scraping"""
        with self._pause_lock:
            if not self._paused:
                self._paused = True
                self._pause_event.clear()
                self.logger.info("⏸️  Scraper paused")

    def resume(self) -> None:
        """Resume scraping"""
        with self._pause_lock:
            if self._paused:
                self._paused = False
                self._pause_event.set()
                self.logger.info("▶️  Scraper resumed")

    def check_pause(self) -> None:
        """Check if paused and wait"""
        if self._paused:
            self._progress("⏸️  Paused - click Resume to continue")
            self._pause_event.wait()

    def is_paused_state(self) -> bool:
        """Check if currently paused"""
        return self._paused

    # ==================== Scraping Logic ====================

    def _scrape_multiple_catalogs(self, max_products_per_filter: int) -> List[Dict[str, Any]]:
        """Scrape multiple catalogs with filters"""
        all_products: List[Dict[str, Any]] = []

        for catalog_idx, catalog in enumerate(self.catalog_list, 1):
            if not self.is_running:
                break

            catalog_url = catalog["url"]
            stichworts = catalog.get("stichworts", [])

            self.logger.info("=" * 80)
            self.logger.info(f"CATALOG {catalog_idx}/{len(self.catalog_list)}: {catalog_url}")
            self.logger.info(f"Filters: {len(stichworts)}")

            if not stichworts:
                products = self._scrape_catalog_with_filter(
                    catalog_url, "", max_products_per_filter, catalog_idx, 0, 1
                )
                all_products.extend(products)
            else:
                for filter_idx, stichwort in enumerate(stichworts, 1):
                    if not self.is_running:
                        break

                    products = self._scrape_catalog_with_filter(
                        catalog_url,
                        stichwort,
                        max_products_per_filter,
                        catalog_idx,
                        filter_idx,
                        len(stichworts),
                    )
                    all_products.extend(products)

        self.logger.info(f"Total products: {len(all_products)}")
        return all_products

    def _scrape_single_catalog(self, max_products: int) -> List[Dict[str, Any]]:
        """Scrape single catalog (backward compatibility)"""
        assert self.catalog_nav and self.filter_manager

        self.catalog_nav.navigate_to_catalog(self.current_catalog_url)

        # Apply filter if configured
        filter_text = getattr(self.settings, "catalog_filter_text", "").strip()
        if filter_text:
            self._current_filter = filter_text
            try:
                self.filter_manager.apply_filter(filter_text)
                self.browser_manager.take_screenshot("filter_applied.png")
            except Exception as e:
                self.logger.warning(f"Could not apply filter: {e}")

        return self._extract_products_from_cards(max_products)

    def _scrape_catalog_with_filter(
        self,
        catalog_url: str,
        filter_text: str,
        max_products: int,
        catalog_idx: int,
        filter_idx: int,
        total_filters: int,
    ) -> List[Dict[str, Any]]:
        """Scrape catalog with specific filter"""
        assert self.catalog_nav and self.filter_manager

        self._current_filter = filter_text

        # Navigate
        self.catalog_nav.navigate_to_catalog(catalog_url)

        # Apply filter
        if filter_text:
            try:
                self.filter_manager.apply_filter(filter_text)
                time.sleep(2)
            except Exception as e:
                self.logger.warning(f"Filter failed: {e}")

        # Save state
        try:
            self.resume_manager.save_state(
                phase="catalog", catalog_url=catalog_url, applied_filter=filter_text
            )
        except Exception as e:
            self.logger.warning(f"Failed to save resume state: {e}")

        # Extract products
        products = self._extract_products_from_cards(max_products)

        # Tag products for traceability
        for product in products:
            product["catalog_url"] = catalog_url
            product["applied_filter"] = filter_text
            product["catalog_index"] = catalog_idx
            product["filter_index"] = filter_idx
            product["total_filters_in_catalog"] = total_filters

        return products

    def _extract_products_from_cards(self, max_products: int) -> List[Dict[str, Any]]:
        """Extract products from catalog cards"""
        assert self.catalog_nav and self.product_extractor

        all_products: List[Dict[str, Any]] = []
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
                    self.logger.warning("No more cards found, stopping")
                    break
                self.catalog_nav.scroll_to_load_more_cards()
                continue

            if i >= len(cards):
                if unlimited:
                    self.logger.info("No more cards, finishing")
                    break
                else:
                    self.catalog_nav.scroll_to_load_more_cards()
                    continue

            consecutive_failures = 0
            card = cards[i]

            # Extract and process
            try:
                card_data = self.product_extractor.extract_card_data(card, i)
                # Ensure required fields exist
                card_data.setdefault("card_index", i)
                card_data.setdefault("card_image_url", "")
                card_data["applied_filter"] = self._current_filter

                product_data = self._process_product_card(card, card_data, i)

                if product_data:
                    if isinstance(product_data, list):
                        all_products.extend(product_data)
                        for pd in product_data:
                            if self.products_callback:
                                try:
                                    self.products_callback(pd)
                                except Exception:
                                    pass
                    else:
                        all_products.append(product_data)
                        if self.products_callback:
                            try:
                                self.products_callback(product_data)
                            except Exception:
                                pass

                processed += 1
            except Exception as e:
                self.logger.error(f"Error processing card {i + 1}: {e}")

            i += 1
            time.sleep(2)

        return all_products

    def _process_product_card(
        self, card: Any, card_data: Dict[str, Any], index: int
    ) -> Union[List[Dict[str, Any]], Dict[str, Any], None]:
        """
        Process a single product card - FIXED FLOW
        1. Click card → Go to product page
        2. Extract product info (H1, images, descriptions)
        3. Open versions tab
        4. Collect ALL variant rows ONCE
        5. Process ALL variants (stay on variant pages)
        6. ✅ FIXED: Return to catalog after ALL variants done
        """
        assert self.catalog_nav and self.filter_manager and self.tab_navigator
        assert self.media_extractor and self.description_extractor and self.technical_extractor
        assert self.scroll_manager

        state = self._resume_state()
        catalog_url = state.get("catalog_url", "")
        current_filter = state.get("applied_filter")

        try:
            # Click card to navigate to product page
            self.catalog_nav.click_product_card(card, index)
            time.sleep(3)

            # Take screenshot
            self.browser_manager.take_screenshot(f"product_{index}_page")

            # Extract product details
            product_data = self._extract_product_details(card_data)

            if not product_data:
                self.logger.warning(f"Failed to extract product details for card {index}")
                # Return to catalog even on failure
                if catalog_url:
                    self.catalog_nav.return_to_catalog(catalog_url)
                    if current_filter:
                        self.filter_manager.apply_filter(current_filter)
                return []

            # Extract H1
            product_h1 = product_data.get("product_h1", "")

            # Open versions tab
            self.tab_navigator.open_versions_tab()
            time.sleep(2)

            # Collect all variant rows ONCE
            tbody_xpath = (
                "//table[contains(@class,'cl-table-collapse')]//tbody | "
                "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//tbody"
            )
            rows = self.scroll_manager.collect_all_rows(tbody_xpath)
            if not rows:
                self.logger.warning(f"No variant rows found for: {product_h1}")
                # Return to catalog even if no variants
                if catalog_url:
                    self.catalog_nav.return_to_catalog(catalog_url)
                    if current_filter:
                        self.filter_manager.apply_filter(current_filter)
                return []

            # Get base URL for this product
            driver = self.browser_manager.get_driver()
            base_url = driver.current_url

            # Process ALL variants
            variant_products = self._process_variants(
                rows,
                card_data,
                product_data.get("product_h1", ""),
                base_url,
                product_data.get("media_items", []),
                product_data.get("short_desc", ""),
                product_data.get("advantages", []),
                product_data.get("long_desc", ""),
            )

            # ✅✅✅ CRITICAL FIX: Return to catalog after ALL variants done
            self.logger.info("=" * 80)
            self.logger.info(f"🔙 RETURNING TO CATALOG (processed {len(variant_products)} variants)")
            self.logger.info("=" * 80)

            if catalog_url:
                success = self.catalog_nav.return_to_catalog(catalog_url)

                if success:
                    self.logger.info("✅ Successfully returned to catalog")
                    time.sleep(3)  # Wait for catalog to load

                    # Re-apply the current filter
                    if current_filter:
                        try:
                            self.logger.info(f"🔧 Re-applying filter: {current_filter}")
                            self.filter_manager.apply_filter(current_filter)
                            time.sleep(2)
                            self.logger.info("✅ Filter re-applied")
                        except Exception as e:
                            self.logger.warning(f"⚠️  Could not re-apply filter: {e}")
                else:
                    self.logger.warning("⚠️  Return to catalog may have failed")

            return variant_products

        except Exception as e:
            self.logger.error(f"Card {index} processing failed: {e}")
            # Try to return to catalog on error
            try:
                if catalog_url:
                    self.logger.info("🔙 Attempting catalog return after error...")
                    self.catalog_nav.return_to_catalog(catalog_url)
                    if current_filter:
                        self.filter_manager.apply_filter(current_filter)
            except Exception as return_error:
                self.logger.error(f"Failed to return to catalog: {return_error}")
            return []

    def _extract_product_details(self, card_data: Dict[str, Any]) -> Dict[str, Any]:
        """Extract all product details including variants"""
        assert self.product_extractor and self.media_extractor and self.description_extractor

        # Extract H1
        product_h1 = self.product_extractor.extract_h1_product_name()

        # Extract media and descriptions
        media_items = self.media_extractor.extract_all_media()
        short_desc = self.description_extractor.extract_short_description(product_h1)
        advantages = self.description_extractor.extract_advantages()
        long_desc = self.description_extractor.extract_long_description(product_h1)

        return {
            "product_h1": product_h1,
            "media_items": media_items,
            "short_desc": short_desc,
            "advantages": advantages,
            "long_desc": long_desc,
        }

    def _process_variants(
        self,
        rows: List[Any],
        card_data: Dict[str, Any],
        product_h1: str,
        base_url: str,
        media_items: Dict[str, Any],
        short_desc: str,
        advantages: List[str],
        long_desc: str,
    ) -> List[Dict[str, Any]]:
        """
        Process all variants - FIXED FLOW
        1. Extract ALL variant data from rows FIRST (before navigation)
        2. Then navigate to each variant using the pre-extracted data
        """
        assert self.variant_extractor and self.technical_extractor and self.tab_navigator

        variant_products: List[Dict[str, Any]] = []

        self.logger.info(f"🔄 Processing {len(rows)} variants for: {product_h1}")

        # STEP 1: Extract ALL variant data upfront (while rows are fresh)
        variant_data_list: List[Dict[str, Any]] = []
        for idx, row in enumerate(rows):
            try:
                version_title = self.variant_extractor.extract_version_title(row, idx)
                article_number = self.variant_extractor.extract_article_number(row)
                variant_href = self.variant_extractor.extract_variant_href(row)

                variant_data_list.append(
                    {
                        "idx": idx,
                        "version_title": version_title,
                        "article_number": article_number,
                        "variant_href": variant_href,
                    }
                )

                # Log Artikelnummer
                if article_number:
                    self.logger.info(f"[row {idx + 1}] Artikelnummer: {article_number}")
                else:
                    self.logger.info(f"[row {idx + 1}] No Artikelnummer found")

            except Exception as e:
                self.logger.warning(f"Failed to extract data from row {idx + 1}: {e}")
                variant_data_list.append(
                    {
                        "idx": idx,
                        "version_title": f"Variant {idx + 1}",
                        "article_number": None,
                        "variant_href": None,
                    }
                )

        # STEP 2: Now navigate to each variant and extract technical data
        for variant_data in variant_data_list:
            self.check_pause()
            if not self.is_running:
                break

            idx = variant_data["idx"]

            try:
                # Extract variant using pre-extracted data
                variant = self._extract_single_variant_with_data(
                    variant_data,
                    card_data,
                    product_h1,
                    base_url,
                    media_items,
                    short_desc,
                    advantages,
                    long_desc,
                )

                if variant:
                    variant_products.append(variant)
                    self.logger.info(f"✅ Variant {idx + 1}/{len(rows)} extracted")
                else:
                    self.logger.warning(f"⚠️  Variant {idx + 1}/{len(rows)} skipped")

            except Exception as e:
                self.logger.error(f"❌ Variant {idx + 1}/{len(rows)} failed: {e}")
                continue

        self.logger.info(f"✅ Completed: {len(variant_products)}/{len(rows)} variants extracted")
        return variant_products

    def _extract_single_variant_with_data(
        self,
        variant_data: Dict[str, Any],
        card_data: Dict[str, Any],
        product_h1: str,
        base_url: str,
        media_items: Dict[str, Any],
        short_desc: str,
        advantages: List[str],
        long_desc: str,
    ) -> Optional[Dict[str, Any]]:
        """
        Extract single variant using pre-extracted data
        (No need to read from stale row element)
        """
        assert self.technical_extractor and self.tab_navigator

        try:
            driver = self.browser_manager.get_driver()

            # Get pre-extracted data
            idx = variant_data["idx"]
            version_title = variant_data["version_title"]
            article_number = variant_data["article_number"]
            variant_href = variant_data["variant_href"]

            # Check if already scraped
            if variant_href:
                canonical_href = canonical_url(variant_href)
                if self.db_manager.is_scraped(canonical_href):
                    self.logger.info(f"🟡 Already scraped: {canonical_href}")
                    return None

            # Navigate to variant page using href
            if not variant_href:
                self.logger.warning(f"No href found for variant {idx + 1}")
                return None

            self.logger.debug(f"Navigating to variant: {variant_href}")
            driver.get(variant_href)
            time.sleep(3)

            # Verify page loaded
            from selenium.webdriver.support.ui import WebDriverWait
            from selenium.webdriver.support import expected_conditions as EC

            wait = WebDriverWait(driver, 10)
            try:
                wait.until(EC.presence_of_element_located((By.TAG_NAME, "h1")))
            except Exception:
                self.logger.warning(f"Variant {idx + 1} page didn't load properly")
                return None

            # Extract technical data
            try:
                tables = self.technical_extractor.extract_technical_tables()
                self.logger.debug(f"Extracted {len(tables)} technical tables")
            except Exception as e:
                self.logger.warning(f"Failed to extract tables: {e}")
                tables = []

            # Extract weight
            try:
                weight_kg = self.technical_extractor.extract_weight(self.tab_navigator)
            except Exception as e:
                self.logger.warning(f"Failed to extract weight: {e}")
                weight_kg = None

            # Build variant product
            variant_product = self._build_variant_product(
                card_data,
                product_h1,
                version_title,
                article_number,
                idx,
                media_items,
                short_desc,
                advantages,
                long_desc,
                tables,
                weight_kg,
            )

            # Save to database
            try:
                variant_url = canonical_url(driver.current_url)
                self.db_manager.mark_scraped(
                    variant_url=variant_url,
                    product_h1=product_h1,
                    version_title=version_title,
                    article_number=article_number,
                    sku=variant_product["sku"],
                )
            except Exception as e:
                self.logger.warning(f"Failed to save to DB: {e}")

            # STAY on variant page - don't go back!
            return variant_product

        except Exception as e:
            self.logger.error(f"Variant extraction failed: {e}")
            return None

    def _build_variant_product(
        self,
        card_data: Dict[str, Any],
        product_h1: str,
        version_title: str,
        article_number: Optional[str],
        idx: int,
        media_items: Dict[str, Any],
        short_desc: str,
        advantages: List[str],
        long_desc: str,
        tables: List[Dict[str, Any]],
        weight_kg: Optional[Union[str, float]],
    ) -> Dict[str, Any]:
        """Build variant product dictionary"""
        assert self.description_extractor

        # Generate SKU
        sku_fallback = f"{product_h1}-{idx + 1}"
        sku = self.sku_generator.generate(article_number, sku_fallback)

        # Build description
        applied_filter = card_data.get("applied_filter", "")
        full_desc_body = self.description_extractor.build_full_description(
            short_desc, advantages, long_desc, tables, product_h1
        )

        prepend = (
            f"<p><strong>Wilo - ({applied_filter}) - {version_title}</strong></p>"
            if applied_filter
            else f"<p><strong>Wilo - {version_title}</strong></p>"
        )
        full_desc = f"{prepend}\n{full_desc_body}"

        product_name = (
            f"Wilo - ({applied_filter}) - {version_title}"
            if applied_filter
            else f"Wilo - {version_title}"
        )

        return {
            "id": f"catalog_{card_data['card_index'] + 1}_{idx + 1}_{int(time.time())}",
            "name": product_name,
            "category": "Industrie Heizung",
            "subcategory": "Heizungspumpen",
            "source": "catalog",
            "card_image_url": card_data.get("card_image_url", ""),
            "product_images": media_items.get("images", []),
            "product_videos": media_items.get("videos", []),
            "all_media": media_items.get("all_media", []),
            "short_description": short_desc,
            "advantages": advantages,
            "long_description": long_desc,
            "full_description": full_desc,
            "technical_specifications": tables,
            "product_url": self.browser_manager.get_driver().current_url,
            "extracted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "specifications": {
                "brand": "Wilo",
                "series": product_h1,
                "application": "Industrie Heizung",
                "type": "Heizungspumpe",
            },
            "price": "Price on request",
            "currency": "EUR",
            "country": "Germany",
            "status": "Catalog Product",
            "weight_kg": weight_kg,
            "article_number": article_number,
            "sku": sku,
            "shopify": {"sku": sku},
            "card_index": card_data["card_index"],
            "variant_index": idx + 1,
        }

    def _build_single_product(
        self,
        card_data: Dict[str, Any],
        product_h1: str,
        media_items: Dict[str, Any],
        short_desc: str,
        advantages: List[str],
        long_desc: str,
    ) -> Dict[str, Any]:
        """Build single product (no variants)"""
        assert self.description_extractor and self.technical_extractor

        driver = self.browser_manager.get_driver()
        tables = self.technical_extractor.extract_technical_tables()

        full_desc = self.description_extractor.build_full_description(
            short_desc, advantages, long_desc, tables, product_h1
        )

        product = {
            "id": f"catalog_{card_data['card_index'] + 1}_{int(time.time())}",
            "name": product_h1,
            "category": "Industrie Heizung",
            "subcategory": "Heizungspumpen",
            "source": "catalog",
            "card_image_url": card_data.get("card_image_url", ""),
            "product_images": media_items.get("images", []),
            "product_videos": media_items.get("videos", []),
            "all_media": media_items.get("all_media", []),
            "short_description": short_desc,
            "advantages": advantages,
            "long_description": long_desc,
            "full_description": full_desc,
            "technical_specifications": tables,
            "product_url": driver.current_url,
            "extracted_at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "specifications": {
                "brand": "Wilo",
                "series": product_h1,
                "application": "Industrie Heizung",
                "type": "Heizungspumpe",
            },
            "price": "Price on request",
            "currency": "EUR",
            "country": "Germany",
            "status": "Catalog Product",
            "weight_kg": None,
        }

        # Mark in DB
        try:
            self.db_manager.mark_scraped(
                variant_url=canonical_url(driver.current_url),
                product_h1=product_h1,
                version_title=product_h1,
                article_number=None,
                sku=None,
            )
        except Exception as e:
            self.logger.warning(f"Failed to save single product to DB: {e}")

        return product
