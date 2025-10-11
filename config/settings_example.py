# config/settings_example.py
'''
Example settings for chunked scraping
Copy these settings to your actual settings.py file
'''

import os

class AppSettings:
    def __init__(self):
        # ========== Existing Settings ==========
        # (Keep your existing settings here)
        
        # ========== NEW: Chunked Scraping Settings ==========
        
        # Chunk size - how many products to scrape before uploading
        self.chunk_size = 20
        
        # Auto-upload after each chunk
        self.auto_upload_chunks = True
        
        # Upload tracker file path
        self.upload_tracker_path = "data/upload_tracker.json"
        
        # Database path (for variant tracking)
        self.scraper_db_path = "data/wilo_scraper.db"
        
        # Resume state path
        self.resume_path = "logs/.wilo_resume.json"
        
        # ========== Shopify Configuration ==========
        # Required for auto-upload functionality
        
        self.shopify_shop_url = os.getenv(
            'SHOPIFY_SHOP_URL', 
            ''  # e.g., 'yourshop.myshopify.com'
        )
        
        self.shopify_access_token = os.getenv(
            'SHOPIFY_ACCESS_TOKEN',
            ''  # Admin API token
        )
        
        # ========== Browser Settings ==========
        # (Your existing browser settings)
        
        self.headless_mode = False
        self.no_focus = False
        self.background = False
        self.page_load_delay = 2
        self.browser_timeout = 30
