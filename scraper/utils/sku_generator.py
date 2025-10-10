"""
SKU Generator - Generate unique, Shopify-friendly SKUs
"""
import re
import unicodedata


class SKUGenerator:
    """Generate unique SKUs for products"""
    
    def __init__(self):
        self._seen_skus = set()
    
    def generate(self, raw: str | None, fallback: str) -> str:
        """
        Generate Shopify-friendly SKU (<=64 chars, unique per run)
        
        Args:
            raw: Raw article number or identifier
            fallback: Fallback string if raw is empty
            
        Returns:
            Unique SKU string
        """
        base = (raw or "").strip() or fallback
        
        # Normalize Unicode
        t = unicodedata.normalize("NFKD", base)
        t = "".join(c for c in t if not unicodedata.combining(c))
        
        # Replace separators
        t = t.replace("\\", "-").replace("/", "-")
        t = t.replace(" ", "-").replace(",", ".")
        
        # Remove invalid characters
        t = re.sub(r"[^A-Za-z0-9._-]+", "-", t)
        
        # Clean up multiple dashes
        t = re.sub(r"-{2,}", "-", t).strip("-").upper() or "SKU"
        
        # Truncate if too long
        if len(t) > 64:
            t = t[:64].rstrip("-")
        
        # Ensure uniqueness
        sku = t
        n = 1
        while sku in self._seen_skus:
            suffix = f"-{n}"
            sku = (t[:(64 - len(suffix))].rstrip("-")) + suffix
            n += 1
        
        self._seen_skus.add(sku)
        return sku
    
    def reset(self):
        """Reset seen SKUs (call at start of new scraping session)"""
        self._seen_skus.clear()