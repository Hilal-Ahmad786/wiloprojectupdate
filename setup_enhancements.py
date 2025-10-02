#!/usr/bin/env python3
"""
Quick Setup Script - Apply All Enhancements
Automatically applies all the 5% remaining enhancements
"""

import sys
import os
from pathlib import Path
import shutil
from datetime import datetime

def backup_file(filepath):
    """Create backup of file before modifying"""
    if Path(filepath).exists():
        backup_path = f"{filepath}.backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
        shutil.copy2(filepath, backup_path)
        print(f"✅ Backed up: {filepath} -> {backup_path}")
        return True
    return False

def add_pause_to_scraper():
    """Add pause/resume functionality to scraper"""
    print("\n📝 Adding Pause/Resume to scraper...")
    
    scraper_file = Path('scraper/wilo_catalog_scraper.py')
    if not scraper_file.exists():
        print("❌ scraper/wilo_catalog_scraper.py not found")
        return False
    
    backup_file(scraper_file)
    
    with open(scraper_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already modified
    if 'def pause(self):' in content:
        print("⚠️  Pause/Resume already integrated")
        return True
    
    # Add threading import
    if 'import threading' not in content:
        content = content.replace(
            'from utils.logger import get_logger',
            'from utils.logger import get_logger\nimport threading'
        )
    
    # Add pause attributes to __init__
    init_addition = '''
        # Pause/Resume support
        self._paused = False
        self._pause_lock = threading.Lock()
        self._pause_event = threading.Event()
        self._pause_event.set()  # Initially not paused
'''
    
    if 'self.is_running = False' in content:
        content = content.replace(
            'self.is_running = False',
            f'self.is_running = False{init_addition}'
        )
    
    # Add pause methods (before test_navigation method)
    pause_methods = '''
    def pause(self):
        """Pause the scraping operation"""
        with self._pause_lock:
            if not self._paused:
                self._paused = True
                self._pause_event.clear()
                self.logger.info("⏸️ Scraper paused")
                if self.progress_callback:
                    self.progress_callback("⏸️ Paused - waiting to resume...")
    
    def resume(self):
        """Resume the scraping operation"""
        with self._pause_lock:
            if self._paused:
                self._paused = False
                self._pause_event.set()
                self.logger.info("▶️ Scraper resumed")
                if self.progress_callback:
                    self.progress_callback("▶️ Resumed scraping...")
    
    def check_pause(self):
        """Check if paused and wait until resumed"""
        if self._paused:
            if self.progress_callback:
                self.progress_callback("⏸️ Paused - click Resume to continue")
            self._pause_event.wait()
    
    def is_paused_state(self):
        """Check if currently paused"""
        return self._paused

    '''
    
    if 'def test_navigation(self):' in content:
        content = content.replace(
            '    def test_navigation(self):',
            f'{pause_methods}    def test_navigation(self):'
        )
    
    # Add check_pause() calls in loops
    # In extract_products_from_cards
    content = content.replace(
        '            if not self.is_running:\n                break',
        '            self.check_pause()  # Pause check\n            \n            if not self.is_running:\n                break'
    )
    
    # In extract_product_page_details variant loop
    content = content.replace(
        '            for idx in range(start_row, total_rows):\n                try:',
        '            for idx in range(start_row, total_rows):\n                self.check_pause()  # Pause check\n                \n                try:'
    )
    
    # Write back
    with open(scraper_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("✅ Pause/Resume integrated into scraper")
    return True


def add_pause_button_to_controller():
    """Add pause button to scraper controller"""
    print("\n📝 Adding Pause button to controller...")
    
    controller_file = Path('gui/widgets/enhanced_scraper_controller.py')
    if not controller_file.exists():
        print("❌ enhanced_scraper_controller.py not found")
        return False
    
    backup_file(controller_file)
    
    with open(controller_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already modified
    if 'self.pause_button' in content:
        print("⚠️  Pause button already integrated")
        return True
    
    # Add pause button after stop button
    content = content.replace(
        'self.stop_button.grid(row=0, column=1, sticky="w", padx=(6, 0))',
        '''self.stop_button.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.pause_button = ttk.Button(buttons, text="⏸️ Pause", command=self.toggle_pause, state="disabled")
        self.pause_button.grid(row=0, column=2, sticky="w", padx=(6, 0))'''
    )
    
    # Enable pause button in start_scraping
    content = content.replace(
        'self.stop_button.configure(state="normal")',
        '''self.stop_button.configure(state="normal")
            self.pause_button.configure(state="normal")'''
    )
    
    # Disable pause button in _reset_ui
    content = content.replace(
        'self.stop_button.configure(state="disabled")',
        '''self.stop_button.configure(state="disabled")
        self.pause_button.configure(state="disabled", text="⏸️ Pause")'''
    )
    
    # Add toggle_pause method before stop method
    toggle_method = '''
    def toggle_pause(self):
        """Toggle pause/resume state"""
        try:
            if not self.catalog_scraper:
                return
            
            if not hasattr(self.catalog_scraper, 'is_paused_state'):
                messagebox.showwarning("Not Supported", "Pause/resume requires scraper update")
                return
            
            if self.catalog_scraper.is_paused_state():
                self.catalog_scraper.resume()
                self.pause_button.configure(text="⏸️ Pause")
                self.status_var.set("▶️ Resumed scraping...")
            else:
                self.catalog_scraper.pause()
                self.pause_button.configure(text="▶️ Resume")
                self.status_var.set("⏸️ Paused - Click Resume to continue")
        except Exception as e:
            messagebox.showerror("Error", f"Pause/resume failed: {e}")

'''
    
    if 'def stop_scraping(self):' in content:
        content = content.replace(
            '    def stop_scraping(self):',
            f'{toggle_method}    def stop_scraping(self):'
        )
    
    with open(controller_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("✅ Pause button integrated into controller")
    return True


def add_shopify_db_tracking():
    """Add DB tracking to Shopify uploads"""
    print("\n📝 Adding DB tracking to Shopify uploads...")
    
    shopify_file = Path('gui/widgets/shopify_config.py')
    if not shopify_file.exists():
        print("❌ shopify_config.py not found")
        return False
    
    backup_file(shopify_file)
    
    with open(shopify_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Check if already modified
    if '_mark_uploaded_in_db' in content:
        print("⚠️  DB tracking already integrated")
        return True
    
    # Add imports
    if 'import sqlite3' not in content:
        content = content.replace(
            'import requests',
            'import requests\nimport sqlite3\nfrom pathlib import Path'
        )
    
    # Add call in _upload_worker
    content = content.replace(
        '''successful.append({'product': product, 'shopify_id': result['id']})
                    print(f"SUCCESS: {product.get('name')} (ID: {result['id']})")''',
        '''shopify_id = result['id']
                    successful.append({'product': product, 'shopify_id': shopify_id})
                    print(f"SUCCESS: {product.get('name')} (ID: {shopify_id})")
                    
                    # Mark as uploaded in database
                    self._mark_uploaded_in_db(product, shopify_id)'''
    )
    
    # Add _mark_uploaded_in_db method before get_settings
    tracking_method = '''
    def _mark_uploaded_in_db(self, product, shopify_product_id):
        """Mark product as uploaded in the scraper database"""
        try:
            sku = product.get('sku')
            article_number = product.get('article_number')
            product_url = product.get('product_url', '')
            
            if not (sku or article_number or product_url):
                return
            
            db_path = getattr(self.settings, 'scraper_db_path', 'data/wilo_scraper.db')
            
            if not Path(db_path).exists():
                print(f"⚠️ Database not found at {db_path}")
                return
            
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            
            if sku:
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE sku=?",
                    (str(shopify_product_id), sku)
                )
                if cur.rowcount > 0:
                    print(f"✅ Marked SKU '{sku}' as uploaded (Shopify ID: {shopify_product_id})")
            
            if article_number and (not sku or cur.rowcount == 0):
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE article_number=?",
                    (str(shopify_product_id), article_number)
                )
                if cur.rowcount > 0:
                    print(f"✅ Marked article '{article_number}' as uploaded")
            
            if product_url and cur.rowcount == 0:
                clean_url = product_url.split('?')[0]
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE variant_url=?",
                    (str(shopify_product_id), clean_url)
                )
                if cur.rowcount > 0:
                    print(f"✅ Marked URL as uploaded")
            
            conn.commit()
            conn.close()
            
        except Exception as e:
            print(f"⚠️ Could not mark product as uploaded in DB: {e}")

'''
    
    if 'def get_settings(self):' in content:
        content = content.replace(
            '    def get_settings(self):',
            f'{tracking_method}    def get_settings(self):'
        )
    
    with open(shopify_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("✅ DB tracking integrated into Shopify uploads")
    return True


def main():
    """Run setup"""
    print("╔═══════════════════════════════════════════════════════════════════╗")
    print("║                                                                   ║")
    print("║          WILO SCRAPER - QUICK ENHANCEMENT SETUP                  ║")
    print("║                                                                   ║")
    print("║          Applying remaining 5% enhancements...                   ║")
    print("║                                                                   ║")
    print("╚═══════════════════════════════════════════════════════════════════╝\n")
    
    # Check we're in project root
    if not Path('main.py').exists():
        print("❌ Please run from project root directory")
        return 1
    
    print("📂 Project root detected")
    
    # Apply enhancements
    success_count = 0
    
    if add_pause_to_scraper():
        success_count += 1
    
    if add_pause_button_to_controller():
        success_count += 1
    
    if add_shopify_db_tracking():
        success_count += 1
    
    # Summary
    print("\n" + "="*70)
    if success_count == 3:
        print("✅ All enhancements applied successfully!")
        print("\n📋 Next steps:")
        print("  1. Run validation: python test_project.py")
        print("  2. Start application: python main.py")
        return 0
    else:
        print(f"⚠️  Applied {success_count}/3 enhancements")
        print("Some enhancements were skipped (already applied or files not found)")
        print("\nRun validation to check status: python test_project.py")
        return 0


if __name__ == "__main__":
    sys.exit(main())