"""
Catalog Navigator - Navigate catalog pages and product cards
"""
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from utils.logger import get_logger


class CatalogNavigator:
    """Navigate catalog listing pages"""
    
    def __init__(self, driver, browser_manager):
        self.driver = driver
        self.browser_manager = browser_manager
        self.logger = get_logger(__name__)
    
    def navigate_to_catalog(self, catalog_url: str):
        """Navigate to catalog page"""
        self.logger.info(f"📍 Navigating to: {catalog_url}")
        self.driver.get(catalog_url)
        time.sleep(5)
        self.browser_manager.take_screenshot("catalog_page.png")
    
    def find_product_cards(self) -> list:
        """
        Find all product cards on current page
        
        Returns:
            List of card WebElements
        """
        wait = WebDriverWait(self.driver, 15)
        
        card_selectors = [
            "//div[contains(@class, 'card cl-overview h-100 rebrush')]",
            "//div[contains(@class, 'card') and contains(@class, 'cl-overview')]",
        ]
        
        for selector in card_selectors:
            try:
                cards = wait.until(
                    EC.presence_of_all_elements_located((By.XPATH, selector))
                )
                if cards:
                    self.logger.info(f"✅ Found {len(cards)} product cards")
                    return cards
            except TimeoutException:
                continue
        
        self.logger.warning("⚠️  No product cards found")
        return []
    
    def click_product_card(self, card, index: int) -> bool:
        """
        Click on product card to open detail page
        
        Args:
            card: WebElement for card
            index: Card index for logging
            
        Returns:
            True if successful
        """
        try:
            # Try clicking link first
            try:
                link = card.find_element(By.XPATH, ".//a[@class='stretched-link']")
                self.driver.execute_script("arguments[0].click();", link)
                self.logger.info(f"✅ Clicked card {index + 1} via link")
                time.sleep(5)
                return True
            except:
                pass
            
            # Fallback: click card directly
            try:
                self.driver.execute_script("arguments[0].click();", card)
                self.logger.info(f"✅ Clicked card {index + 1} directly")
                time.sleep(5)
                return True
            except Exception as e:
                self.logger.error(f"❌ Failed to click card {index + 1}: {e}")
                return False
                
        except Exception as e:
            self.logger.error(f"❌ Error clicking card: {e}")
            return False
    
    def return_to_catalog(self, catalog_url: str):
        """Return to catalog listing page"""
        try:
            self.logger.info("🔙 Returning to catalog page...")
            self.driver.get(catalog_url)
            time.sleep(5)
            
            # Verify we're back on catalog
            if "katalog" in self.driver.current_url.lower():
                self.logger.info("✅ Successfully returned to catalog")
                return True
            else:
                self.logger.warning("⚠️  Not on catalog page after navigation")
                return False
        except Exception as e:
            self.logger.error(f"❌ Failed to return to catalog: {e}")
            return False
    
    def scroll_to_load_more_cards(self):
        """Scroll down to potentially load more cards"""
        try:
            self.driver.execute_script(
                "window.scrollTo(0, document.body.scrollHeight);"
            )
            time.sleep(3)
            self.driver.execute_script("window.scrollTo(0, 0);")
            time.sleep(2)
        except Exception as e:
            self.logger.warning(f"Scroll failed: {e}")