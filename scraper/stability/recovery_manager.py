"""
Recovery Manager - Handle crashes only (no proactive restarts)
"""
import time
from selenium.common.exceptions import WebDriverException
from utils.logger import get_logger


class RecoveryManager:
    """Manages crash recovery - NO proactive restarts"""
    
    def __init__(self, browser_manager, resume_manager):
        self.browser_manager = browser_manager
        self.resume_manager = resume_manager
        self.logger = get_logger(__name__)
    
    def hard_restart(self):
        """Fully restart Chrome and restore state"""
        self.logger.info("🔄 Starting hard driver recovery...")
        
        resume_state = self.resume_manager.get_full_state()
        
        # Step 1: Quit browser completely
        try:
            self.browser_manager.quit()
            time.sleep(3)
        except Exception as e:
            self.logger.warning(f"Error during quit: {e}")
        
        # Step 2: Setup fresh driver
        if not self.browser_manager.setup_driver():
            raise RuntimeError("Could not restart Chrome after crash")
        
        time.sleep(2)
        
        # Step 3: Restore context
        try:
            self._restore_context(resume_state)
        except Exception as e:
            self.logger.error(f"Failed to restore context: {e}")
        
        self.logger.info("✅ Hard driver recovery complete")
    
    def _restore_context(self, state: dict):
        """Restore browser to previous state"""
        try:
            driver = self.browser_manager.get_driver()
            
            # Navigate to catalog
            catalog_url = state.get('catalog_url')
            if catalog_url:
                self.logger.info(f"📍 Navigating to: {catalog_url}")
                driver.get(catalog_url)
                time.sleep(5)
            
            # Re-apply filter if needed
            applied_filter = state.get('applied_filter')
            if applied_filter:
                self.logger.info(f"🔧 Restoring filter: {applied_filter}")
                try:
                    self._safe_apply_filter(applied_filter)
                except Exception as e:
                    self.logger.warning(f"Could not restore filter: {e}")
        except Exception as e:
            self.logger.error(f"Context restoration failed: {e}")
            raise
    
    def _safe_apply_filter(self, filter_text: str):
        """Safely apply filter with fresh driver"""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 15)
        
        # Expand "Mehr anzeigen" buttons
        try:
            more_btns = driver.find_elements(
                By.XPATH,
                "//button[contains(@class,'cl-button-filter') and "
                "contains(., 'Mehr anzeigen')]"
            )
            for btn in more_btns:
                try:
                    driver.execute_script(
                        "arguments[0].scrollIntoView({block:'center'});", 
                        btn
                    )
                    time.sleep(0.2)
                    driver.execute_script("arguments[0].click();", btn)
                    time.sleep(0.6)
                except:
                    pass
        except:
            pass
        
        # Find and click filter
        xpath = (
            "//div[contains(@class,'custom-control') and "
            "contains(@class,'custom-checkbox')]"
            "[.//label//span[normalize-space() and contains(translate(.,"
            "'ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ','abcdefghijklmnopqrstuvwxyzäöü'),"
            f"'{filter_text.lower()}')]]"
            "//label"
        )
        
        label = wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", 
            label
        )
        time.sleep(0.3)
        driver.execute_script("arguments[0].click();", label)
        time.sleep(2)
        
        self.logger.info(f"✅ Filter applied: {filter_text}")