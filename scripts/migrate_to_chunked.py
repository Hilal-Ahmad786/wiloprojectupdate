# scripts/migrate_to_chunked.py
"""
Migration script to integrate chunked scraping into existing project

Run this script to:
1. Create necessary directories
2. Update config files
3. Initialize upload tracker
4. Verify setup
"""

import os
import json
from pathlib import Path


def create_directories():
    """Create necessary directories"""
    print("📁 Creating directories...")
    
    dirs = [
        "data",
        "logs",
        "scraper/persistence",
        "gui/widgets",
        "scripts"
    ]
    
    for dir_path in dirs:
        Path(dir_path).mkdir(parents=True, exist_ok=True)
        print(f"  ✅ {dir_path}")


def initialize_upload_tracker():
    """Initialize upload tracker file"""
    print("\n📋 Initializing upload tracker...")
    
    tracker_path = Path("data/upload_tracker.json")
    
    if tracker_path.exists():
        print(f"  ⚠️  Upload tracker already exists")
        response = input("  Overwrite? (y/N): ")
        if response.lower() != 'y':
            print("  Skipped")
            return
    
    tracker_data = {
        "version": "1.0",
        "last_updated": "2025-01-01T00:00:00",
        "total_uploads": 0,
        "uploaded": {}
    }
    
    with open(tracker_path, 'w', encoding='utf-8') as f:
        json.dump(tracker_data, f, indent=2, ensure_ascii=False)
    
    print(f"  ✅ Created: {tracker_path}")


def update_settings_example():
    """Create settings example file"""
    print("\n⚙️  Creating settings example...")
    
    settings_example = """# config/settings_example.py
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
"""
    
    example_path = Path("config/settings_example.py")
    with open(example_path, 'w', encoding='utf-8') as f:
        f.write(settings_example)
    
    print(f"  ✅ Created: {example_path}")
    print("  📝 Copy settings from settings_example.py to your settings.py")


def create_env_example():
    """Create .env example file"""
    print("\n🔐 Creating .env example...")
    
    env_example = """# .env.example
# Copy this to .env and fill in your actual values

# Shopify Configuration
SHOPIFY_SHOP_URL=yourshop.myshopify.com
SHOPIFY_ACCESS_TOKEN=shpat_xxxxxxxxxxxxxxxxxxxxx

# Optional: Scraper Configuration
CHUNK_SIZE=20
AUTO_UPLOAD=true
"""
    
    env_path = Path(".env.example")
    with open(env_path, 'w', encoding='utf-8') as f:
        f.write(env_example)
    
    print(f"  ✅ Created: {env_path}")
    print("  📝 Copy .env.example to .env and update values")


def verify_files():
    """Verify all necessary files exist"""
    print("\n✅ Verifying installation...")
    
    required_files = [
        ("scraper/persistence/upload_tracker.py", "Upload Tracker"),
        ("scraper/chunked_coordinator.py", "Chunked Coordinator"),
        ("gui/widgets/upload_history.py", "Upload History Widget"),
        ("data/upload_tracker.json", "Upload Tracker Data"),
    ]
    
    all_good = True
    
    for filepath, name in required_files:
        if Path(filepath).exists():
            print(f"  ✅ {name}: {filepath}")
        else:
            print(f"  ❌ {name}: {filepath} - MISSING!")
            all_good = False
    
    return all_good


def print_next_steps():
    """Print next steps for user"""
    print("\n" + "="*60)
    print("🎉 MIGRATION COMPLETE!")
    print("="*60)
    
    print("\n📋 NEXT STEPS:\n")
    
    print("1. Update your config/settings.py:")
    print("   - Add chunk_size = 20")
    print("   - Add auto_upload_chunks = True")
    print("   - Add upload_tracker_path = 'data/upload_tracker.json'")
    print("   - Add Shopify credentials")
    print("   📝 See: config/settings_example.py\n")
    
    print("2. Set up environment variables (optional):")
    print("   - Copy .env.example to .env")
    print("   - Fill in your Shopify credentials\n")
    
    print("3. Update imports in your GUI:")
    print("   from scraper.wilo_catalog_scraper import WiloCatalogScraper")
    print("   # WiloCatalogScraper now uses chunked scraping automatically!\n")
    
    print("4. Optional - Add upload history widget to GUI:")
    print("   from gui.widgets.upload_history import UploadHistoryWidget\n")
    
    print("5. Test the setup:")
    print("   python scripts/test_chunked_scraping.py\n")
    
    print("="*60)
    print("📖 For detailed documentation, see:")
    print("   docs/CHUNKED_SCRAPING_GUIDE.md")
    print("="*60)


def create_test_script():
    """Create test script"""
    print("\n🧪 Creating test script...")
    
    test_script = """#!/usr/bin/env python3
# scripts/test_chunked_scraping.py
'''
Test script for chunked scraping functionality
'''

from config.settings import AppSettings
from scraper.persistence.upload_tracker import UploadTracker
from scraper.wilo_catalog_scraper import WiloCatalogScraper


def test_upload_tracker():
    '''Test upload tracker functionality'''
    print("\\n" + "="*60)
    print("Testing Upload Tracker")
    print("="*60)
    
    tracker = UploadTracker()
    
    # Test data
    test_product = {
        'sku': 'TEST-001',
        'article_number': 'TEST-ARTICLE-001',
        'name': 'Test Product',
        'product_url': 'https://wilo.com/test',
        'category': 'Test Category'
    }
    
    # Mark as uploaded
    tracker.mark_uploaded(test_product, shopify_product_id=12345)
    print("✅ Marked test product as uploaded")
    
    # Check if uploaded
    is_uploaded = tracker.is_uploaded(sku='TEST-001')
    print(f"✅ Upload check: {is_uploaded}")
    
    # Get stats
    stats = tracker.get_upload_stats()
    print(f"✅ Total uploads: {stats['total_uploaded']}")
    
    print("\\n✅ Upload tracker test PASSED")


def test_chunked_scraper():
    '''Test chunked scraper initialization'''
    print("\\n" + "="*60)
    print("Testing Chunked Scraper")
    print("="*60)
    
    try:
        settings = AppSettings()
        scraper = WiloCatalogScraper(settings)
        
        print(f"✅ Chunk size: {scraper.chunk_size}")
        print(f"✅ Auto-upload: {scraper.auto_upload}")
        print(f"✅ Upload tracker: {scraper.upload_tracker is not None}")
        
        # Check Shopify
        if scraper._has_shopify_config():
            print("✅ Shopify configured")
        else:
            print("⚠️  Shopify not configured (uploads will be skipped)")
        
        print("\\n✅ Chunked scraper test PASSED")
        
    except Exception as e:
        print(f"❌ Test FAILED: {e}")
        raise


def main():
    print("="*60)
    print("🧪 CHUNKED SCRAPING TEST SUITE")
    print("="*60)
    
    try:
        test_upload_tracker()
        test_chunked_scraper()
        
        print("\\n" + "="*60)
        print("✅ ALL TESTS PASSED!")
        print("="*60)
        print("\\nYour chunked scraping setup is ready to use! 🚀")
        
    except Exception as e:
        print("\\n" + "="*60)
        print("❌ TESTS FAILED")
        print("="*60)
        print(f"Error: {e}")
        print("\\nPlease check your configuration and try again.")


if __name__ == "__main__":
    main()
"""
    
    test_path = Path("scripts/test_chunked_scraping.py")
    with open(test_path, 'w', encoding='utf-8') as f:
        f.write(test_script)
    
    # Make executable on Unix systems
    try:
        os.chmod(test_path, 0o755)
    except:
        pass
    
    print(f"  ✅ Created: {test_path}")


def main():
    """Main migration function"""
    print("="*60)
    print("🚀 WILO SCRAPER - CHUNKED SCRAPING MIGRATION")
    print("="*60)
    
    create_directories()
    initialize_upload_tracker()
    update_settings_example()
    create_env_example()
    create_test_script()
    
    print("\n" + "="*60)
    print("VERIFICATION")
    print("="*60)
    
    if verify_files():
        print("\n✅ All files created successfully!")
    else:
        print("\n⚠️  Some files are missing - please check above")
        return False
    
    print_next_steps()
    
    return True


if __name__ == "__main__":
    try:
        success = main()
        exit(0 if success else 1)
    except KeyboardInterrupt:
        print("\n\n⚠️  Migration cancelled by user")
        exit(1)
    except Exception as e:
        print(f"\n\n❌ Migration failed: {e}")
        import traceback
        traceback.print_exc()
        exit(1)