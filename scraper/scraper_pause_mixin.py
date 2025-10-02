# scraper/scraper_pause_mixin.py
"""
Mixin to add pause/resume functionality to the catalog scraper.
Add this to wilo_catalog_scraper.py by inheriting from PauseResumeMixin.
"""

import time
import threading


class PauseResumeMixin:
    """Mixin to add pause/resume functionality to scrapers"""
    
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._paused = False
        self._pause_lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Initially not paused
    
    def pause(self):
        """Pause the scraping operation"""
        with self._pause_lock:
            if not self._paused:
                self._paused = True
                self._pause_event.clear()
                if self.progress_callback:
                    self.progress_callback("⏸️ Paused - waiting to resume...")
    
    def resume(self):
        """Resume the scraping operation"""
        with self._pause_lock:
            if self._paused:
                self._paused = False
                self._pause_event.set()
                if self.progress_callback:
                    self.progress_callback("▶️ Resumed scraping...")
    
    def check_pause(self):
        """Check if paused and wait until resumed. Call this in loops."""
        if self._paused:
            if self.progress_callback:
                self.progress_callback("⏸️ Paused - click Resume to continue")
            self._pause_event.wait()  # Block until resume() is called
    
    def is_paused(self):
        """Check if currently paused"""
        return self._paused


# ==============================================================================
# INTEGRATION INSTRUCTIONS FOR wilo_catalog_scraper.py:
# ==============================================================================
#
# 1. Add import at top:
#    from scraper.scraper_pause_mixin import PauseResumeMixin
#
# 2. Modify class definition:
#    class WiloCatalogScraper(PauseResumeMixin):  # Add mixin
#
# 3. Update __init__ to call super:
#    def __init__(self, settings):
#        super().__init__()  # Initialize mixin
#        self.settings = settings
#        # ... rest of init
#
# 4. Add pause checks in your main loops:
#
#    In extract_products_from_cards(), add at the top of the while loop:
#        while True:
#            self.check_pause()  # <-- Add this
#            if not self.is_running:
#                break
#            # ... rest of loop
#
#    In extract_product_page_details(), add in the variants loop:
#        for idx in range(start_row, total_rows):
#            self.check_pause()  # <-- Add this
#            try:
#                # ... rest of loop
#
# ==============================================================================


# Example of how to integrate into WiloCatalogScraper:

"""
# At the top of wilo_catalog_scraper.py:
from scraper.scraper_pause_mixin import PauseResumeMixin

# Change class definition:
class WiloCatalogScraper(PauseResumeMixin):
    def __init__(self, settings):
        super().__init__()  # Initialize mixin first
        self.settings = settings
        self.browser_manager = BrowserManager(settings)
        self.logger = get_logger(__name__)
        self.is_running = False
        # ... rest of __init__

# In extract_products_from_cards():
def extract_products_from_cards(self, max_products, start_card_index=0):
    try:
        driver = self.browser_manager.get_driver()
        wait = WebDriverWait(driver, 15)
        
        time.sleep(5)
        
        all_products = []
        i = int(start_card_index)
        processed = 0
        unlimited = (max_products is None) or (int(max_products) <= 0)
        
        while True:
            self.check_pause()  # <-- ADD THIS CHECK
            
            if not self.is_running:
                break
            if (not unlimited) and (processed >= int(max_products)):
                break
            
            # ... rest of loop

# In extract_product_page_details() variant loop:
for idx in range(start_row, total_rows):
    try:
        self.check_pause()  # <-- ADD THIS CHECK
        
        # ... rest of variant processing
"""