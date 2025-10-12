# scraper/persistence/upload_tracker.py
"""
Upload Tracker - Persistent log of uploaded products to prevent duplicates
"""
import os
import json
import threading
from pathlib import Path
from datetime import datetime
from utils.logger import get_logger


class UploadTracker:
    """
    Tracks uploaded products to prevent duplicates.
    Uses JSON file for persistence across scraping sessions.
    """
    
    def __init__(self, tracker_path="data/upload_tracker.json"):
        self.tracker_path = Path(tracker_path)
        self.logger = get_logger(__name__)
        self._lock = threading.Lock()
        self._uploaded = {}  # {sku: {upload_info}}
        self._load_tracker()
        
    
    def _load_tracker(self):
        """Load upload history from file"""
        try:
            if self.tracker_path.exists():
                with open(self.tracker_path, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    self._uploaded = data.get('uploaded', {})
                    self.logger.info(f"📂 Loaded {len(self._uploaded)} upload records")
            else:
                self.logger.info("📄 Creating new upload tracker")
                self._save_tracker()
        except Exception as e:
            self.logger.error(f"Failed to load upload tracker: {e}")
            self._uploaded = {}
    
    def _save_tracker(self):
        """Save upload history to file"""
        try:
            os.makedirs(self.tracker_path.parent, exist_ok=True)
            
            data = {
                'version': '1.0',
                'last_updated': datetime.now().isoformat(),
                'total_uploads': len(self._uploaded),
                'uploaded': self._uploaded
            }
            
            with open(self.tracker_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            self.logger.debug(f"💾 Saved upload tracker ({len(self._uploaded)} records)")
        except Exception as e:
            self.logger.error(f"Failed to save upload tracker: {e}")
    
    def is_uploaded(self, sku: str = None, article_number: str = None, 
                    product_url: str = None) -> bool:
        """
        Check if product is already uploaded.
        Checks by SKU (primary), article_number (secondary), or URL (tertiary)
        """
        with self._lock:
            # Check by SKU (most reliable)
            if sku and sku in self._uploaded:
                return True
            
            # Check by article number
            if article_number:
                for record in self._uploaded.values():
                    if record.get('article_number') == article_number:
                        return True
            
            # Check by URL (canonicalized)
            if product_url:
                clean_url = self._canonicalize_url(product_url)
                for record in self._uploaded.values():
                    if record.get('product_url') == clean_url:
                        return True
            
            return False
    
    def mark_uploaded(self, product_data: dict, shopify_product_id: int = None):
        """
        Mark product as uploaded.
        
        Args:
            product_data: Product dictionary with sku, article_number, etc.
            shopify_product_id: Shopify product ID (optional)
        """
        try:
            sku = product_data.get('sku') or \
                  product_data.get('article_number') or \
                  f"UNKNOWN_{int(datetime.now().timestamp())}"
            
            with self._lock:
                self._uploaded[sku] = {
                    'sku': sku,
                    'article_number': product_data.get('article_number'),
                    'name': product_data.get('name'),
                    'product_url': self._canonicalize_url(
                        product_data.get('product_url', '')
                    ),
                    'shopify_product_id': shopify_product_id,
                    'uploaded_at': datetime.now().isoformat(),
                    'category': product_data.get('category'),
                    'applied_filter': product_data.get('applied_filter')
                }
                
                # Save after every upload
                self._save_tracker()
                
                self.logger.info(f"✅ Marked as uploaded: {sku}")
        except Exception as e:
            self.logger.error(f"Failed to mark upload: {e}")
    
    def get_upload_stats(self) -> dict:
        """Get upload statistics"""
        with self._lock:
            return {
                'total_uploaded': len(self._uploaded),
                'by_category': self._count_by_field('category'),
                'by_filter': self._count_by_field('applied_filter')
            }
    
    def _count_by_field(self, field: str) -> dict:
        """Count uploads by a specific field"""
        counts = {}
        for record in self._uploaded.values():
            value = record.get(field, 'Unknown')
            counts[value] = counts.get(value, 0) + 1
        return counts
    
    @staticmethod
    def _canonicalize_url(url: str) -> str:
        """Canonicalize URL (remove query params, trailing slash)"""
        if not url:
            return ""
        return url.split('?')[0].rstrip('/')
    
    def clear_history(self):
        """Clear all upload history (use with caution!)"""
        with self._lock:
            self._uploaded.clear()
            self._save_tracker()
            self.logger.warning("🗑️  Upload history cleared")
    
    def export_uploaded_list(self, filepath: str):
        """Export uploaded products list to file"""
        try:
            with self._lock:
                data = list(self._uploaded.values())
            
            with open(filepath, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            self.logger.info(f"📤 Exported {len(data)} uploads to {filepath}")
        except Exception as e:
            self.logger.error(f"Failed to export uploads: {e}")

    