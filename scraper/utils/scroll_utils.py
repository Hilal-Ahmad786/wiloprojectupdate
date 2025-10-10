"""
Scroll Utilities - Smart scrolling and row collection with caching
"""
import time
from selenium.webdriver.common.by import By
from utils.logger import get_logger


class ScrollManager:
    """Manages scrolling and row collection with caching"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
        self._cached_rows = []
        self._cached_product_url = None
    
    def collect_all_rows(self, tbody_xpath: str, max_attempts: int = 50) -> list:
        """
        Collect ALL rows by scrolling, with smart caching
        
        Args:
            tbody_xpath: XPath to find tbody element
            max_attempts: Maximum scroll attempts
            
        Returns:
            List of row elements
        """
        current_url = self.driver.current_url
        
        # Check cache first
        if (self._cached_rows and 
            self._cached_product_url and 
            self._cached_product_url in current_url):
            
            try:
                # Verify cache is still valid
                if len(self._cached_rows) > 0:
                    _ = self._cached_rows[0].is_displayed()
                    self.logger.info(
                        f"✅ Using CACHED rows: {len(self._cached_rows)} rows"
                    )
                    return self._cached_rows
            except:
                self.logger.debug("Cache stale, re-collecting...")
        
        # Cache miss - collect rows with scrolling
        self.logger.info("📜 Collecting rows with scrolling (cache miss)...")
        
        try:
            tbody = self.driver.find_element(By.XPATH, tbody_xpath)
        except Exception as e:
            self.logger.error(f"Could not find tbody: {e}")
            return []
        
        # Find scrollable parent
        scrollable = self._find_scrollable_parent(tbody)
        
        previous_count = 0
        no_change_count = 0
        max_no_change = 3
        scroll_attempts = 0
        
        row_xpath = f"({tbody_xpath})//tr[.//td[1]//a[@href]]"
        
        while scroll_attempts < max_attempts:
            current_rows = self.driver.find_elements(By.XPATH, row_xpath)
            current_count = len(current_rows)
            
            self.logger.info(
                f"📊 Scroll attempt {scroll_attempts + 1}: Found {current_count} rows"
            )
            
            # Check if new rows appeared
            if current_count == previous_count:
                no_change_count += 1
                if no_change_count >= max_no_change:
                    self.logger.info(
                        f"✅ No new rows after {max_no_change} attempts"
                    )
                    break
            else:
                no_change_count = 0
                previous_count = current_count
            
            # Perform scrolling
            self._perform_scroll(scrollable, current_rows)
            
            scroll_attempts += 1
        
        # Final collection
        all_rows = self.driver.find_elements(By.XPATH, row_xpath)
        
        # Cache the results
        self._cached_rows = all_rows
        self._cached_product_url = current_url
        
        self.logger.info("=" * 70)
        self.logger.info(f"✅ ROW COLLECTION COMPLETE (cached)")
        self.logger.info(f"   Total rows: {len(all_rows)}")
        self.logger.info(f"   Scroll attempts: {scroll_attempts}")
        self.logger.info("=" * 70)
        
        return all_rows
    
    def _find_scrollable_parent(self, element):
        """Find scrollable parent element"""
        try:
            parent = self.driver.execute_script("""
                let el = arguments[0];
                while (el) {
                    let style = window.getComputedStyle(el);
                    if (style.overflowY === 'auto' || style.overflowY === 'scroll') {
                        return el;
                    }
                    el = el.parentElement;
                }
                return arguments[0];
            """, element)
            return parent if parent else element
        except:
            return element
    
    def _perform_scroll(self, scrollable, rows):
        """Perform scrolling actions"""
        try:
            # Scroll container
            self.driver.execute_script(
                "arguments[0].scrollTop = arguments[0].scrollHeight;",
                scrollable
            )
            time.sleep(0.8)
            
            # Scroll last row into view
            if rows:
                last_row = rows[-1]
                self.driver.execute_script(
                    "arguments[0].scrollIntoView({behavior: 'smooth', block: 'end'});",
                    last_row
                )
                time.sleep(0.8)
            
            # Page scroll
            self.driver.execute_script("window.scrollBy(0, 500);")
            time.sleep(0.4)
            
        except Exception as e:
            self.logger.warning(f"Scroll error: {e}")
    
    def clear_cache(self):
        """Clear row cache"""
        self._cached_rows = []
        self._cached_product_url = None
        self.logger.debug("🗑️  Row cache cleared")