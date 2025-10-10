"""
Variant Extractor - Extract variant-specific data from table rows
"""
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.common.by import By
from utils.logger import get_logger


class VariantExtractor:
    """Extract variant information from product table rows"""
    
    def __init__(self):
        self.logger = get_logger(__name__)
    
    def extract_version_title(self, row: WebElement, idx: int) -> str:
        """Extract version/variant title from row"""
        try:
            # Try to get text from first cell
            cells = row.find_elements(By.XPATH, ".//td")
            if cells:
                text = cells[0].text.strip()
                if text:
                    return text
            
            # Fallback: use index
            return f"Variant {idx + 1}"
        except Exception as e:
            self.logger.debug(f"Could not extract version title: {e}")
            return f"Variant {idx + 1}"
    
    def extract_article_number(self, row: WebElement) -> str | None:
        """Extract Artikelnummer from row"""
        try:
            # Get all cells
            cells = row.find_elements(By.XPATH, ".//td")
            
            # Get headers to find Artikelnummer column
            table = row.find_element(By.XPATH, "./ancestor::table[1]")
            headers = table.find_elements(By.XPATH, ".//thead//th")
            
            # Find Artikelnummer column index
            artikel_idx = None
            for i, header in enumerate(headers):
                header_text = header.text.strip().lower()
                if "artikelnummer" in header_text or "artikel" in header_text:
                    artikel_idx = i
                    break
            
            if artikel_idx is None:
                self.logger.debug("No Artikelnummer column found")
                return None
            
            # Get value from that column
            if artikel_idx < len(cells):
                text = cells[artikel_idx].text.strip()
                if text:
                    return text
            
            return None
            
        except Exception as e:
            self.logger.debug(f"Could not extract Artikelnummer: {e}")
            return None
    
    def extract_variant_href(self, row: WebElement) -> str | None:
        """Extract variant page URL from row"""
        try:
            # Find link in first column
            link = row.find_element(By.XPATH, ".//td[1]//a[@href]")
            href = link.get_attribute("href")
            return href if href else None
        except Exception as e:
            self.logger.debug(f"Could not extract variant href: {e}")
            return None