"""
Filter Manager - Apply filters on catalog listing pages
"""
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from utils.logger import get_logger


class FilterManager:
    """Manages catalog page filters"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def apply_filter(self, filter_text: str, attempts: int = 2):
        """
        Apply filter by clicking checkbox with given label text
        
        Args:
            filter_text: Filter label text (e.g., 'Hochdruck-Kreiselpumpe')
            attempts: Number of attempts
        """
        wait = WebDriverWait(self.driver, 12)
        
        # Expand hidden options if needed
        self._expand_filter_options()
        
        # Find and click filter checkbox
        xpath = (
            "//div[contains(@class,'custom-control') and contains(@class,'custom-checkbox')]"
            "[.//label//span[normalize-space() and contains(translate(.,"
            "'ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÜ','abcdefghijklmnopqrstuvwxyzäöü'),"
            f"'{filter_text.lower()}')]]"
            "//label"
        )
        
        label = wait.until(EC.presence_of_element_located((By.XPATH, xpath)))
        
        # Scroll into view
        self.driver.execute_script(
            "arguments[0].scrollIntoView({block:'center'});", 
            label
        )
        time.sleep(0.2)
        
        # Check if disabled
        try:
            input_el = label.find_element(By.XPATH, "./preceding-sibling::input")
            if input_el.get_attribute("disabled"):
                raise Exception("Filter checkbox is disabled")
        except:
            pass
        
        # Click label
        try:
            self.driver.execute_script("arguments[0].click();", label)
            time.sleep(1.2)
            self.logger.info(f"✅ Applied filter: {filter_text}")
        except Exception as e:
            raise Exception(f"Clicking filter label failed: {e}")
        
        time.sleep(1.5)
    
    def _expand_filter_options(self):
        """Expand 'Mehr anzeigen' (Show More) buttons"""
        try:
            for _ in range(2):
                more_btns = self.driver.find_elements(
                    By.XPATH,
                    "//button[contains(@class,'cl-button-filter') and "
                    "contains(., 'Mehr anzeigen')]"
                )
                if not more_btns:
                    break
                
                for btn in more_btns:
                    try:
                        self.driver.execute_script(
                            "arguments[0].scrollIntoView({block:'center'});", 
                            btn
                        )
                        time.sleep(0.2)
                        self.driver.execute_script("arguments[0].click();", btn)
                        time.sleep(0.6)
                    except:
                        pass
        except:
            pass