"""
Tab Navigator - Navigate between tabs on product pages
"""
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.common.exceptions import TimeoutException
from utils.logger import get_logger


class TabNavigator:
    """Navigate product page tabs"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def open_versions_tab(self):
        """Open tab that reveals versions/variants table"""
        likely_labels = [
            "produktauswahl", "varianten", "typenübersicht",
            "produktprogramm", "produktpalette", "ausführungen",
            "produktliste", "produktübersicht"
        ]
        
        # Try direct text match
        for label in likely_labels:
            if self._try_open_tab_by_label(label):
                return
        
        # Brute-force: click each nav link
        self._brute_force_tab_search()
    
    def _try_open_tab_by_label(self, label: str) -> bool:
        """Try to open tab by label text"""
        try:
            wait = WebDriverWait(self.driver, 5)
            xpath = (
                "//a[contains(@class,'nav-link') and "
                "contains(translate(normalize-space(.),"
                "'ABCDEFGHIJKLMNOPQRSTUVWXYZ','abcdefghijklmnopqrstuvwxyz'),"
                f"'{label}')]"
            )
            
            el = wait.until(EC.element_to_be_clickable((By.XPATH, xpath)))
            self.driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'});", el
            )
            time.sleep(0.15)
            self.driver.execute_script("arguments[0].click();", el)
            time.sleep(1)
            
            if self._has_version_rows():
                self.logger.info(f"✅ Opened versions tab: {label}")
                return True
        except:
            pass
        return False
    
    def _brute_force_tab_search(self):
        """Click each nav link until versions table appears"""
        try:
            nav_links = self.driver.find_elements(
                By.XPATH, 
                "//a[contains(@class,'nav-link')]"
            )
            
            for i, link in enumerate(nav_links, 1):
                try:
                    text = (link.text or "").strip()
                    self.driver.execute_script(
                        "arguments[0].scrollIntoView({block:'center'});", 
                        link
                    )
                    time.sleep(0.1)
                    
                    try:
                        WebDriverWait(self.driver, 5).until(
                            EC.element_to_be_clickable(link)
                        )
                        self.driver.execute_script("arguments[0].click();", link)
                    except TimeoutException:
                        self.driver.execute_script("arguments[0].click();", link)
                    
                    time.sleep(1)
                    
                    if self._has_version_rows():
                        self.logger.info(f"✅ Found versions tab: {text}")
                        return
                except:
                    continue
        except Exception as e:
            self.logger.warning(f"Tab search failed: {e}")
    
    def _has_version_rows(self) -> bool:
        """Check if versions table has rows"""
        try:
            tbody_xpath = (
                "//table[contains(@class,'cl-table-collapse')]//tbody | "
                "//div[contains(@class,'tab-pane') and "
                "contains(@class,'active')]//table//tbody"
            )
            row_xpath = f"({tbody_xpath})//tr[.//td[1]//a[@href]]"
            
            rows = self.driver.find_elements(By.XPATH, row_xpath)
            return len(rows) > 0
        except:
            return False
    
    def open_bestellinformation_tab(self):
        """Open Bestellinformation (order information) tab"""
        try:
            wait = WebDriverWait(self.driver, 10)
            tab = wait.until(EC.element_to_be_clickable((
                By.XPATH,
                "//li[contains(@class,'nav-item')]//a["
                "contains(normalize-space(), 'Bestellinformation')]"
            )))
            
            self.driver.execute_script(
                "arguments[0].scrollIntoView({block:'center'});", 
                tab
            )
            time.sleep(0.2)
            self.driver.execute_script("arguments[0].click();", tab)
            time.sleep(1.5)
            self.logger.info("✅ Opened Bestellinformation tab")
            return True
        except Exception as e:
            self.logger.info(f"'Bestellinformation' tab not found: {e}")
            return False