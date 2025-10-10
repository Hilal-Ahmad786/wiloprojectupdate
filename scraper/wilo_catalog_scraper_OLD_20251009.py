# scraper/wilo_catalog_scraper.py

"""
Enhanced Wilo Catalog Scraper with Produktauswahl navigation, table extraction,
listing-page filter, and per-version (variant) scraping including weight.

DB PATCH (2025-10-01):
- Persistent SQLite DB (default: data/wilo_scraper.db) to remember scraped variants across runs.
- Skips a variant row BEFORE clicking if its canonical link is already recorded.
- Records: variant_url (unique), product_h1, version_title, article_number, sku, scraped_at, uploaded flag, shopify_product_id.
- Helper methods: db_is_scraped(), db_mark_scraped(), db_mark_uploaded_by_sku().

CHANGES (2025-09-17):
- Artikelnummer is extracted ONLY if a <th> with "Artikelnummer" exists in the versions table.
  No fallback to the 6th <td>. Prevents values like "230 mm" being misread as Artikelnummer.
- Relaxed H1/family sanity check so variant pages like "atmos tera-sch..." are accepted for
  "Wilo-Atmos TERA-SCH" families. Avoids false recover loops.

ADDITIONAL FIXES (2025-09-17, set B):
- Deterministic ordering: we add (card_index, variant_index) to each variant and sort the final list
  so all variants of one product appear together, in-table order.
- De-duplication: skip a variant if its (family H1, variant URL without query) was already scraped (in-memory).
- Robust version title: fall back to <a aria-label|title>, then cell text, then variant H1 if empty.
- Disable card-level resume temporarily (cards can reorder after filter/navigation), to prevent
  A→B→A→B duplication across runs. Variant-level checkpoints remain within a session.
- Reset per-run sets (_sku_seen, _variant_seen) at the start of start_scraping().

Unlimited mode (2025-10-01):
- extract_products_from_cards accepts max_products=None or <=0 to process until no more cards are found.
"""

# At the TOP of your existing wilo_catalog_scraper.py file

from scraper.coordinator import WiloScraperCoordinator as WiloCatalogScraper

# That's it! Now WiloCatalogScraper points to the new modular version


import time
import re
import os
import json
import sqlite3
import threading
from urllib.parse import urlparse, urlunparse

from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from selenium.common.exceptions import WebDriverException

from scraper.browser_manager import BrowserManager
from utils.logger import get_logger
from scraper.scraper_pause_mixin import PauseResumeMixin


class WiloCatalogScraper:
    """Enhanced catalog scraper for Wilo products, with persistent DB tracking."""

    # ----------------------------- Init -----------------------------
    def __init__(self, settings):
        super().__init__()
        self.settings = settings
        self.browser_manager = BrowserManager(settings)        
        self.logger = get_logger(__name__)
        self.is_running = False
        
        # Pause/Resume support
        self._paused = False
        self._pause_lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()

        self.progress_callback = None
        self.products_callback = None
        
        # Catalog configuration
        self.catalog_list = []
        self.current_catalog_url = "https://wilo.com/de/de/Katalog/de/anwendung/industrie/heizung/heizung"
        self.catalog_url = self.current_catalog_url
        self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""
        self._current_filter = ""

        # Resume / checkpointing
        self.resume_path = getattr(settings, "resume_path", "logs/.wilo_resume.json")
        self._resume_state = self._load_resume_state()

        # De-duplication
        self._sku_seen = set()
        self._variant_seen = set()

        # NEW: Stability counters
        self._variants_processed_since_restart = 0
        self._max_variants_before_restart = 25  # Restart Chrome every 25 variants

        # Database
        self.db_path = getattr(settings, "scraper_db_path", "data/wilo_scraper.db")
        self._db_conn = None
        self._db_lock = threading.Lock()
        self._db_init()
    # ----------------------------- Public hooks -----------------------------
    def set_progress_callback(self, callback):
        """Set callback for progress updates"""
        self.progress_callback = callback

    def set_products_callback(self, callback):
        """Set callback for product updates"""
        self.products_callback = callback

    def set_catalog_list(self, catalog_list):
        """
        Set list of catalogs to scrape.
        
        catalog_list format:
        [
            {
                'url': 'https://wilo.com/...',
                'stichworts': ['Filter1', 'Filter2', ...]
            },
            ...
        ]
        """
        self.catalog_list = catalog_list or []
        if self.catalog_list:
            self.current_catalog_url = self.catalog_list[0]['url']



    def _get_current_filter(self):
        """Get the currently active filter (multi-catalog or single-catalog mode)."""
        # Priority: _current_filter (multi-catalog) > filter_text (single-catalog) > empty
        current = getattr(self, '_current_filter', '') or getattr(self, 'filter_text', '') or ''
        return current


    def pause(self):
        """Pause the scraping operation"""
        with self._pause_lock:
            if not self._paused:
                self._paused = True
                self._pause_event.clear()
                self.logger.info("⏸️ Scraper paused")
                if self.progress_callback:
                    self.progress_callback("⏸️ Paused - waiting to resume...")
    
    def resume(self):
        """Resume the scraping operation"""
        with self._pause_lock:
            if self._paused:
                self._paused = False
                self._pause_event.set()
                self.logger.info("▶️ Scraper resumed")
                if self.progress_callback:
                    self.progress_callback("▶️ Resumed scraping...")
    
    def check_pause(self):
        """Check if paused and wait until resumed. Call this in loops."""
        if self._paused:
            if self.progress_callback:
                self.progress_callback("⏸️ Paused - click Resume to continue")
            self._pause_event.wait()  # Block until resume() is called
    
    def is_paused_state(self):
        """Check if currently paused"""
        return self._paused

    # ----------------------------- DB helpers -----------------------------
    def _db_connect(self):
        if self._db_conn is None:
            os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
            self._db_conn = sqlite3.connect(
                self.db_path, 
                timeout=30,
                check_same_thread=False
            )
            self._db_conn.row_factory = sqlite3.Row
        return self._db_conn

    def _db_init(self):
        """Initialize database with CORRECT schema"""
        try:
            conn = self._db_connect()
            cur = conn.cursor()
            
            # Check if table exists
            cur.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='scraped_variants'
            """)
            table_exists = cur.fetchone()
            
            if not table_exists:
                # Create new table with correct schema
                cur.execute("""
                    CREATE TABLE scraped_variants (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        variant_url TEXT UNIQUE,
                        product_h1 TEXT,
                        version_title TEXT,
                        article_number TEXT,
                        sku TEXT,
                        scraped_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        uploaded INTEGER DEFAULT 0,
                        shopify_product_id TEXT
                    );
                """)
                self.logger.info("✅ Created scraped_variants table with correct schema")
            else:
                # Verify schema and add missing columns if needed
                cur.execute("PRAGMA table_info(scraped_variants)")
                columns = {row[1] for row in cur.fetchall()}
                
                if 'version_title' not in columns:
                    self.logger.warning("⚠️  Adding missing version_title column")
                    cur.execute("ALTER TABLE scraped_variants ADD COLUMN version_title TEXT")
            
            # Create indexes
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_sku ON scraped_variants(sku);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_article ON scraped_variants(article_number);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_uploaded ON scraped_variants(uploaded);")
            
            conn.commit()
            self.logger.info("✅ Database initialized successfully")
            
        except Exception as e:
            self.logger.error(f"❌ DB init failed: {e}")

    def db_is_scraped(self, variant_url: str) -> bool:
        """Return True if this canonical variant URL is already recorded."""
        try:
            url = self._canonical_url(variant_url)
            with self._db_lock:
                conn = self._db_connect()
                cur = conn.cursor()
                cur.execute("SELECT 1 FROM scraped_variants WHERE variant_url = ? LIMIT 1;", (url,))
                return cur.fetchone() is not None
        except Exception as e:
            self.logger.warning(f"db_is_scraped error: {e}")
            return False

    def db_mark_scraped(self, *, variant_url: str, product_h1: str, version_title: str,
                        article_number: str | None, sku: str | None):
        """Upsert a record that this variant was scraped."""
        try:
            url = self._canonical_url(variant_url)
            with self._db_lock:
                conn = self._db_connect()
                cur = conn.cursor()
                # Try update first (preserve uploaded if set)
                cur.execute(
                    """
                    UPDATE scraped_variants
                    SET product_h1 = COALESCE(?, product_h1),
                        version_title = COALESCE(?, version_title),
                        article_number = COALESCE(?, article_number),
                        sku = COALESCE(?, sku),
                        scraped_at = CURRENT_TIMESTAMP
                    WHERE variant_url = ?;
                    """,
                    (product_h1 or None, version_title or None, article_number or None, sku or None, url),
                )
                if cur.rowcount == 0:
                    cur.execute(
                        """
                        INSERT OR IGNORE INTO scraped_variants
                            (variant_url, product_h1, version_title, article_number, sku)
                        VALUES (?, ?, ?, ?, ?);
                        """,
                        (url, product_h1 or None, version_title or None, article_number or None, sku or None),
                    )
                conn.commit()
        except Exception as e:
            self.logger.warning(f"db_mark_scraped error: {e}")

    def db_mark_uploaded_by_sku(self, sku: str, shopify_product_id: str | None = None):
        """Mark all rows with this SKU as uploaded (can be called by the uploader)."""
        try:
            if not sku:
                return
            conn = self._db_connect()
            cur = conn.cursor()
            if shopify_product_id:
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE sku=?;",
                    (str(shopify_product_id), sku),
                )
            else:
                cur.execute("UPDATE scraped_variants SET uploaded=1 WHERE sku=?;", (sku,))
            conn.commit()
        except Exception as e:
            self.logger.warning(f"db_mark_uploaded_by_sku error: {e}")

    # ----------------------------- Crash / resume utilities -----------------------------
    def _is_fatal_driver_error(self, err: Exception) -> bool:
        msg = (str(err) or "").lower()
        needles = [
            "tab crashed", "target closed", "chrome not reachable",
            "disconnected", "invalid session id", "cannot determine loading status"
        ]
        return isinstance(err, WebDriverException) and any(n in msg for n in needles)



    def _save_resume_state(self, **kwargs):
        """Save resume state with filter and catalog tracking."""
        state = {
            "catalog_url": self.current_catalog_url,
            "applied_filter": self._get_current_filter(),  # Save current filter!
            **kwargs,
            "ts": time.time(),
        }
        try:
            os.makedirs(os.path.dirname(self.resume_path) or ".", exist_ok=True)
            with open(self.resume_path, "w", encoding="utf-8") as f:
                json.dump(state, f, ensure_ascii=False, indent=2)
            self._resume_state = state
            self.logger.debug(f"📝 Resume state saved: phase={state.get('phase')}, filter={state.get('applied_filter')}")
        except Exception as e:
            self.logger.warning(f"Could not save resume state: {e}")




    def _load_resume_state(self):
        try:
            if os.path.exists(self.resume_path):
                with open(self.resume_path, "r", encoding="utf-8") as f:
                    return json.load(f)
        except Exception:
            pass
        return {}

    def _clear_resume_state(self):
        self._resume_state = {}
        try:
            if os.path.exists(self.resume_path):
                os.remove(self.resume_path)
        except Exception:
            pass


    def _hard_driver_recover(self):
        """Fully restart Chrome and restore to the exact state before crash."""
        self.logger.info("🔄 Starting hard driver recovery...")
        
        # Save current state before restart
        resume_state = self._resume_state.copy() if self._resume_state else {}
        
        try:
            # Step 1: Quit existing browser
            self.browser_manager.quit()
            time.sleep(2)
        except Exception as e:
            self.logger.warning(f"Error during quit: {e}")
        
        # Step 2: Setup fresh driver
        if not self.browser_manager.setup_driver():
            raise RuntimeError("Could not restart Chrome after crash")
        
        # Step 3: Get NEW driver instance
        driver = self.browser_manager.get_driver()
        
        # Step 4: Restore to catalog
        catalog_url = resume_state.get('catalog_url', self.current_catalog_url)
        self.logger.info(f"Navigating to catalog: {catalog_url}")
        driver.get(catalog_url)
        time.sleep(5)
        
        # Step 5: Re-apply the CORRECT filter from resume state
        filter_to_apply = resume_state.get('applied_filter', '') or self._get_current_filter()
        if filter_to_apply:
            try:
                self.logger.info(f"🔄 Restoring filter: {filter_to_apply}")
                self._apply_filter_on_listing(filter_to_apply)
                time.sleep(2)
                self.browser_manager.take_screenshot("recovery_filter_applied.png")
            except Exception as e:
                self.logger.error(f"Could not re-apply filter after recovery: {e}")
                self.browser_manager.take_screenshot("recovery_filter_failed.png")
        
        self.logger.info("✅ Hard driver recovery complete")


    def _is_driver_alive(self) -> bool:
        """Check if driver is responsive"""
        try:
            driver = self.browser_manager.get_driver()
            _ = driver.current_url
            _ = driver.title
            return True
        except Exception as e:
            self.logger.warning(f"Driver health check failed: {e}")
            return False

    def _ensure_driver_alive(self, context="operation"):
        """Ensure driver is alive before critical operations"""
        if not self._is_driver_alive():
            self.logger.error(f"💀 Driver is dead before {context}, forcing restart...")
            self._restart_driver_with_context()

    def _restart_driver_with_context(self):
        """Restart driver and restore full context (catalog + filter + product page)"""
        self.logger.info("🔄 Starting driver restart with context restoration...")
        
        # Save current state
        resume_state = self._resume_state.copy() if self._resume_state else {}
        
        try:
            # Step 1: Quit existing browser
            try:
                self.browser_manager.quit()
            except:
                pass
            time.sleep(3)
            
            # Step 2: Setup fresh driver
            if not self.browser_manager.setup_driver():
                raise RuntimeError("Failed to restart Chrome")
            
            # Step 3: Get fresh driver
            driver = self.browser_manager.get_driver()
            
            # Step 4: Restore catalog page
            catalog_url = resume_state.get('catalog_url', self.current_catalog_url)
            self.logger.info(f"📍 Navigating to catalog: {catalog_url}")
            driver.get(catalog_url)
            time.sleep(5)
            
            # Step 5: Re-apply filter
            filter_to_apply = resume_state.get('applied_filter', '') or self._current_filter
            if filter_to_apply:
                self.logger.info(f"🔧 Restoring filter: {filter_to_apply}")
                try:
                    self._apply_filter_on_listing(filter_to_apply)
                    time.sleep(2)
                except Exception as e:
                    self.logger.error(f"Filter restoration failed: {e}")
            
            # Step 6: If we were in middle of variants, restore product page
            if resume_state.get('phase') == 'variant':
                base_url = resume_state.get('base_product_url')
                product_h1 = resume_state.get('product_h1')
                
                if base_url and product_h1:
                    self.logger.info(f"📄 Restoring product page: {base_url}")
                    driver.get(base_url)
                    time.sleep(3)
                    
                    # Open versions tab
                    try:
                        self._open_any_tab_that_reveals_versions()
                        self._wait_for_versions_table()
                        self.logger.info("✅ Product page and versions table restored")
                    except Exception as e:
                        self.logger.warning(f"Could not restore versions tab: {e}")
            
            # Reset counter
            self._variants_processed_since_restart = 0
            
            self.logger.info("✅ Driver restart with context complete")
            self.browser_manager.take_screenshot("driver_restart_success.png")
            
        except Exception as e:
            self.logger.error(f"❌ Driver restart failed: {e}")
            raise


    def _check_and_restart_if_needed(self):
        """Check if we should proactively restart Chrome"""
        if self._variants_processed_since_restart >= self._max_variants_before_restart:
            self.logger.info(
                f"🔄 Proactive restart: Processed {self._variants_processed_since_restart} variants, "
                f"restarting Chrome to maintain stability..."
            )
            self._restart_driver_with_context()


    # ----------------------------- Versions table helpers -----------------------------
    def _header_index_map(self):
        """
        (Legacy) Return {normalized_header_text: zero_based_index} for the active versions table.
        Kept for compatibility in case you still need it elsewhere.
        """
        driver = self.browser_manager.get_driver()
        ths = driver.find_elements(
            By.XPATH,
            "("
            "//th[contains(@class,'cl-arrow-table')] | "
            "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//thead//th"
            ")[position()>0]"
        )
        m = {}
        for i, th in enumerate(ths):
            t = re.sub(r"\s+", " ", (th.text or "")).strip().lower()
            if t:
                m[t] = i
        return m

    def _table_header_index_map(self, row):
        """
        Build a header map ONLY for the table that contains the given row.
        Ensures column indices correspond to that exact table.
        """
        try:
            table = row.find_element(By.XPATH, "ancestor::table[1]")
        except Exception:
            return {}
        ths = table.find_elements(By.XPATH, ".//thead//th")
        m = {}
        for i, th in enumerate(ths):
            t = re.sub(r"\s+", " ", (th.text or "")).strip().lower()
            if t:
                m[t] = i
        return m

    def _artikelnummer_from_row(self, row) -> str | None:
        """
        Return Artikelnummer from this row ONLY if the table header actually has 'Artikelnummer'.
        No positional fallback.
        """
        header_map = self._table_header_index_map(row)
        idx = None
        for key in header_map.keys():
            if "artikelnummer" in key:
                idx = header_map[key]
                break

        if idx is None:
            # Explicitly do NOT fallback to td[6]/6th cell.
            self.logger.debug("Artikelnummer column not present in header; skipping Artikelnummer extraction.")
            return None

        cells = row.find_elements(By.XPATH, ".//td")
        if idx >= len(cells):
            return None

        txt = (cells[idx].text or "").strip()
        if not txt:
            try:
                txt = cells[idx].find_element(By.XPATH, ".//*").text.strip()
            except Exception:
                pass
        return txt or None

    def _make_sku(self, raw: str | None, fallback: str) -> str:
        """Normalize to Shopify-friendly, <=64 chars, unique per run."""
        import unicodedata
        base = (raw or "").strip() or fallback
        t = unicodedata.normalize("NFKD", base)
        t = "".join(c for c in t if not unicodedata.combining(c))
        t = t.replace("\\", "-").replace("/", "-").replace(" ", "-").replace(",", ".")
        t = re.sub(r"[^A-Za-z0-9._-]+", "-", t)
        t = re.sub(r"-{2,}", "-", t).strip("-").upper() or "SKU"
        if len(t) > 64:
            t = t[:64].rstrip("-")
        sku = t
        n = 1
        while sku in self._sku_seen:
            suffix = f"-{n}"
            sku = (t[: (64 - len(suffix))].rstrip("-")) + suffix
            n += 1
        self._sku_seen.add(sku)
        return sku

    # ----------------------------- Start scraping -----------------------------
    def start_scraping(self, max_products=2):
        """
        Start catalog scraping process.
        Supports multiple catalogs with multiple filters per catalog.
        """
        try:
            self.is_running = True
            
            # Determine if we're doing multi-catalog or single catalog
            if self.catalog_list:
                self.logger.info(f"Starting MULTI-CATALOG scraping: {len(self.catalog_list)} catalogs")
                return self._scrape_multiple_catalogs(max_products)
            else:
                # Fallback to single catalog (backward compatibility)
                self.logger.info(f"Starting single catalog scraping")
                return self._scrape_single_catalog(max_products)
                
        except Exception as e:
            self.logger.error(f"Catalog scraping failed: {e}")
            if self.progress_callback:
                self.progress_callback(f"Catalog scraping failed: {e}", stop_progress=True)
            return []
        finally:
            self.browser_manager.quit()
    
    def _scrape_multiple_catalogs(self, max_products_per_filter):
        """Scrape multiple catalogs with multiple filters - FIXED VERSION"""
        
        # Setup browser ONCE at the start
        if not self.browser_manager.setup_driver():
            raise Exception("Failed to setup browser")
        
        all_products = []
        
        try:
            for catalog_idx, catalog in enumerate(self.catalog_list, 1):
                if not self.is_running:
                    break
                
                catalog_url = catalog['url']
                stichworts = catalog.get('stichworts', [])
                
                self.logger.info(f"=" * 80)
                self.logger.info(f"CATALOG {catalog_idx}/{len(self.catalog_list)}: {catalog_url}")
                self.logger.info(f"Filters to apply: {len(stichworts)}")
                
                if self.progress_callback:
                    self.progress_callback(
                        f"📂 Catalog {catalog_idx}/{len(self.catalog_list)}: Processing {len(stichworts)} filter(s)..."
                    )
                
                # If no filters specified, scrape without filter
                if not stichworts:
                    products = self._scrape_catalog_with_filter(
                        catalog_url, 
                        filter_text="", 
                        max_products=max_products_per_filter,
                        catalog_idx=catalog_idx,
                        filter_idx=0,
                        total_filters=1
                    )
                    all_products.extend(products)
                else:
                    # Apply each filter and scrape
                    for filter_idx, stichwort in enumerate(stichworts, 1):
                        if not self.is_running:
                            break
                        
                        self.logger.info(f"--- Filter {filter_idx}/{len(stichworts)}: {stichwort} ---")
                        
                        products = self._scrape_catalog_with_filter(
                            catalog_url,
                            filter_text=stichwort,
                            max_products=max_products_per_filter,
                            catalog_idx=catalog_idx,
                            filter_idx=filter_idx,
                            total_filters=len(stichworts)
                        )
                        
                        all_products.extend(products)
                        
                        self.logger.info(f"Filter '{stichwort}' complete: {len(products)} products")
            
            self.logger.info(f"=" * 80)
            self.logger.info(f"MULTI-CATALOG SCRAPING COMPLETE")
            self.logger.info(f"Total products scraped: {len(all_products)}")
            
            if self.progress_callback:
                self.progress_callback(
                    f"✅ Multi-catalog scraping completed! Total: {len(all_products)} products",
                    stop_progress=True
                )
            
            return all_products
        
        finally:
            # Browser will be quit in start_scraping's finally block
            pass




    def _scrape_catalog_with_filter(self, catalog_url, filter_text, max_products, catalog_idx=1, filter_idx=1, total_filters=1):
        """Scrape a single catalog URL with a specific filter."""
        
        try:
            # SET THE CURRENT FILTER (CRITICAL!)
            self._current_filter = filter_text  # ADD THIS LINE!
            
            if self.progress_callback:
                self.progress_callback(
                    f"📋 Catalog {catalog_idx} | Filter {filter_idx}/{total_filters}: '{filter_text or 'No filter'}'"
                )
            
            # Use EXISTING browser session
            driver = self.browser_manager.get_driver()
            
            # Navigate to catalog URL
            self.logger.info(f"Navigating to: {catalog_url}")
            driver.get(catalog_url)
            time.sleep(5)
            
            # Apply filter if specified
            if filter_text:
                self.logger.info(f"Applying filter: {filter_text}")
                try:
                    self._apply_filter_on_listing(filter_text)
                    time.sleep(2)
                    self.browser_manager.take_screenshot(f"catalog{catalog_idx}_filter{filter_idx}_applied.png")
                except Exception as e:
                    self.logger.warning(f"Could not apply filter '{filter_text}': {e}")
                    self.browser_manager.take_screenshot(f"catalog{catalog_idx}_filter{filter_idx}_failed.png")
            
            self.browser_manager.take_screenshot(f"catalog{catalog_idx}_filter{filter_idx}_ready.png")
            
            # Save the filter in resume state
            self._save_resume_state(
                phase="catalog",
                catalog_url=catalog_url,
                applied_filter=filter_text
            )
            
            # Extract products
            self.logger.info(f"Starting product extraction for filter: {filter_text}")
            products = self.extract_products_from_cards(
                max_products,
                start_card_index=0
            )
            
            self.logger.info(f"Extracted {len(products)} products for filter: {filter_text}")
            
            # Tag products with filter info
            for product in products:
                product['catalog_url'] = catalog_url
                product['applied_filter'] = filter_text
                product['catalog_index'] = catalog_idx
                product['filter_index'] = filter_idx
            
            return products
            
        except Exception as e:
            self.logger.error(f"Failed to scrape catalog with filter '{filter_text}': {e}")
            return []




    def _scrape_single_catalog(self, max_products):
        """Scrape single catalog (backward compatibility)"""
        
        if not self.browser_manager.setup_driver():
            raise Exception("Failed to setup browser")
        
        driver = self.browser_manager.get_driver()
        
        if self.progress_callback:
            self.progress_callback("Navigating to Wilo catalog page...")
        
        self.logger.info("Navigating to Wilo catalog page...")
        
        # Only use self.filter_text in SINGLE catalog mode (backward compatibility)
        if hasattr(self, "filter_text") and self.filter_text:
            self.logger.info(f"Catalog listing filter text: '{self.filter_text}'")
        
        driver.get(self.current_catalog_url)
        time.sleep(5)
        
        # Apply filter ONLY if self.filter_text is set (backward compatibility)
        if hasattr(self, "filter_text") and self.filter_text:
            self._current_filter = self.filter_text  # ADD THIS LINE
            if self.progress_callback:
                self.progress_callback(f"Applying filter: {self.filter_text} ...")
            try:
                self._apply_filter_on_listing(self.filter_text)
                self.browser_manager.take_screenshot("catalog_filter_applied.png")
            except Exception as e:
                self.logger.warning(f"Could not apply filter '{self.filter_text}': {e}")
                self.browser_manager.take_screenshot("catalog_filter_failed.png")
        time.sleep(2)
        self.browser_manager.take_screenshot("catalog_initial_page.png")
        
        if self.progress_callback:
            self.progress_callback("Finding product cards...")
        
        all_products = self.extract_products_from_cards(max_products, start_card_index=0)
        
        if self.progress_callback:
            self.progress_callback(
                f"Catalog scraping completed! Found {len(all_products)} products",
                stop_progress=True
            )
        
        return all_products

    # [Continue with the rest of the file - extract_products_from_cards and all remaining methods stay the same as in your document]



    # ----------------------------- Cards -> products -----------------------------
    def extract_products_from_cards(self, max_products, start_card_index=0):
        """
        Extract products from card elements.
        If max_products is None or <= 0, keep processing sequential cards until no more are found.
        """
        try:
            driver = self.browser_manager.get_driver()
            wait = WebDriverWait(driver, 15)

            time.sleep(5)

            card_selectors = [
                "//div[contains(@class, 'card cl-overview h-100 rebrush')]",
                "//div[contains(@class, 'card') and contains(@class, 'cl-overview')]",
            ]

            all_products = []
            i = int(start_card_index)
            processed = 0
            unlimited = (max_products is None) or (int(max_products) <= 0)
            
            # Track consecutive failures to detect when we're out of cards
            consecutive_failures = 0
            max_consecutive_failures = 3

            while True:
                self.check_pause()
                if not self.is_running:
                    break
                if (not unlimited) and (processed >= int(max_products)):
                    break

                total_needed = "∞" if unlimited else str(int(max_products))
                if self.progress_callback:
                    self.progress_callback(f"Processing product card {i+1}/{total_needed}")

                try:
                    self.logger.info(f"=== PROCESSING CARD {i+1} ===")

                    # Enhanced card finding with better debugging
                    cards = []
                    current_url = driver.current_url
                    self.logger.info(f"🌐 Current URL: {current_url}")

                    # Verify we're on the catalog page
                    if not ("katalog" in current_url.lower() and "industrie/heizung" in current_url.lower()):
                        self.logger.warning(f"⚠️  Not on catalog page, navigating...")
                        driver.get(self.current_catalog_url)
                        time.sleep(5)
                        # Re-apply filter if configured
                        filter_to_apply = self._get_current_filter()
                        if filter_to_apply:
                            try:
                                self._apply_filter_on_listing(filter_to_apply)
                            except Exception as e:
                                self.logger.warning(f"Re-apply filter failed: {e}")
                        self.browser_manager.take_screenshot(f"catalog_navigation_fix_card_{i}.png")

                    # Try to find cards with enhanced error handling
                    for selector_idx, selector in enumerate(card_selectors):
                        try:
                            self.logger.info(f"🔍 Trying selector {selector_idx + 1}: {selector}")
                            found_cards = wait.until(EC.presence_of_all_elements_located((By.XPATH, selector)))
                            if found_cards:
                                cards = found_cards
                                self.logger.info(f"✅ Found {len(cards)} cards with selector {selector_idx + 1}")

                                # Verify we have enough cards
                                if len(cards) > i:
                                    self.logger.info(f"✅ Card {i+1} is available in the list")
                                    break
                                else:
                                    self.logger.warning(f"⚠️  Only {len(cards)} cards found, but need card {i+1}")

                        except TimeoutException:
                            self.logger.warning(f"⏰ Timeout with selector {selector_idx + 1}")
                            continue
                        except Exception as e:
                            self.logger.error(f"❌ Error with selector {selector_idx + 1}: {e}")
                            continue

                    # CRITICAL CHECK: If no cards found at all
                    if not cards:
                        self.logger.error(f"❌ No cards found with any selector")
                        self.browser_manager.take_screenshot(f"no_cards_found_card_{i}.png")
                        consecutive_failures += 1
                        
                        if consecutive_failures >= max_consecutive_failures:
                            self.logger.warning(f"⚠️  No cards found after {consecutive_failures} attempts. Ending scraping.")
                            break
                        
                        # Try scrolling and refreshing
                        try:
                            self.logger.info("📜 Trying to scroll and refresh...")
                            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                            time.sleep(3)
                            driver.execute_script("window.scrollTo(0, 0);")
                            time.sleep(2)
                        except Exception as scroll_e:
                            self.logger.warning(f"Scroll attempt failed: {scroll_e}")
                        
                        continue

                    # CRITICAL CHECK: If we don't have enough cards
                    if len(cards) <= i:
                        self.logger.warning(f"❌ Card {i+1} not available (found {len(cards)} total cards)")
                        self.browser_manager.take_screenshot(f"insufficient_cards_card_{i}.png")

                        # Try scrolling down to load more cards
                        try:
                            self.logger.info("📜 Trying to scroll down to load more cards...")
                            driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
                            time.sleep(3)
                            driver.execute_script("window.scrollTo(0, 0);")
                            time.sleep(2)

                            # Try finding cards again after scroll
                            for selector in card_selectors:
                                try:
                                    refreshed_cards = driver.find_elements(By.XPATH, selector)
                                    if len(refreshed_cards) > i:
                                        cards = refreshed_cards
                                        self.logger.info(f"✅ After scrolling, found {len(cards)} cards")
                                        break
                                except Exception:
                                    continue
                        except Exception as scroll_e:
                            self.logger.warning(f"Scroll attempt failed: {scroll_e}")

                        if len(cards) <= i:
                            # Unlimited mode: if we can't load more cards, we're done
                            if unlimited:
                                self.logger.info(f"✅ No more cards can be loaded; finishing unlimited run after {processed} products.")
                            else:
                                self.logger.warning(f"⚠️  Could not find card {i+1}, stopping.")
                            break

                    # We have a valid card at position i
                    card = cards[i]
                    self.logger.info(f"🎯 Selected card {i+1} for processing")
                    
                    # Reset failure counter since we found a card
                    consecutive_failures = 0
                    
                    # Save checkpoint
                    self._save_resume_state(phase="card", card_index=i)

                    # Extract card data
                    card_data = self.extract_card_data_safe(card, i)

                    if card_data:
                        # Click and extract details
                        try:
                            product_detail = self.get_product_details_safe(card, card_data, i)
                        except WebDriverException as e:
                            if self._is_fatal_driver_error(e):
                                self.logger.error("💥 Tab crashed while processing card; recovering...")
                                self._save_resume_state(phase="card", card_index=i)
                                self._hard_driver_recover()
                                # Get fresh driver and continue loop to retry the same i
                                driver = self.browser_manager.get_driver()
                                continue
                            else:
                                raise

                        if product_detail:
                            # product_detail can be a single dict or a list of variant dicts
                            if isinstance(product_detail, list):
                                for pd in product_detail:
                                    all_products.append(pd)
                                    if self.products_callback:
                                        self.products_callback(pd)
                                    self.logger.info(f"✅ Successfully extracted variant: {pd['name']}")
                            else:
                                all_products.append(product_detail)
                                if self.products_callback:
                                    self.products_callback(product_detail)
                                self.logger.info(f"✅ Successfully extracted: {product_detail['name']}")
                        else:
                            self.logger.warning(f"❌ Failed to get details for card {i+1}")
                    else:
                        self.logger.warning(f"❌ Failed to extract card data for card {i+1}")

                    processed += 1
                    i += 1

                    # Add extra wait between cards to ensure proper navigation
                    if unlimited or (processed < int(max_products)):
                        self.logger.info(f"⏳ Waiting before processing next card...")
                        time.sleep(3)

                except Exception as e:
                    self.logger.error(f"❌ Error processing card {i+1}: {e}")
                    consecutive_failures += 1
                    
                    if consecutive_failures >= max_consecutive_failures:
                        self.logger.error(f"❌ Too many consecutive failures ({consecutive_failures}). Stopping scraping.")
                        break
                    
                    # Try to return to catalog page before continuing
                    try:
                        driver.get(self.current_catalog_url)
                        time.sleep(5)
                        # Re-apply filter if needed
                        filter_to_apply = self._get_current_filter()
                        if filter_to_apply:
                            try:
                                self._apply_filter_on_listing(filter_to_apply)
                            except Exception as e2:
                                self.logger.warning(f"Re-apply filter failed after error: {e2}")
                        self.logger.info("🔄 Returned to catalog page after error")
                    except Exception as nav_e:
                        self.logger.error(f"❌ Failed to return to catalog after error: {nav_e}")
                    
                    # Move to next hypothetical card to avoid infinite loop
                    i += 1
                    continue

            # --- Ensure variants are returned in deterministic order ---
            try:
                all_products.sort(key=lambda p: (p.get('card_index', 0), p.get('variant_index', 0)))
            except Exception:
                pass

            self.logger.info(f"=== EXTRACTION COMPLETE ===")
            self.logger.info(f"Successfully processed {len(all_products)} items (including variants) from {processed} cards")

            return all_products

        except Exception as e:
            self.logger.error(f"Failed to extract products from cards: {e}")
            return []



    # ----------------------------- Card helpers -----------------------------
    def extract_card_data_safe(self, card, index):
        """Extract basic data from card"""
        try:
            product_name = f"Product {index + 1}"

            image_url = ""
            try:
                img_element = card.find_element(By.XPATH, ".//img")
                img_src = img_element.get_attribute('src')
                if img_src:
                    if img_src.startswith('//'):
                        image_url = f"https:{img_src}"
                    elif img_src.startswith('/'):
                        image_url = f"https://wilo.com{img_src}"
                    else:
                        image_url = img_src
            except Exception:
                self.logger.debug(f"Could not find image in card {index+1}")

            product_link = ""
            link_selectors = [
                ".//a[@class='stretched-link']",
                ".//a[contains(@class, 'stretched')]",
                ".//a[@href]",
            ]

            for selector in link_selectors:
                try:
                    link_element = card.find_element(By.XPATH, selector)
                    href = link_element.get_attribute('href')
                    if href:
                        if href.startswith('/'):
                            product_link = f"https://wilo.com{href}"
                        else:
                            product_link = href
                        break
                except Exception:
                    continue

            card_data = {
                'name': product_name,
                'card_image_url': image_url,
                'product_link': product_link,
                'card_index': index,
                'applied_filter': self._get_current_filter()
            }

            self.logger.info(f"Extracted card data for position {index+1}")
            return card_data

        except Exception as e:
            self.logger.error(f"Failed to extract card data: {e}")
            return {
                'name': f"Product {index + 1}",
                'card_image_url': '',
                'product_link': '',
                'card_index': index,
            }

    # ----------------------------- Page/variant extraction -----------------------------
    def get_product_details_safe(self, card, card_data, index):
        """Click on card and extract product details (per-variant)"""
        try:
            driver = self.browser_manager.get_driver()

            # Store the catalog URL to navigate back to later
            catalog_url = driver.current_url
            self.logger.info(f"Stored catalog URL: {catalog_url}")

            # Try clicking via link first
            clicked = False
            if card_data.get('product_link'):
                try:
                    link_element = card.find_element(By.XPATH, ".//a[@class='stretched-link']")
                    driver.execute_script("arguments[0].click();", link_element)
                    self.logger.info(f"Clicked via link for card {index+1}")
                    clicked = True
                except Exception as e:
                    self.logger.warning(f"Link click failed: {e}")

            # If link click failed, try clicking the card itself
            if not clicked:
                try:
                    driver.execute_script("arguments[0].click();", card)
                    self.logger.info(f"Clicked directly on card {index+1}")
                    clicked = True
                except Exception as e:
                    self.logger.error(f"Direct card click failed: {e}")

            if not clicked:
                self.logger.error(f"Could not click card {index+1}")
                return None

            time.sleep(5)
            self.browser_manager.take_screenshot(f"catalog_product_{index}_page.png")

            # Extract details (returns a list of variants or one product dict)
            product_details = self.extract_product_page_details(card_data)

            # Navigate back to catalog page with multiple fallback methods
            self.logger.info(f"🔄 Starting navigation back to catalog page for next product...")

            navigation_success = False
            max_attempts = 3

            for attempt in range(max_attempts):
                self.logger.info(f"📍 Navigation attempt {attempt + 1}/{max_attempts}")

                try:
                    # Method 1: Direct navigation to original catalog URL (most reliable)
                    self.logger.info("🌐 Using direct navigation to original catalog URL...")
                    driver.get(self.current_catalog_url)
                    time.sleep(5)  # Give more time for page to load

                    # Re-apply filter if configured
                    if hasattr(self, "filter_text") and self.filter_text:
                        try:
                            self._apply_filter_on_listing(self.filter_text)
                        except Exception as e:
                            self.logger.warning(f"Re-apply filter failed during back nav: {e}")

                    # Verify we're on the catalog page by checking URL and page elements
                    current_url = driver.current_url
                    self.logger.info(f"📍 Current URL after navigation: {current_url}")

                    # Check if we're on the catalog page
                    if "katalog" in current_url.lower() and "industrie/heizung" in current_url.lower():
                        # Double-check by looking for product cards
                        try:
                            wait = WebDriverWait(driver, 10)
                            cards = wait.until(EC.presence_of_all_elements_located(
                                (By.XPATH, "//div[contains(@class, 'card cl-overview h-100 rebrush')]")
                            ))
                            if len(cards) >= 1:
                                self.logger.info(f"✅ Successfully returned to catalog page via direct navigation")
                                self.logger.info(f"📊 Found {len(cards)} product cards on catalog page")
                                navigation_success = True
                                break
                            else:
                                self.logger.warning(f"⚠️  Found only {len(cards)} cards after nav")
                        except Exception as e:
                            self.logger.warning(f"❌ Could not find product cards: {e}")
                    else:
                        self.logger.warning(f"❌ URL doesn't look like catalog page: {current_url}")

                except Exception as e:
                    self.logger.error(f"❌ Direct navigation attempt {attempt + 1} failed: {e}")

                if not navigation_success and attempt < max_attempts - 1:
                    self.logger.info("⏳ Waiting before next attempt...")
                    time.sleep(3)

            if navigation_success:
                self.browser_manager.take_screenshot(f"catalog_back_navigation_{index}_success.png")
                self.logger.info(f"🎉 Navigation back to catalog completed successfully!")
            else:
                self.logger.error("❌ All navigation attempts failed!")
                self.browser_manager.take_screenshot(f"catalog_back_navigation_{index}_failed.png")

                # As a last resort, try to refresh the page
                try:
                    self.logger.info("🔄 Last resort: Refreshing catalog page...")
                    driver.refresh()
                    time.sleep(5)
                except Exception as e:
                    self.logger.error(f"❌ Even refresh failed: {e}")

            return product_details

        except Exception as e:
            self.logger.error(f"Failed to get product details: {e}")
            # Try to navigate back even if extraction failed
            try:
                self.logger.info("🔄 Attempting navigation back after error...")
                driver = self.browser_manager.get_driver()
                driver.get(self.current_catalog_url)
                time.sleep(5)
                # Re-apply filter if configured
                if hasattr(self, "filter_text") and self.filter_text:
                    try:
                        self._apply_filter_on_listing(self.filter_text)
                    except Exception as e2:
                        self.logger.warning(f"Re-apply filter failed after exception: {e2}")
                self.logger.info("✅ Navigated back to catalog after error")
            except Exception as nav_e:
                self.logger.error(f"❌ Failed to navigate back after error: {nav_e}")
            return None

    # ----------------------------- Family/H1 helpers -----------------------------
    def _normalize(self, s: str) -> str:
        import unicodedata
        return unicodedata.normalize("NFKD", (s or "")).strip().lower()

    def _tokenize_model(self, s: str):
        s = self._normalize(s)
        s = re.sub(r"[^a-z0-9]+", " ", s)
        toks = [t for t in s.split() if len(t) >= 2 and t not in {"wilo"}]
        return toks

    def _is_same_family_h1(self, expected_h1: str, got_h1: str) -> bool:
        """
        Accept variant pages that share core model tokens with the expected product H1.
        Example: 'Wilo-Atmos TERA-SCH' ~ 'atmos tera-sch125/200-30/2'
        """
        try:
            etoks = self._tokenize_model(expected_h1)
            gtoks = set(self._tokenize_model(got_h1))
            if not etoks or not gtoks:
                return True
            # Prefer matching last tokens (more specific model parts)
            if etoks[-1] in gtoks:
                return True
            if len(etoks) >= 2 and etoks[-2] in gtoks:
                return True
            # Otherwise accept if there's any overlap
            if len(set(etoks) & gtoks) >= 1:
                return True
            return False
        except Exception:
            # If unsure, don't block
            return True



    def _process_single_variant(self, idx, version_rows, total_rows, card_data,
                                base_product_url, product_h1, real_product_name,
                                media_items, short_description, advantages, long_description,
                                variant_products, failed_extractions):
        """Process a single variant with proper error handling"""
        
        max_retries = 3
        
        for attempt in range(max_retries):
            try:
                # Ensure driver is alive
                self._ensure_driver_alive(f"variant {idx+1}")
                driver = self.browser_manager.get_driver()
                
                # Save checkpoint
                self._save_resume_state(
                    phase="variant",
                    card_index=int(card_data['card_index']),
                    variant_index=idx,
                    base_product_url=base_product_url,
                    product_h1=product_h1,
                    applied_filter=card_data.get('applied_filter', '') or self._current_filter
                )
                
                # Ensure on correct page
                self._ensure_on_product_page(base_product_url, product_h1)
                self._open_any_tab_that_reveals_versions()
                self._wait_for_versions_table()
                
                # Re-collect rows (in case page refreshed)
                rows = self._collect_all_rows_by_scrolling()
                
                if idx >= len(rows):
                    self.logger.warning(f"Row {idx+1} out of range after refresh ({len(rows)} rows)")
                    return False
                
                row = rows[idx]
                
                # Extract variant data
                variant_data = self._extract_variant_from_row(
                    row, idx, product_h1, card_data
                )
                
                if not variant_data:
                    return False
                
                # Check if already scraped
                if variant_data['skip_already_scraped']:
                    return True
                
                # Click and extract details
                success = self._click_and_extract_variant(
                    row, idx, variant_data, base_product_url, product_h1,
                    real_product_name, media_items, short_description,
                    advantages, long_description, card_data,
                    variant_products
                )
                
                if success:
                    return True
                    
            except WebDriverException as e:
                if self._is_fatal_driver_error(e):
                    self.logger.error(f"💥 Fatal driver error on variant {idx+1}, attempt {attempt+1}")
                    if attempt < max_retries - 1:
                        self._restart_driver_with_context()
                        continue
                raise
                
            except Exception as e:
                self.logger.error(f"❌ Variant {idx+1} attempt {attempt+1} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2)
                    continue
                else:
                    failed_extractions.append({'index': idx + 1, 'error': str(e)})
                    return False
        
        return False





    def _handle_single_product(self, driver, card_data, real_product_name, product_h1,
                               media_items, short_description, advantages, long_description):
        """Handle products with no variants"""
        table_data = self._extract_technical_tables_from_current_page()
        base_desc = self.build_full_description(
            short_description, advantages, long_description, table_data, real_product_name
        )
        
        product = {
            'id': f"catalog_{card_data['card_index']+1}_{int(time.time())}",
            'name': real_product_name,
            'full_description': base_desc,
            # ... other fields
        }
        
        return product


    def _extract_variant_from_row(self, row, idx, product_h1, card_data):
        """Extract variant info from table row"""
        # Extract version title, article number, href
        # Check if already in DB
        # Return dict with variant data
        pass
    
    def _click_and_extract_variant(self, row, idx, variant_data, base_product_url, 
                                   product_h1, real_product_name, media_items,
                                   short_description, advantages, long_description,
                                   card_data, variant_products):
        """Click row and extract variant details"""
        # Click row
        # Extract tables and weight
        # Build variant product dict
        # Save to DB
        # Return to versions tab
        pass
    
    def _log_extraction_statistics(self, total, success, failed):
        """Log final statistics"""
        self.logger.info("="*70)
        self.logger.info("VARIANT EXTRACTION COMPLETE:")
        self.logger.info(f"  Total variants: {total}")
        self.logger.info(f"  Successfully extracted: {success}")
        self.logger.info(f"  Failed: {len(failed)}")
        success_rate = (success / total * 100) if total > 0 else 0
        self.logger.info(f"  Success rate: {success_rate:.1f}%")
        self.logger.info("="*70)

    # ----------------------------- Product page details -----------------------------
    def extract_product_page_details(self, card_data):
        """Extract variants with OPTIMIZED row collection"""
        try:
            self._ensure_driver_alive("product page extraction")
            driver = self.browser_manager.get_driver()
            
            # CRITICAL: Clear row cache for new product
            self._clear_row_cache()

            # Extract H1 and base content
            try:
                h1_element = driver.find_element(By.XPATH, "//h1[@class='m-0']")
                real_product_name = h1_element.text.strip()
                self.logger.info(f"Extracted real name from H1: {real_product_name}")
            except Exception:
                real_product_name = f"Wilo Product {card_data.get('card_index', 0) + 1}"
            
            product_h1 = real_product_name
            
            # Extract media and descriptions
            media_items = self.extract_all_media()
            short_description = self.extract_short_description(real_product_name)
            advantages = self.extract_advantages()
            long_description = self.extract_long_description(real_product_name)
            
            base_product_url = driver.current_url
            
            # Collect ALL rows ONCE (will be cached)
            self.logger.info("🔍 Opening Produktauswahl and collecting ALL variant rows...")
            version_rows = self._open_produktauswahl_and_collect_rows()
            
            if not version_rows:
                self.logger.warning("No version rows found, treating as single product")
                return self._handle_single_product(
                    driver, card_data, real_product_name, product_h1,
                    media_items, short_description, advantages, long_description
                )
            
            # Process variants
            variant_products = []
            total_rows = len(version_rows)
            successfully_extracted = 0
            failed_extractions = []
            
            self.logger.info(f"📊 Starting variant extraction: {total_rows} total variants")
            
            # Resume support
            start_row = 0
            if (self._resume_state.get("phase") == "variant" and 
                self._resume_state.get("product_h1") == product_h1 and
                int(self._resume_state.get("card_index", -1)) == int(card_data['card_index'])):
                start_row = int(self._resume_state.get("variant_index", 0))
                self.logger.info(f"▶️  Resuming from variant row {start_row + 1}")
            
            for idx in range(start_row, total_rows):
                # Pause check
                self.check_pause()
                if not self.is_running:
                    break
                
                # Proactive stability check
                self._check_and_restart_if_needed()
                
                # Ensure driver alive
                self._ensure_driver_alive(f"variant {idx+1}")
                
                # Process variant with cached rows
                success = self._process_single_variant_optimized(
                    idx, total_rows, card_data,
                    base_product_url, product_h1, real_product_name,
                    media_items, short_description, advantages, long_description,
                    variant_products, failed_extractions
                )
                
                if success:
                    successfully_extracted += 1
                    self._variants_processed_since_restart += 1
            
            # Log statistics
            self._log_extraction_statistics(total_rows, successfully_extracted, failed_extractions)
            
            # Clear cache after product complete
            self._clear_row_cache()
            
            return variant_products
            
        except Exception as e:
            self.logger.error(f"Failed to extract product details: {e}")
            self._clear_row_cache()
            return None

    # ----------------------------- URL helpers -----------------------------
    def _canonical_url(self, url: str) -> str:
        """
        Return a canonical form of a Wilo URL:
        - ensure scheme/host when given a path
        - strip query string and fragment
        """
        if not url:
            return url
        u = url.strip()
        if u.startswith("//"):
            u = "https:" + u
        elif u.startswith("/"):
            u = "https://wilo.com" + u
        parsed = urlparse(u)
        # Normalize host casing; strip query + fragment
        canon = parsed._replace(query="", fragment="")
        # In rare cases wilo.de vs wilo.com may appear; keep whichever is present.
        # Lowercase scheme/host for consistency
        scheme = (canon.scheme or "https").lower()
        netloc = (canon.netloc or "wilo.com").lower()
        canon = canon._replace(scheme=scheme, netloc=netloc)
        return urlunparse(canon)

    # ----------------------------- Listing Filter -----------------------------
    def _apply_filter_on_listing(self, filter_text: str, attempts: int = 2):
        """
        Expand filters if needed and click the checkbox whose label span contains the given text.
        Ex: 'Wasserversorgungspumpe'
        """
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 12)

        # Try to reveal hidden options if "Mehr anzeigen ..." exists
        try:
            for _ in range(2):
                more_btns = driver.find_elements(
                    By.XPATH, "//button[contains(@class,'cl-button-filter') and contains(., 'Mehr anzeigen')]"
                )
                if not more_btns:
                    break
                for btn in more_btns:
                    try:
                        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                        time.sleep(0.2)
                        driver.execute_script("arguments[0].click();", btn)
                        time.sleep(0.6)
                    except Exception:
                        pass
        except Exception:
            pass

        # Find the label span that contains the text
        xpath = (
            "//div[contains(@class,'custom-control') and contains(@class,'custom-checkbox')]"
            "[.//label//span[normalize-space() and contains(translate(.,"
            "'ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ','abcdefghijklmnopqrstuvwxyzäöü'),"
            f"'{filter_text.lower()}')]]"
            "//label"
        )

        label = wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        # The <input> is a sibling, we'll prefer clicking the <label> to toggle.
        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", label)
        time.sleep(0.2)

        # Ensure not disabled
        try:
            input_el = label.find_element(By.XPATH, "./preceding-sibling::input")
            if input_el.get_attribute("disabled"):
                raise Exception("Filter checkbox is disabled")
        except Exception:
            # If locating the input fails, still try clicking label
            pass

        try:
            driver.execute_script("arguments[0].click();", label)
            time.sleep(1.2)
        except Exception as e:
            raise Exception(f"Clicking filter label failed: {e}")

        # Optional: wait until cards refresh (best effort)
        time.sleep(1.5)

    # ----------------------------- Produktauswahl helpers -----------------------------
    def _open_produktauswahl_tab(self):
        """Click the tab that reveals the versions list (robust)."""
        self._open_any_tab_that_reveals_versions()


    def _wait_for_versions_table(self):
        """
        Wait for versions table and LOAD ALL ROWS (handle pagination).
        """
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 15)

        # Wait for tbody to appear
        tbody_candidates = (
            "//th[contains(translate(normalize-space(.),"
            " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'produktbezeichnung')]"
            "/ancestor::table[1]//tbody | "
            "//table[contains(@class,'cl-table-collapse')]//tbody | "
            "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//tbody"
        )

        wait.until(EC.presence_of_element_located((By.XPATH, tbody_candidates)))

        # Ensure at least one row exists
        row_xpath = "(" + tbody_candidates + ")//tr[.//td[1]//a[@href]]"
        WebDriverWait(driver, 8).until(EC.presence_of_all_elements_located((By.XPATH, row_xpath)))

        # CRITICAL: Load ALL rows by clicking "Load More" buttons
        max_load_attempts = 10
        for attempt in range(max_load_attempts):
            try:
                # Look for "Load More" / "Mehr laden" / "Weitere laden" buttons
                load_more_buttons = driver.find_elements(
                    By.XPATH,
                    "//button[contains(translate(normalize-space(.),"
                    " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'mehr laden') or "
                    "contains(translate(normalize-space(.),"
                    " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'weitere laden') or "
                    "contains(translate(normalize-space(.),"
                    " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'load more')]"
                )
                
                if not load_more_buttons:
                    self.logger.debug(f"No 'Load More' button found (attempt {attempt + 1})")
                    break
                
                # Click the button
                for btn in load_more_buttons:
                    try:
                        if btn.is_displayed() and btn.is_enabled():
                            self.logger.info(f"🔽 Clicking 'Load More' button (attempt {attempt + 1})")
                            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", btn)
                            time.sleep(0.5)
                            driver.execute_script("arguments[0].click();", btn)
                            time.sleep(2)  # Wait for new rows to load
                            break
                    except Exception as e:
                        self.logger.debug(f"Could not click load more button: {e}")
                        
            except Exception as e:
                self.logger.debug(f"Load more attempt {attempt + 1} failed: {e}")
                break
        
        # Small scroll to force rendering
        try:
            driver.execute_script("window.scrollBy(0, 300);")
            time.sleep(0.5)
        except Exception:
            pass





    def _open_any_tab_that_reveals_versions(self):
        """
        Click the tab that reveals the versions table (tbody with first-cell links).
        1) Try likely labels (Produktauswahl / Varianten / Typenübersicht / …)
        2) If not found, click every .nav-link until a versions tbody appears.
        """
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 12)

        def _has_rows():
            return len(self._collect_version_rows()) > 0

        likely_texts = [
            "produktauswahl", "varianten", "typenübersicht",
            "produktprogramm", "produktpalette", "ausführungen",
            "produktliste", "produktübersicht", "produkt­auswahl",
        ]

        # 1) try a direct text match
        for label in likely_texts:
            try:
                sel = ("//a[contains(@class,'nav-link') and "
                    "contains(translate(normalize-space(.),"
                    " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'),"
                    f" '{label}')]")
                el = wait.until(EC.element_to_be_clickable((By.XPATH, sel)))
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", el)
                time.sleep(0.15)
                driver.execute_script("arguments[0].click();", el)
                self._wait_for_versions_table()
                if _has_rows():
                    self.logger.info(f"Versions tab opened by label: {label}")
                    return
            except Exception:
                continue

        # 2) brute-force: click each nav link until rows show up
        try:
            nav_links = driver.find_elements(By.XPATH, "//a[contains(@class,'nav-link')]")
            self.logger.info(f"Trying {len(nav_links)} nav links to find versions table...")
            for i, link in enumerate(nav_links, 1):
                try:
                    text = (link.text or "").strip()
                    driver.execute_script("arguments[0].scrollIntoView({block:'center'});", link)
                    time.sleep(0.1)

                    # Add timeout protection for click
                    from selenium.common.exceptions import TimeoutException
                    try:
                        # Try click with explicit wait
                        WebDriverWait(driver, 5).until(EC.element_to_be_clickable(link))
                        driver.execute_script("arguments[0].click();", link)
                    except TimeoutException:
                        self.logger.warning(f"Click timeout for nav link #{i} ('{text}'), trying direct JavaScript click")
                        driver.execute_script("arguments[0].click();", link)
                    
                    # Wait for table to load
                    try:
                        self._wait_for_versions_table()
                    except Exception:
                        pass
                    
                    # Check if we found the versions table
                    if _has_rows():
                        self.logger.info(f"Versions table found after clicking nav link #{i} ('{text}')")
                        return
                        
                except Exception as e:
                    self.logger.debug(f"Nav link #{i} click failed: {e}")
                    
                    # Check if driver died during click
                    try:
                        _ = driver.current_url
                    except Exception as driver_error:
                        self.logger.error(f"Driver died during nav link click: {driver_error}")
                        raise WebDriverException(f"Driver connection lost: {driver_error}")
                    
                    continue
                    
        except Exception as e:
            self.logger.warning(f"Brute-force nav link search failed: {e}")
            
            # Check if driver is still alive
            try:
                _ = driver.current_url
            except Exception as driver_error:
                self.logger.error(f"Driver connection lost during tab search: {driver_error}")
                raise WebDriverException(f"Driver connection lost: {driver_error}")



    def _wait_for_produktlist_body(self):
        """
        Wait until any plausible versions tbody is present and attached to the DOM.
        Covers multiple DOM variants on wilo.com.
        """
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 20)

        body_candidates = (
            "//div[@id='range_productlist']//tbody | "
            "//section[contains(@class,'productlist')]//tbody | "
            "//div[contains(@class,'productlist')]//tbody | "
            "//div[contains(@class,'range_productlist')]//tbody | "
            "//div[contains(@id,'productlist')]//tbody"
        )
        wait.until(EC.presence_of_element_located((By.XPATH, body_candidates)))

        # and wait until at least one row with first-td link shows up
        row_xpath = "(" + body_candidates + ")//tr[.//td[1]//a[@href] or @role='button']"
        WebDriverWait(driver, 10).until(EC.presence_of_element_located((By.XPATH, row_xpath)))

    def _collect_all_rows_by_scrolling(self):
        """
        Collect ALL variant rows by scrolling - OPTIMIZED with caching.
        Returns: list of row elements
        """
        driver = self.browser_manager.get_driver()
        current_url = driver.current_url
        
        # CHECK CACHE FIRST - avoid re-scrolling!
        if (self._cached_rows and 
            self._cached_rows_product_url and 
            self._cached_rows_product_url in current_url):
            
            # Verify cached rows are still valid
            try:
                # Quick check: are the cached row elements still attached to DOM?
                if len(self._cached_rows) > 0:
                    _ = self._cached_rows[0].is_displayed()  # Will throw if stale
                    
                    self.logger.info(f"✅ Using CACHED rows: {len(self._cached_rows)} rows (no scrolling needed)")
                    return self._cached_rows
            except:
                # Cache is stale, need to re-collect
                self.logger.debug("Cache stale, re-collecting rows...")
        
        # Cache miss or stale - do the full scroll collection
        self.logger.info("📜 Collecting variant rows with scrolling (cache miss)...")
        
        tbody_xpath = (
            "//th[contains(translate(normalize-space(.),"
            " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'produktbezeichnung')]"
            "/ancestor::table[1]//tbody | "
            "//table[contains(@class,'cl-table-collapse')]//tbody | "
            "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//tbody"
        )
        
        try:
            tbody = driver.find_element(By.XPATH, tbody_xpath)
        except Exception as e:
            self.logger.error(f"Could not find tbody: {e}")
            return []
        
        # Find scrollable parent
        scrollable = tbody
        try:
            parent = driver.execute_script("""
                let el = arguments[0];
                while (el) {
                    let style = window.getComputedStyle(el);
                    if (style.overflowY === 'auto' || style.overflowY === 'scroll') {
                        return el;
                    }
                    el = el.parentElement;
                }
                return arguments[0];
            """, tbody)
            if parent:
                scrollable = parent
        except:
            pass
        
        previous_row_count = 0
        no_change_count = 0
        max_no_change = 3
        scroll_attempts = 0
        max_scroll_attempts = 50
        
        while scroll_attempts < max_scroll_attempts:
            # Count current rows
            current_rows = driver.find_elements(
                By.XPATH,
                f"({tbody_xpath})//tr[.//td[1]//a[@href]]"
            )
            current_count = len(current_rows)
            
            self.logger.info(f"📊 Scroll attempt {scroll_attempts + 1}: Found {current_count} rows")
            
            # Check if new rows appeared
            if current_count == previous_row_count:
                no_change_count += 1
                if no_change_count >= max_no_change:
                    self.logger.info(f"✅ No new rows after {max_no_change} attempts, collection complete")
                    break
            else:
                no_change_count = 0
                previous_row_count = current_count
            
            # Scroll strategies
            try:
                # Scroll the container
                driver.execute_script(
                    "arguments[0].scrollTop = arguments[0].scrollHeight;",
                    scrollable
                )
                time.sleep(0.8)  # Reduced from 1s
                
                # Scroll last row into view
                if current_rows:
                    last_row = current_rows[-1]
                    driver.execute_script(
                        "arguments[0].scrollIntoView({behavior: 'smooth', block: 'end'});",
                        last_row
                    )
                    time.sleep(0.8)
                
                # Page scroll
                driver.execute_script("window.scrollBy(0, 500);")
                time.sleep(0.4)
                
            except Exception as e:
                self.logger.warning(f"Scroll error: {e}")
            
            scroll_attempts += 1
        
        # Final collection
        all_rows = driver.find_elements(
            By.XPATH,
            f"({tbody_xpath})//tr[.//td[1]//a[@href]]"
        )
        
        # CACHE THE RESULTS
        self._cached_rows = all_rows
        self._cached_rows_product_url = current_url
        
        self.logger.info("="*70)
        self.logger.info(f"✅ ROW COLLECTION COMPLETE (cached for reuse)")
        self.logger.info(f"   Total rows collected: {len(all_rows)}")
        self.logger.info(f"   Scroll attempts used: {scroll_attempts}")
        self.logger.info("="*70)
        
        return all_rows

    def _clear_row_cache(self):
        """Clear the row cache when moving to a new product"""
        self._cached_rows = []
        self._cached_rows_product_url = None
        self.logger.debug("🗑️  Row cache cleared")



    def _collect_version_rows(self):
        """Wrapper for backward compatibility"""
        return self._collect_all_rows_by_scrolling()



    def _open_produktauswahl_and_collect_rows(self):
        """
        Open Produktauswahl and collect rows ONCE - returns cached rows on subsequent calls.
        Returns: list of row elements
        """
        try:
            driver = self.browser_manager.get_driver()
            current_url = driver.current_url
            
            # If we have valid cache for this product, just ensure tab is open
            if (self._cached_rows and 
                self._cached_rows_product_url and 
                self._cached_rows_product_url in current_url):
                
                try:
                    # Just ensure the tab is visible (no scrolling!)
                    self._open_any_tab_that_reveals_versions()
                    self.logger.info(f"✅ Using cached rows ({len(self._cached_rows)} variants) - no collection needed")
                    return self._cached_rows
                except:
                    pass  # Fall through to re-collect
            
            # No cache or cache invalid - do full collection
            self.logger.info("🔍 Opening Produktauswahl and collecting rows...")
            
            # Open the versions tab
            self._open_any_tab_that_reveals_versions()
            
            # Wait for table (without collecting yet)
            self._wait_for_versions_table_minimal()
            
            # Collect ALL rows WITH SCROLLING (will be cached)
            rows = self._collect_all_rows_by_scrolling()
            
            return rows
            
        except Exception as e:
            self.logger.error(f"Failed to open Produktauswahl: {e}")
            return []


    def _wait_for_versions_table_minimal(self):
        """Wait for versions table to appear - WITHOUT scrolling/loading all rows"""
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 15)
        
        tbody_candidates = (
            "//th[contains(translate(normalize-space(.),"
            " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'produktbezeichnung')]"
            "/ancestor::table[1]//tbody | "
            "//table[contains(@class,'cl-table-collapse')]//tbody | "
            "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//tbody"
        )
        
        # Just wait for tbody to exist
        wait.until(EC.presence_of_element_located((By.XPATH, tbody_candidates)))
        
        # Wait for at least 1 row
        row_xpath = "(" + tbody_candidates + ")//tr[.//td[1]//a[@href]]"
        WebDriverWait(driver, 8).until(EC.presence_of_element_located((By.XPATH, row_xpath)))
        
        # NO SCROLLING HERE - just basic presence check     

    def _extract_technical_tables_from_current_page(self):
        """Extracts technical tables from the current page."""
        driver = self.browser_manager.get_driver()

        table_data = []
        # Preferred containers
        table_containers = driver.find_elements(
            By.XPATH, "//div[contains(@class, 'cl-card-table-simple')]//table[@class='cl-table-simple']"
        )

        if not table_containers:
            # Fallback selectors
            alt_selectors = [
                "//table",
                "//div[contains(@class, 'table')]//table",
                "//div[contains(@class, 'row')]//table",
            ]
            for sel in alt_selectors:
                try:
                    alts = driver.find_elements(By.XPATH, sel)
                    if alts:
                        table_containers = alts[:4]
                        break
                except Exception:
                    pass

        for i, table in enumerate(table_containers):
            try:
                hdr_elems = table.find_elements(By.XPATH, ".//thead//th")
                title = hdr_elems[0].text.strip() if hdr_elems else f"Technical Data Table {i+1}"
                rows = table.find_elements(By.XPATH, ".//tbody//tr")
                kv = {}
                for r in rows:
                    cells = r.find_elements(By.XPATH, ".//td")
                    if len(cells) >= 2:
                        k = (cells[0].text or "").strip()
                        v = (cells[1].text or "").strip()
                        if k and v:
                            kv[k] = v
                if kv:
                    table_data.append({'title': title, 'data': kv})
            except Exception:
                continue

        return table_data

    def _extract_weight_from_bestellinformation(self):
        """
        Click 'Bestellinformation' tab and find weight ('Gewicht' or 'Weight') in the tables below.
        Returns float kg if found, else None.
        """
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 10)

        # Click the tab
        try:
            tab = wait.until(EC.element_to_be_clickable(
                (By.XPATH, "//li[contains(@class,'nav-item')]//a[contains(normalize-space(), 'Bestellinformation')]")
            ))
            driver.execute_script("arguments[0].scrollIntoView({block:'center'});", tab)
            time.sleep(0.2)
            driver.execute_script("arguments[0].click();", tab)
            time.sleep(1.5)
        except Exception as e:
            self.logger.info(f"'Bestellinformation' tab not found/clickable: {e}")
            return None

        # Find tables under this section and look for 'Gewicht'/'Weight'
        try:
            tables = driver.find_elements(By.XPATH, "//table")
            for tbl in tables:
                try:
                    rows = tbl.find_elements(By.XPATH, ".//tr")
                    for r in rows:
                        cells = r.find_elements(By.XPATH, ".//td|.//th")
                        if len(cells) >= 2:
                            key = (cells[0].text or "").strip().lower()
                            val = (cells[1].text or "").strip()
                            if any(w in key for w in ["gewicht", "weight"]):
                                # Parse kg number from val (e.g., "230 kg" or "154,1 kg")
                                v = val.lower().replace("\u202f", " ").replace("&nbsp;", " ")
                                m = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*kg", v)
                                if m:
                                    num = m.group(1).replace(",", ".")
                                    try:
                                        return float(num)
                                    except Exception:
                                        pass
                                # If unit missing, still try number
                                m2 = re.search(r"([0-9]+(?:[.,][0-9]+)?)", val.replace(",", "."))
                                if m2:
                                    try:
                                        return float(m2.group(1))
                                    except Exception:
                                        pass
                except Exception:
                    continue
        except Exception:
            pass
        return None

    # ----------------------------- Page navigation helpers -----------------------------
    def _wait_for_h1_text(self, expected_h1: str):
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 15)  # a touch longer is fine here
        wait.until(EC.presence_of_element_located((By.TAG_NAME, "h1")))

        exp = re.sub(r"[^a-z0-9]+", "", self._normalize(expected_h1))
        # last token (e.g., "TERA-SCH" -> "terasch") helps when "Wilo" is omitted
        last_core = ""
        if expected_h1:
            parts = self._normalize(expected_h1).split()
            if parts:
                last_core = re.sub(r"[^a-z0-9]+", "", parts[-1])

        def _ok(d):
            try:
                got_txt = d.find_element(By.TAG_NAME, "h1").text
            except Exception:
                return False
            got = re.sub(r"[^a-z0-9]+", "", self._normalize(got_txt))
            if not got:
                return False
            # accept if same prefix token, one contains the other, or model core is present
            return (
                got.startswith(exp[:10]) or
                (exp and (exp in got or got in exp)) or
                (last_core and last_core in got)
            )

        wait.until(_ok)


    def _ensure_on_product_page(self, product_url: str, expected_h1: str):
        """
        Make sure we're on the intended product page.
        Restores filter context if needed.
        """
        try:
            # Get fresh driver instance
            driver = self.browser_manager.get_driver()
            
            # Check if we're already on the right page
            try:
                current_url = driver.current_url
                if product_url.split("?")[0] in current_url:
                    # Verify H1
                    try:
                        self._wait_for_h1_text(expected_h1)
                        self.logger.debug(f"Already on correct product page")
                        return
                    except:
                        pass
            except Exception:
                pass
            
            # Navigate to product page
            self.logger.info(f"Navigating to product page: {product_url}")
            driver.get(product_url)
            time.sleep(3)
            self._wait_for_h1_text(expected_h1)
            
        except Exception as e:
            self.logger.error(f"Failed to ensure on product page: {e}")
            # Try one more time
            try:
                driver = self.browser_manager.get_driver()
                driver.get(product_url)
                time.sleep(3)
                self._wait_for_h1_text(expected_h1)
            except Exception as e2:
                self.logger.error(f"Second attempt also failed: {e2}")
                raise


    def _process_single_variant_optimized(self, idx, total_rows, card_data,
                                        base_product_url, product_h1, real_product_name,
                                        media_items, short_description, advantages, long_description,
                                        variant_products, failed_extractions):
        """Process variant using CACHED rows - no re-scrolling"""
        
        max_retries = 3
        
        for attempt in range(max_retries):
            try:
                driver = self.browser_manager.get_driver()
                
                # Save checkpoint
                self._save_resume_state(
                    phase="variant",
                    card_index=int(card_data['card_index']),
                    variant_index=idx,
                    base_product_url=base_product_url,
                    product_h1=product_h1,
                    applied_filter=card_data.get('applied_filter', '') or self._current_filter
                )
                
                # Ensure on correct page
                self._ensure_on_product_page(base_product_url, product_h1)
                
                # Open tab (will use cache, no scrolling)
                self._open_any_tab_that_reveals_versions()
                
                # Get rows from cache (NO scrolling!)
                rows = self._cached_rows
                
                if not rows or idx >= len(rows):
                    self.logger.warning(f"Row {idx+1} not in cache, re-collecting...")
                    self._clear_row_cache()
                    rows = self._open_produktauswahl_and_collect_rows()
                
                if idx >= len(rows):
                    self.logger.error(f"Row {idx+1} out of range ({len(rows)} rows)")
                    return False
                
                row = rows[idx]
                
                # Extract variant details (existing logic)
                version_title = self._extract_version_title_from_row(row, idx)
                article_number = self._artikelnummer_from_row(row)
                
                if article_number:
                    self.logger.info(f"[row {idx+1}] Artikelnummer: {article_number}")
                
                # Check if already scraped
                variant_href = self._get_variant_href(row)
                if variant_href and self.db_is_scraped(variant_href):
                    self.logger.info(f"🟡 Already scraped (DB): {variant_href} — skipping")
                    return True
                
                # Click and extract
                success = self._click_and_extract_variant_details(
                    row, idx, version_title, article_number, variant_href,
                    base_product_url, product_h1, real_product_name,
                    media_items, short_description, advantages, long_description,
                    card_data, variant_products
                )
                
                if success:
                    return True
                    
            except WebDriverException as e:
                if self._is_fatal_driver_error(e):
                    self.logger.error(f"💥 Fatal driver error, attempt {attempt+1}")
                    if attempt < max_retries - 1:
                        self._restart_driver_with_context()
                        continue
                raise
                
            except Exception as e:
                self.logger.error(f"❌ Variant {idx+1} attempt {attempt+1} failed: {e}")
                if attempt < max_retries - 1:
                    time.sleep(2)
                    continue
                else:
                    failed_extractions.append({'index': idx + 1, 'error': str(e)})
                    return False
        
        return False

    def _extract_version_title_from_row(self, row, idx):
        """Extract version title from table row"""
        version_title = ""
        a_el = None
        
        try:
            # Try to find link in first cell
            a_el = row.find_element(By.XPATH, ".//td[1]//a[@href]")
            version_title = (a_el.text or "").strip()
            
            # If empty, try aria-label or title
            if not version_title:
                version_title = (
                    a_el.get_attribute("aria-label") or 
                    a_el.get_attribute("title") or 
                    ""
                ).strip()
        except Exception:
            pass
        
        # Fallback: try div/span text in first cell
        if not version_title:
            try:
                version_title = row.find_element(By.XPATH, ".//td[1]//div").text.strip()
            except Exception:
                try:
                    version_title = row.find_element(By.XPATH, ".//td[1]").text.strip()
                except Exception:
                    version_title = f"Variant {idx + 1}"
        
        return version_title


    def _get_variant_href(self, row):
        """Extract href from variant row"""
        try:
            link = row.find_element(By.XPATH, ".//td[1]//a[@href]")
            href = (link.get_attribute("href") or "").strip()
            
            if href:
                if href.startswith("/"):
                    href = f"https://wilo.com{href}"
                return self._canonical_url(href)
        except Exception:
            pass
        
        return None


    def _click_and_extract_variant_details(self, row, idx, version_title, article_number, 
                                        variant_href, base_product_url, product_h1, 
                                        real_product_name, media_items, short_description, 
                                        advantages, long_description, card_data, 
                                        variant_products):
        """Click row and extract full variant details"""
        
        try:
            driver = self.browser_manager.get_driver()
            
            # Click the row
            try:
                link = row.find_element(By.XPATH, ".//td[1]//a[@href]")
                driver.execute_script("arguments[0].scrollIntoView({block:'center'});", link)
                time.sleep(0.2)
                
                try:
                    WebDriverWait(driver, 5).until(EC.element_to_be_clickable(link))
                    driver.execute_script("arguments[0].click();", link)
                except TimeoutException:
                    driver.execute_script("arguments[0].click();", link)
                    
            except Exception as e:
                self.logger.warning(f"Failed to click row {idx+1}: {e}")
                return False
            
            time.sleep(3)
            self.browser_manager.take_screenshot(f"version_{idx+1}_detail.png")
            
            # Sanity check H1
            try:
                h1_now = driver.find_element(By.TAG_NAME, "h1").text.strip()
                if not self._is_same_family_h1(product_h1, h1_now):
                    self.logger.warning(f"H1 mismatch: expected '{product_h1}', got '{h1_now}'")
                    self._return_to_versions_tab(base_product_url, product_h1)
                    return False
            except Exception:
                pass
            
            # Get variant URL
            try:
                variant_url = self._canonical_url(driver.current_url)
            except Exception:
                variant_url = driver.current_url
            
            # Check in-memory dedup
            dedupe_key = (self._normalize(product_h1), variant_url)
            if dedupe_key in self._variant_seen:
                self.logger.info(f"🔁 Duplicate variant (in-run), skipping: {variant_url}")
                self._return_to_versions_tab(base_product_url, product_h1)
                return True
            self._variant_seen.add(dedupe_key)
            
            # Extract tables and weight
            version_tables = self._extract_technical_tables_from_current_page()
            weight_kg = self._extract_weight_from_bestellinformation()
            
            # Build description
            base_desc = self.build_full_description(
                short_description, advantages, long_description, 
                version_tables, real_product_name
            )
            
            applied_filter = card_data.get('applied_filter', '') or ''
            
            prepend_line = (
                f"<p><strong>Wilo - ({applied_filter}) - {version_title}</strong></p>"
                if applied_filter else f"<p><strong>Wilo - {version_title}</strong></p>"
            )
            full_desc = f"{prepend_line}\n{base_desc}"
            product_name = (
                f"Wilo - ({applied_filter}) - {version_title}" 
                if applied_filter else f"Wilo - {version_title}"
            )
            
            variant_index = idx + 1
            
            # Build variant product dict
            variant_product = {
                'id': f"catalog_{card_data['card_index']+1}_{variant_index}_{int(time.time())}",
                'name': product_name,
                'category': 'Industrie Heizung',
                'subcategory': 'Heizungspumpen',
                'source': 'catalog',
                'card_image_url': card_data['card_image_url'],
                'product_images': media_items['images'],
                'product_videos': media_items['videos'],
                'all_media': media_items['all_media'],
                'short_description': short_description,
                'advantages': advantages,
                'long_description': long_description,
                'full_description': full_desc,
                'technical_specifications': version_tables,
                'product_url': driver.current_url,
                'extracted_at': time.strftime('%Y-%m-%d %H:%M:%S'),
                'specifications': {
                    'brand': 'Wilo',
                    'series': real_product_name,
                    'application': 'Industrie Heizung',
                    'type': 'Heizungspumpe',
                },
                'price': 'Price on request',
                'currency': 'EUR',
                'country': 'Germany',
                'status': 'Catalog Product - Real Extraction',
                'weight_kg': weight_kg,
                'article_number': article_number,
                'card_index': int(card_data['card_index']),
                'variant_index': variant_index,
            }
            
            # Generate SKU
            sku_fallback = f"{real_product_name}-{variant_index}"
            sku = self._make_sku(article_number, sku_fallback)
            variant_product['sku'] = sku
            variant_product['shopify'] = {'sku': sku}
            
            # Save to DB
            self.db_mark_scraped(
                variant_url=variant_url,
                product_h1=product_h1,
                version_title=version_title,
                article_number=article_number,
                sku=sku,
            )
            
            # Add to results
            variant_products.append(variant_product)
            
            self.logger.info(
                f"✅ Version extracted: {product_name} | "
                f"weight_kg={weight_kg} | artikelnummer={article_number}"
            )
            
            # Return to versions tab (uses cache, no scrolling)
            self._return_to_versions_tab(base_product_url, product_h1)
            
            return True
            
        except Exception as e:
            self.logger.error(f"Error extracting variant {idx+1}: {e}")
            
            # Try to return to versions tab
            try:
                self._return_to_versions_tab(base_product_url, product_h1)
            except:
                pass
            
            return False


    def _handle_single_product(self, driver, card_data, real_product_name, product_h1,
                            media_items, short_description, advantages, long_description):
        """Handle products with no variants"""
        
        table_data = self._extract_technical_tables_from_current_page()
        base_desc = self.build_full_description(
            short_description, advantages, long_description, table_data, real_product_name
        )
        
        product = {
            'id': f"catalog_{card_data['card_index']+1}_{int(time.time())}",
            'name': real_product_name,
            'category': 'Industrie Heizung',
            'subcategory': 'Heizungspumpen',
            'source': 'catalog',
            'card_image_url': card_data['card_image_url'],
            'product_images': media_items['images'],
            'product_videos': media_items['videos'],
            'all_media': media_items['all_media'],
            'short_description': short_description,
            'advantages': advantages,
            'long_description': long_description,
            'full_description': base_desc,
            'technical_specifications': table_data,
            'product_url': driver.current_url,
            'extracted_at': time.strftime('%Y-%m-%d %H:%M:%S'),
            'specifications': {
                'brand': 'Wilo',
                'series': real_product_name,
                'application': 'Industrie Heizung',
                'type': 'Heizungspumpe',
            },
            'price': 'Price on request',
            'currency': 'EUR',
            'country': 'Germany',
            'status': 'Catalog Product - Real Extraction',
            'weight_kg': None,
        }
        
        # Mark in DB
        canonical_current = self._canonical_url(driver.current_url)
        self.db_mark_scraped(
            variant_url=canonical_current,
            product_h1=product_h1,
            version_title=real_product_name,
            article_number=None,
            sku=None,
        )
        
        return product


    def _log_extraction_statistics(self, total, success, failed):
        """Log final extraction statistics"""
        
        self.logger.info("="*70)
        self.logger.info("VARIANT EXTRACTION COMPLETE:")
        self.logger.info(f"  Total variants: {total}")
        self.logger.info(f"  Successfully extracted: {success}")
        self.logger.info(f"  Failed: {len(failed)}")
        
        if failed:
            self.logger.warning("⚠️  Failed variants:")
            for f in failed[:10]:  # Show first 10
                self.logger.warning(f"    Variant {f['index']}: {f['error']}")
        
        success_rate = (success / total * 100) if total > 0 else 0
        
        if success_rate >= 95:
            self.logger.info(f"✅ Excellent: {success_rate:.1f}% success rate")
        elif success_rate >= 80:
            self.logger.warning(f"⚠️  Good: {success_rate:.1f}% success rate")
        else:
            self.logger.error(f"❌ Low: {success_rate:.1f}% success rate")
        
        self.logger.info("="*70)


    def _return_to_versions_tab(self, product_url: str, expected_h1: str):
        """Return to versions tab - WITHOUT re-scrolling (uses cache)"""
        driver = self.browser_manager.get_driver()
        
        # Try back button first
        try:
            driver.back()
            self._wait_for_h1_text(expected_h1)
        except Exception:
            driver.get(product_url)
            self._wait_for_h1_text(expected_h1)
        
        # Open versions tab (will use cached rows, no scrolling!)
        self._open_any_tab_that_reveals_versions()
        
        # NO _wait_for_versions_table() call here! Cache is already valid.

    # ----------------------------- Media & Text Extractors -----------------------------
    def extract_all_media(self):
        """Extract images/videos by clicking thumbnails; if none, capture a single product image."""
        try:
            driver = self.browser_manager.get_driver()
            wait = WebDriverWait(driver, 10)
            media_items = {'images': [], 'videos': [], 'all_media': []}

            def _norm(url: str) -> str:
                if not url:
                    return url
                url = url.strip()
                if url.startswith('//'):
                    return f"https:{url}"
                if url.startswith('/'):
                    return f"https://wilo.com{url}"
                return url

            def _get_active_media_src():
                """Return (type, src) from the active main slide: 'image' or 'video'."""
                try:
                    active = driver.find_element(
                        By.XPATH,
                        "//div[contains(@class,'carousel-inner')]"
                        "//div[contains(@class,'carousel-item') and contains(@class,'active')]"
                    )
                except Exception:
                    return None, None

                # Prefer image in active slide
                try:
                    img = active.find_element(By.XPATH, ".//img[@src or @data-src or @srcset]")
                    src = img.get_attribute('src') or img.get_attribute('data-src') or ""
                    if not src:
                        srcset = img.get_attribute('srcset') or ""
                        if srcset:
                            parts = [p.strip() for p in srcset.split(',') if p.strip()]
                            if parts:
                                src = parts[-1].split(' ')[0]
                    return "image", _norm(src)
                except Exception:
                    pass

                # Fallback: iframe video in active slide
                try:
                    iframe = active.find_element(By.XPATH, ".//iframe[@src]")
                    vsrc = iframe.get_attribute('src') or ""
                    return "video", _norm(vsrc)
                except Exception:
                    pass

                return None, None

            # 1) Find and iterate thumbnails
            thumbs = driver.find_elements(
                By.XPATH,
                "//div[contains(@class,'cl-image-preview')][.//img]"
            )
            self.logger.info(f"Found {len(thumbs)} thumbnail tiles")

            if thumbs:
                # Initial main src (to detect change after clicking a thumb)
                _, prev_src = _get_active_media_src()

                for idx, tile in enumerate(thumbs, start=1):
                    try:
                        # Scroll into view (center) to avoid intercept issues
                        driver.execute_script("arguments[0].scrollIntoView({block:'center'});", tile)
                        time.sleep(0.1)

                        # Click thumbnail (try standard click first, then JS)
                        try:
                            tile.click()
                        except Exception:
                            driver.execute_script("arguments[0].click();", tile)

                        # Wait until the active media changes src or becomes available
                        def _changed(drv):
                            t, s = _get_active_media_src()
                            if s and s != (prev_src or ""):
                                return (t, s)
                            return False

                        try:
                            result = WebDriverWait(driver, 8).until(_changed)
                            new_type, new_src = result
                        except TimeoutException:
                            # If main didn't update, fall back to the thumb's own img URL
                            try:
                                timg = tile.find_element(By.XPATH, ".//img[@src or @data-src or @srcset]")
                                t_src = timg.get_attribute('src') or timg.get_attribute('data-src') or ""
                                if not t_src:
                                    t_ss = timg.get_attribute('srcset') or ""
                                    if t_ss:
                                        parts = [p.strip() for p in t_ss.split(',') if p.strip()]
                                        if parts:
                                            t_src = parts[-1].split(' ')[0]
                                new_type, new_src = "image", _norm(t_src)
                            except Exception:
                                new_type, new_src = None, None

                        # Record media
                        if new_src:
                            if new_type == "video":
                                if new_src not in media_items['videos']:
                                    media_items['videos'].append(new_src)
                                    media_items['all_media'].append({
                                        'type': 'video',
                                        'url': new_src,
                                        'title': f'Product Video {len(media_items["videos"])}',
                                        'source': 'carousel'
                                    })
                                    self.logger.info(f"[thumb {idx}] Added video: {new_src}")
                            else:
                                if new_src not in media_items['images']:
                                    media_items['images'].append(new_src)
                                    media_items['all_media'].append({
                                        'type': 'image',
                                        'url': new_src,
                                        'alt': f'Carousel Image {len(media_items["images"])}',
                                        'source': 'carousel'
                                    })
                                    self.logger.info(f"[thumb {idx}] Added image: {new_src}")

                            prev_src = new_src  # update baseline

                    except Exception as e:
                        self.logger.warning(f"Error processing thumbnail {idx}: {e}")
                        continue

            # 2) If no thumbnails or none yielded media, capture a single main product image
            if not media_items['images'] and not media_items['videos']:
                self.logger.info("No media via thumbnails; trying to capture a single main product image")
                try:
                    # Try the active carousel image first
                    mtype, msrc = _get_active_media_src()
                    if msrc and mtype == "image":
                        media_items['images'].append(msrc)
                        media_items['all_media'].append({
                            'type': 'image',
                            'url': msrc,
                            'alt': 'Main Product Image',
                            'source': 'carousel'
                        })
                        self.logger.info(f"[single] Added main product image: {msrc}")
                    elif msrc and mtype == "video":
                        media_items['videos'].append(msrc)
                        media_items['all_media'].append({
                            'type': 'video',
                            'url': msrc,
                            'title': 'Product Video 1',
                            'source': 'carousel'
                        })
                        self.logger.info(f"[single] Added main product video: {msrc}")
                    else:
                        # As a last resort, any large image inside the carousel area
                        try:
                            any_img = driver.find_element(
                                By.XPATH,
                                "//div[contains(@class,'carousel-inner')]//img[@src or @data-src or @srcset]"
                            )
                            src = any_img.get_attribute('src') or any_img.get_attribute('data-src') or ""
                            if not src:
                                ss = any_img.get_attribute('srcset') or ""
                                if ss:
                                    parts = [p.strip() for p in ss.split(',') if p.strip()]
                                    if parts:
                                        src = parts[-1].split(' ')[0]
                            src = _norm(src)
                            if src:
                                media_items['images'].append(src)
                                media_items['all_media'].append({
                                    'type': 'image',
                                    'url': src,
                                    'alt': 'Product Image',
                                    'source': 'carousel'
                                })
                                self.logger.info(f"[fallback single] Added product image: {src}")
                        except Exception:
                            pass
                except Exception as e:
                    self.logger.error(f"Error capturing single product image: {e}")

            self.logger.info(
                f"Media extraction complete - Images: {len(media_items['images'])}, Videos: {len(media_items['videos'])}"
            )
            return media_items

        except Exception as e:
            self.logger.error(f"Failed to extract media: {e}")
            return {'images': [], 'videos': [], 'all_media': []}

    def extract_short_description(self, product_name=""):
        """Extract short description with improved filtering"""
        try:
            driver = self.browser_manager.get_driver()

            short_desc_selectors = [
                "//div[@class='pl-md-8 col']//h3",
                "//div[@class='pl-md-8 col']//div//p",
                "//div[contains(@class, 'pl-md-8')]//h3",
                "//div[contains(@class, 'pl-md-8')]//p",
            ]

            short_description_parts = []

            # More comprehensive skip patterns
            skip_patterns = [
                product_name.lower() if product_name else 'xxxx_skip_xxxx',
                'über wilo',
                'wilo ist ein',
                'anwendung:',
                'produkttyp:',
                'application:',
                'product type:',
                'empfohlene serviceleistungen',
                'recommended services',
            ]

            for selector in short_desc_selectors:
                try:
                    elements = driver.find_elements(By.XPATH, selector)
                    for elem in elements:
                        text = (elem.text or "").strip()

                        if text and len(text) > 15:  # Increased minimum length
                            text_lower = text.lower()

                            # Enhanced filtering logic
                            should_skip = False

                            # Skip if text starts with product name
                            if product_name and text_lower.startswith(product_name.lower().split()[0]):
                                should_skip = True

                            # Skip if contains any skip patterns
                            for pattern in skip_patterns:
                                if pattern in text_lower:
                                    should_skip = True
                                    break

                            # Skip if it's just the product name
                            if product_name and text.strip() == product_name.strip():
                                should_skip = True

                            # Skip metadata-like content in parentheses
                            if text.startswith('(') and text.endswith(')'):
                                should_skip = True

                            if not should_skip:
                                short_description_parts.append(text)
                except Exception:
                    continue

            # Remove duplicates while preserving order
            unique_parts = []
            seen_parts = set()
            for part in short_description_parts:
                if part not in seen_parts:
                    unique_parts.append(part)
                    seen_parts.add(part)

            short_description = " ".join(unique_parts)

            # Additional cleanup
            short_description = re.sub(r'\s+', ' ', short_description)
            short_description = short_description.strip()

            # Remove any remaining product name from the beginning
            if product_name and short_description.lower().startswith(product_name.lower()):
                short_description = short_description[len(product_name):].strip()

            self.logger.info(f"Extracted clean short description: {len(short_description)} characters")
            return short_description

        except Exception as e:
            self.logger.error(f"Failed to extract short description: {e}")
            return ""

    def extract_advantages(self):
        """Extract advantages list - keep in German"""
        try:
            driver = self.browser_manager.get_driver()

            advantages_selectors = [
                "//div[@class='cl-your-advantages']//ul//li",
                "//div[contains(@class, 'cl-your-advantages')]//li",
                "//h3[contains(text(), 'Ihre Vorteile')]//following-sibling::div//li",
                "//h3[contains(text(), 'Your Advantages')]//following-sibling::div//li",
            ]

            advantages = []

            for selector in advantages_selectors:
                try:
                    li_elements = driver.find_elements(By.XPATH, selector)
                    if li_elements:
                        for li in li_elements:
                            text = (li.text or "").strip()
                            if text and len(text) > 15:  # Only meaningful advantages
                                # Clean up the text
                                text = re.sub(r'\s+', ' ', text)
                                if text not in advantages:  # Avoid duplicates
                                    advantages.append(text)
                        break
                except Exception:
                    continue

            self.logger.info(f"Extracted {len(advantages)} advantages")
            return advantages

        except Exception as e:
            self.logger.error(f"Failed to extract advantages: {e}")
            return []

    def extract_long_description(self, product_name=""):
        """Extract long description with enhanced filtering"""
        try:
            driver = self.browser_manager.get_driver()

            long_desc_selectors = [
                "//div[contains(@class, 'text-module')]//div[contains(@class, 'text-wrapper')]//p",
                "//div[contains(@class, 'page-module')]//div[contains(@class, 'text-wrapper')]",
                "//div[contains(@class, 'text-wrapper')]//p",
            ]

            long_description_parts = []

            # Enhanced skip patterns for long description
            skip_patterns = [
                'über wilo',
                'wilo ist ein',
                'about wilo',
                'wilo is a leading',
                'empfohlene serviceleistungen',
                'recommended services',
                'anwendung:',
                'produkttyp:',
                'application:',
                'product type:',
            ]

            for selector in long_desc_selectors:
                try:
                    elements = driver.find_elements(By.XPATH, selector)
                    for elem in elements:
                        text = (elem.text or "").strip()
                        if text and len(text) > 50:
                            # Clean up the text
                            text = re.sub(r'\s+', ' ', text)
                            text_lower = text.lower()

                            # Enhanced filtering
                            should_skip = False

                            # Skip if contains skip patterns
                            for pattern in skip_patterns:
                                if pattern in text_lower:
                                    should_skip = True
                                    break

                            # Skip if it's the product name
                            if product_name and text.strip() == product_name.strip():
                                should_skip = True

                            # Skip if starts with product name
                            if product_name and text_lower.startswith(product_name.lower().split()[0]):
                                should_skip = True

                            # Skip metadata in parentheses
                            if text.startswith('(') and text.endswith(')') and any(
                                keyword in text_lower for keyword in ['anwendung', 'application', 'produkttyp', 'product type']
                            ):
                                should_skip = True

                            if not should_skip and text not in long_description_parts:
                                long_description_parts.append(text)
                except Exception:
                    continue

            long_description = "\n\n".join(long_description_parts)
            self.logger.info(f"Extracted clean long description: {len(long_description)} characters")
            return long_description

        except Exception as e:
            self.logger.error(f"Failed to extract long description: {e}")
            return ""

    def build_full_description(self, short_desc, advantages, long_desc, table_data=None, product_name=""):
        """Build comprehensive description with improved filtering"""
        try:
            html_parts = []

            # Clean and process short description
            if short_desc:
                # Remove product name if it appears at the beginning
                cleaned_short = short_desc
                if product_name:
                    # Remove exact product name
                    if cleaned_short.lower().startswith(product_name.lower()):
                        cleaned_short = cleaned_short[len(product_name):].strip()
                    # Remove partial product name (first word)
                    first_word = product_name.split()[0] if product_name else ""
                    if first_word and cleaned_short.lower().startswith(first_word.lower()):
                        cleaned_short = cleaned_short[len(first_word):].strip()

                # Remove metadata patterns like "(Application: ... Product Type: ...)"
                cleaned_short = re.sub(
                    r'\(?\*?\*?(Application|Anwendung)\s*:.*?Product Type.*?\)?\*?\*?', '', cleaned_short, flags=re.IGNORECASE
                )
                cleaned_short = re.sub(
                    r'\(?\*?\*?(Anwendung|Application)\s*:.*?\*?\*?\)?', '', cleaned_short, flags=re.IGNORECASE
                )

                # Clean up extra spaces and formatting
                cleaned_short = re.sub(r'\s+', ' ', cleaned_short).strip()

                # Remove leading/trailing separators
                cleaned_short = cleaned_short.lstrip('-:.,').rstrip('-:.,').strip()

                if cleaned_short and len(cleaned_short) > 20:  # Only include if meaningful
                    html_parts.append(f"<div class='product-intro'>{cleaned_short}</div>")

            # Add advantages section - KEEP IN GERMAN
            if advantages:
                html_parts.append("<h3>Ihre Vorteile</h3>")  # Keep German title
                html_parts.append("<ul>")
                for advantage in advantages:
                    advantage = advantage.strip()
                    if advantage and len(advantage.strip()) > 15:
                        html_parts.append(f"<li>{advantage}</li>")
                html_parts.append("</ul>")

            # Add technical specifications from table data
            if table_data:
                html_parts.append("<h3>Technische Spezifikationen</h3>")  # German title

                for table in table_data:
                    table_title = table.get('title', '')
                    table_rows = table.get('data', {})

                    if table_title and table_rows and len(table_title) > 1:
                        # Clean table title
                        clean_title = table_title.strip()
                        html_parts.append(f"<h4>{clean_title}</h4>")
                        html_parts.append("<ul>")
                        for key, value in table_rows.items():
                            if key.strip() and value.strip():
                                html_parts.append(f"<li><strong>{key.strip()}:</strong> {value.strip()}</li>")
                        html_parts.append("</ul>")

            # Add cleaned long description
            if long_desc:
                paragraphs = long_desc.split('\n\n')
                for paragraph in paragraphs:
                    paragraph = paragraph.strip()
                    if paragraph and len(paragraph) > 30:  # Only meaningful paragraphs

                        # Remove product name from paragraph start
                        if product_name and paragraph.lower().startswith(product_name.lower()):
                            paragraph = paragraph[len(product_name):].strip()

                        # Remove metadata patterns
                        paragraph = re.sub(
                            r'\(?\*?\*?(Application|Anwendung)\s*:.*?Product Type.*?\)?\*?\*?', '', paragraph,
                            flags=re.IGNORECASE
                        )

                        # Final filtering - skip company info paragraphs
                        paragraph_lower = paragraph.lower()
                        skip_paragraph = any(pattern in paragraph_lower for pattern in [
                            'über wilo', 'about wilo', 'wilo ist ein', 'wilo is a leading'
                        ])

                        if not skip_paragraph and len(paragraph.strip()) > 20:
                            html_parts.append(f"<p>{paragraph.strip()}</p>")

            result = "\n".join(html_parts)

            # Final cleanup - remove any remaining product name references at the very beginning
            if product_name and result.lower().startswith(product_name.lower()):
                result = result[len(product_name):].strip()

            return result

        except Exception as e:
            self.logger.error(f"Failed to build description: {e}")
            return short_desc or "Wilo Produkt"

    # ----------------------------- Diagnostics / Control -----------------------------
    def test_navigation(self):
        """Test navigation to catalog page"""
        try:
            self.logger.info("Testing catalog navigation...")

            if self.progress_callback:
                self.progress_callback("Testing catalog navigation...", start_progress=True)

            if not self.browser_manager.setup_driver():
                return False

            driver = self.browser_manager.get_driver()
            driver.get(self.current_catalog_url)

            time.sleep(5)
            self.browser_manager.take_screenshot("catalog_navigation_test.png")

            if "wilo.com" in driver.current_url and "katalog" in driver.current_url.lower():
                self.logger.info("Navigation test successful")
                if self.progress_callback:
                    self.progress_callback("Navigation test successful!", stop_progress=True)
                return True
            else:
                self.logger.error("Navigation test failed")
                if self.progress_callback:
                    self.progress_callback("Navigation test failed", stop_progress=True)
                return False

        except Exception as e:
            self.logger.error(f"Navigation test failed: {e}")
            if self.progress_callback:
                self.progress_callback(f"Navigation test failed: {e}", stop_progress=True)
            return False
        finally:
            self.browser_manager.quit()

    def stop(self):
        """Stop scraping"""
        self.logger.info("Stopping catalog scraper...")
        self.is_running = False
        if self.progress_callback:
            self.progress_callback("Catalog scraping stopped", stop_progress=True)
