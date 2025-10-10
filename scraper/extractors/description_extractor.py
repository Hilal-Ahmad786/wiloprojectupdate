"""
Description Extractor - Extract product descriptions
"""
import re
from selenium.webdriver.common.by import By
from utils.logger import get_logger


class DescriptionExtractor:
    """Extract product descriptions"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def extract_short_description(self, product_name: str = "") -> str:
        """Extract short description with filtering"""
        short_desc_selectors = [
            "//div[@class='pl-md-8 col']//h3",
            "//div[@class='pl-md-8 col']//div//p",
            "//div[contains(@class, 'pl-md-8')]//h3",
            "//div[contains(@class, 'pl-md-8')]//p",
        ]
        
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
        
        parts = []
        seen = set()
        
        for selector in short_desc_selectors:
            try:
                elements = self.driver.find_elements(By.XPATH, selector)
                for elem in elements:
                    text = (elem.text or "").strip()
                    
                    if text and len(text) > 15:
                        text_lower = text.lower()
                        
                        # Filter unwanted content
                        should_skip = False
                        
                        if product_name and text_lower.startswith(
                            product_name.lower().split()[0]
                        ):
                            should_skip = True
                        
                        for pattern in skip_patterns:
                            if pattern in text_lower:
                                should_skip = True
                                break
                        
                        if text.startswith('(') and text.endswith(')'):
                            should_skip = True
                        
                        if not should_skip and text not in seen:
                            parts.append(text)
                            seen.add(text)
            except:
                continue
        
        description = " ".join(parts)
        description = re.sub(r'\s+', ' ', description).strip()
        
        # Remove product name from beginning
        if product_name and description.lower().startswith(product_name.lower()):
            description = description[len(product_name):].strip()
        
        self.logger.info(
            f"Extracted short description: {len(description)} characters"
        )
        return description
    
    def extract_long_description(self, product_name: str = "") -> str:
        """Extract long description with filtering"""
        long_desc_selectors = [
            "//div[contains(@class, 'text-module')]//div[contains(@class, 'text-wrapper')]//p",
            "//div[contains(@class, 'page-module')]//div[contains(@class, 'text-wrapper')]",
            "//div[contains(@class, 'text-wrapper')]//p",
        ]
        
        skip_patterns = [
            'über wilo',
            'wilo ist ein',
            'about wilo',
            'wilo is a leading',
            'empfohlene serviceleistungen',
            'recommended services',
        ]
        
        parts = []
        
        for selector in long_desc_selectors:
            try:
                elements = self.driver.find_elements(By.XPATH, selector)
                for elem in elements:
                    text = (elem.text or "").strip()
                    
                    if text and len(text) > 50:
                        text = re.sub(r'\s+', ' ', text)
                        text_lower = text.lower()
                        
                        should_skip = any(
                            pattern in text_lower for pattern in skip_patterns
                        )
                        
                        if product_name and text.strip() == product_name.strip():
                            should_skip = True
                        
                        if not should_skip and text not in parts:
                            parts.append(text)
            except:
                continue
        
        description = "\n\n".join(parts)
        self.logger.info(
            f"Extracted long description: {len(description)} characters"
        )
        return description
    
    def extract_advantages(self) -> list:
        """Extract product advantages list"""
        advantages_selectors = [
            "//div[@class='cl-your-advantages']//ul//li",
            "//div[contains(@class, 'cl-your-advantages')]//li",
            "//h3[contains(text(), 'Ihre Vorteile')]//following-sibling::div//li",
            "//h3[contains(text(), 'Your Advantages')]//following-sibling::div//li",
        ]
        
        advantages = []
        
        for selector in advantages_selectors:
            try:
                li_elements = self.driver.find_elements(By.XPATH, selector)
                if li_elements:
                    for li in li_elements:
                        text = (li.text or "").strip()
                        if text and len(text) > 15:
                            text = re.sub(r'\s+', ' ', text)
                            if text not in advantages:
                                advantages.append(text)
                    break
            except:
                continue
        
        self.logger.info(f"Extracted {len(advantages)} advantages")
        return advantages
    
    def build_full_description(self, short_desc: str, advantages: list,
                               long_desc: str, table_data: list = None,
                               product_name: str = "") -> str:
        """Build comprehensive HTML description"""
        html_parts = []
        
        # Add short description
        if short_desc:
            cleaned = self._clean_description_part(short_desc, product_name)
            if cleaned and len(cleaned) > 20:
                html_parts.append(f"<div class='product-intro'>{cleaned}</div>")
        
        # Add advantages
        if advantages:
            html_parts.append("<h3>Ihre Vorteile</h3>")
            html_parts.append("<ul>")
            for adv in advantages:
                if adv.strip() and len(adv.strip()) > 15:
                    html_parts.append(f"<li>{adv}</li>")
            html_parts.append("</ul>")
        
        # Add technical specifications
        if table_data:
            html_parts.append("<h3>Technische Spezifikationen</h3>")
            for table in table_data:
                title = table.get('title', '')
                rows = table.get('data', {})
                
                if title and rows:
                    html_parts.append(f"<h4>{title.strip()}</h4>")
                    html_parts.append("<ul>")
                    for key, value in rows.items():
                        if key.strip() and value.strip():
                            html_parts.append(
                                f"<li><strong>{key.strip()}:</strong> "
                                f"{value.strip()}</li>"
                            )
                    html_parts.append("</ul>")
        
        # Add long description
        if long_desc:
            paragraphs = long_desc.split('\n\n')
            for para in paragraphs:
                cleaned = self._clean_description_part(para.strip(), product_name)
                if cleaned and len(cleaned) > 20:
                    html_parts.append(f"<p>{cleaned}</p>")
        
        return "\n".join(html_parts)
    
    def _clean_description_part(self, text: str, product_name: str) -> str:
        """Clean description text"""
        # Remove product name from start
        if product_name and text.lower().startswith(product_name.lower()):
            text = text[len(product_name):].strip()
        
        # Remove metadata patterns
        text = re.sub(
            r'\(?\*?\*?(Application|Anwendung)\s*:.*?Product Type.*?\)?\*?\*?',
            '',
            text,
            flags=re.IGNORECASE
        )
        text = re.sub(
            r'\(?\*?\*?(Anwendung|Application)\s*:.*?\*?\*?\)?',
            '',
            text,
            flags=re.IGNORECASE
        )
        
        # Clean up spaces
        text = re.sub(r'\s+', ' ', text).strip()
        text = text.lstrip('-:.,').rstrip('-:.,').strip()
        
        return text