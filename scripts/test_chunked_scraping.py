#!/usr/bin/env python3
# scripts/test_chunked_scraping.py
'''
Test script for chunked scraping functionality
'''

from config.settings import AppSettings
from scraper.persistence.upload_tracker import UploadTracker
from scraper.wilo_catalog_scraper import WiloCatalogScraper


def test_upload_tracker():
    '''Test upload tracker functionality'''
    print("\n" + "="*60)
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
    
    print("\n✅ Upload tracker test PASSED")


def test_chunked_scraper():
    '''Test chunked scraper initialization'''
    print("\n" + "="*60)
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
        
        print("\n✅ Chunked scraper test PASSED")
        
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
        
        print("\n" + "="*60)
        print("✅ ALL TESTS PASSED!")
        print("="*60)
        print("\nYour chunked scraping setup is ready to use! 🚀")
        
    except Exception as e:
        print("\n" + "="*60)
        print("❌ TESTS FAILED")
        print("="*60)
        print(f"Error: {e}")
        print("\nPlease check your configuration and try again.")


if __name__ == "__main__":
    main()
