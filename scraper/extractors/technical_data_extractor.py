"""
Technical Data Extractor - Extract technical specifications and weight
"""
import re
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from utils.logger import get_logger


class TechnicalDataExtractor:
    """Extract technical specifications and tables"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def extract_technical_tables(self) -> list:
        """Extract all technical specification tables"""
        table_data = []
        
        # Find table containers
        table_containers = self.driver.find_elements(
            By.XPATH,
            "//div[contains(@class, 'cl-card-table-simple')]"
            "//table[@class='cl-table-simple']"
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
                    alts = self.driver.find_elements(By.XPATH, sel)
                    if alts:
                        table_containers = alts[:4]
                        break
                except:
                    pass
        
        # Extract data from each table
        for i, table in enumerate(table_containers):
            try:
                table_dict = self._extract_single_table(table, i + 1)
                if table_dict:
                    table_data.append(table_dict)
            except Exception as e:
                self.logger.warning(f"Error extracting table {i + 1}: {e}")
                continue
        
        self.logger.info(f"Extracted {len(table_data)} technical tables")
        return table_data
    
    def _extract_single_table(self, table, index: int) -> dict:
        """Extract data from single table"""
        try:
            # Get title from header
            hdr_elems = table.find_elements(By.XPATH, ".//thead//th")
            title = hdr_elems[0].text.strip() if hdr_elems else \
                    f"Technical Data Table {index}"
            
            # Extract rows
            rows = table.find_elements(By.XPATH, ".//tbody//tr")
            kv = {}
            
            for row in rows:
                cells = row.find_elements(By.XPATH, ".//td")
                if len(cells) >= 2:
                    key = (cells[0].text or "").strip()
                    value = (cells[1].text or "").strip()
                    if key and value:
                        kv[key] = value
            
            if kv:
                return {'title': title, 'data': kv}
        except:
            pass
        
        return None
    
    def extract_weight(self, tab_navigator) -> float | None:
        """
        Extract product weight from Bestellinformation tab
        
        Args:
            tab_navigator: TabNavigator instance to open tabs
            
        Returns:
            Weight in kg or None
        """
        # Open Bestellinformation tab
        if not tab_navigator.open_bestellinformation_tab():
            return None
        
        # Find weight in tables
        try:
            tables = self.driver.find_elements(By.XPATH, "//table")
            
            for tbl in tables:
                try:
                    rows = tbl.find_elements(By.XPATH, ".//tr")
                    for row in rows:
                        cells = row.find_elements(By.XPATH, ".//td|.//th")
                        if len(cells) >= 2:
                            key = (cells[0].text or "").strip().lower()
                            value = (cells[1].text or "").strip()
                            
                            if any(w in key for w in ["gewicht", "weight"]):
                                weight = self._parse_weight(value)
                                if weight:
                                    self.logger.info(f"✅ Extracted weight: {weight} kg")
                                    return weight
                except:
                    continue
        except Exception as e:
            self.logger.warning(f"Error extracting weight: {e}")
        
        return None
    
    def _parse_weight(self, value: str) -> float | None:
        """Parse weight value from string"""
        try:
            # Clean value
            v = value.lower().replace("\u202f", " ").replace("&nbsp;", " ")
            
            # Try to extract number with kg unit
            m = re.search(r"([0-9]+(?:[.,][0-9]+)?)\s*kg", v)
            if m:
                num = m.group(1).replace(",", ".")
                return float(num)
            
            # Try any number
            m2 = re.search(r"([0-9]+(?:[.,][0-9]+)?)", value.replace(",", "."))
            if m2:
                return float(m2.group(1))
        except:
            pass
        
        return None