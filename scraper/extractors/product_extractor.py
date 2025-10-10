"""
Product Extractor - Extract card data from catalog listings
"""
from selenium.webdriver.common.by import By
from utils.logger import get_logger


class ProductExtractor:
    """Extract product data from catalog cards"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def extract_card_data(self, card, index: int) -> dict:
        """
        Extract basic data from product card
        
        Args:
            card: WebElement for card
            index: Card index
            
        Returns:
            dict with card data
        """
        try:
            product_name = f"Product {index + 1}"
            image_url = self._extract_card_image(card)
            product_link = self._extract_card_link(card)
            
            return {
                'name': product_name,
                'card_image_url': image_url,
                'product_link': product_link,
                'card_index': index,
            }
        except Exception as e:
            self.logger.error(f"Failed to extract card data: {e}")
            return {
                'name': f"Product {index + 1}",
                'card_image_url': '',
                'product_link': '',
                'card_index': index,
            }
    
    def _extract_card_image(self, card) -> str:
        """Extract image URL from card"""
        try:
            img_element = card.find_element(By.XPATH, ".//img")
            img_src = img_element.get_attribute('src')
            
            if img_src:
                if img_src.startswith('//'):
                    return f"https:{img_src}"
                elif img_src.startswith('/'):
                    return f"https://wilo.com{img_src}"
                else:
                    return img_src
        except:
            self.logger.debug("Could not find image in card")
        
        return ""
    
    def _extract_card_link(self, card) -> str:
        """Extract product link from card"""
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
                        return f"https://wilo.com{href}"
                    else:return href
            except:
                continue
        
        return ""
    
    def extract_h1_product_name(self) -> str:
        """Extract product name from H1 on detail page"""
        try:
            h1_element = self.driver.find_element(By.XPATH, "//h1[@class='m-0']")
            name = h1_element.text.strip()
            self.logger.info(f"Extracted H1: {name}")
            return name
        except Exception as e:
            self.logger.warning(f"Could not extract H1: {e}")
            return "Wilo Product"