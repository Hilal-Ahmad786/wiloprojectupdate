#!/usr/bin/env python3
"""
Wilo Scraper - Complete Project Validator
Tests all components, configurations, and integrations

Run this script to verify your project is 100% configured correctly.
"""

import sys
import os
from pathlib import Path
import importlib
import sqlite3
import json

# Colors for terminal output
class Colors:
    GREEN = '\033[92m'
    RED = '\033[91m'
    YELLOW = '\033[93m'
    BLUE = '\033[94m'
    BOLD = '\033[1m'
    END = '\033[0m'

def print_header(text):
    print(f"\n{Colors.BOLD}{Colors.BLUE}{'='*70}{Colors.END}")
    print(f"{Colors.BOLD}{Colors.BLUE}{text.center(70)}{Colors.END}")
    print(f"{Colors.BOLD}{Colors.BLUE}{'='*70}{Colors.END}\n")

def print_success(text):
    print(f"{Colors.GREEN}✅ {text}{Colors.END}")

def print_error(text):
    print(f"{Colors.RED}❌ {text}{Colors.END}")

def print_warning(text):
    print(f"{Colors.YELLOW}⚠️  {text}{Colors.END}")

def print_info(text):
    print(f"{Colors.BLUE}ℹ️  {text}{Colors.END}")

# Test results tracking
results = {
    'passed': 0,
    'failed': 0,
    'warnings': 0
}

def test_result(passed, message):
    """Record test result"""
    if passed:
        results['passed'] += 1
        print_success(message)
    else:
        results['failed'] += 1
        print_error(message)
    return passed

def warning_result(message):
    """Record warning"""
    results['warnings'] += 1
    print_warning(message)


# ============================================================================
# TEST 1: Project Structure
# ============================================================================

def test_project_structure():
    print_header("TEST 1: Project Structure")
    
    required_files = [
        'main.py',
        'requirements.txt',
        'README.md',
        'config/__init__.py',
        'config/settings.py',
        'config/countries.py',
        'config/config.json',
        'gui/__init__.py',
        'gui/main_window.py',
        'gui/widgets/__init__.py',
        'gui/widgets/enhanced_scraper_controller.py',
        'gui/widgets/shopify_config.py',
        'gui/widgets/progress_tracker.py',
        'gui/widgets/results_table.py',
        'scraper/__init__.py',
        'scraper/browser_manager.py',
        'scraper/wilo_catalog_scraper.py',
        'utils/__init__.py',
        'utils/logger.py',
    ]
    
    optional_files = [
        'gui/main_window_enhanced.py',
        'scraper/scraper_pause_mixin.py',
    ]
    
    print("Checking required files...")
    for file_path in required_files:
        exists = Path(file_path).exists()
        test_result(exists, f"Required: {file_path}")
    
    print("\nChecking optional enhanced files...")
    for file_path in optional_files:
        exists = Path(file_path).exists()
        if exists:
            print_success(f"Optional: {file_path}")
        else:
            warning_result(f"Missing optional: {file_path}")
    
    print("\nChecking directories...")
    required_dirs = ['config', 'gui', 'scraper', 'utils', 'data', 'logs']
    for dir_path in required_dirs:
        exists = Path(dir_path).exists()
        test_result(exists, f"Directory: {dir_path}/")


# ============================================================================
# TEST 2: Python Dependencies
# ============================================================================

def test_dependencies():
    print_header("TEST 2: Python Dependencies")
    
    required_modules = [
        ('selenium', 'Selenium WebDriver'),
        ('requests', 'HTTP Requests'),
        ('bs4', 'BeautifulSoup4'),
        ('tkinter', 'GUI Framework'),
    ]
    
    for module_name, description in required_modules:
        try:
            importlib.import_module(module_name)
            test_result(True, f"{description} ({module_name})")
        except ImportError:
            test_result(False, f"{description} ({module_name}) - Run: pip install {module_name}")


# ============================================================================
# TEST 3: Configuration Files
# ============================================================================

def test_configuration():
    print_header("TEST 3: Configuration")
    
    # Test config.json
    print("Checking config.json...")
    try:
        with open('config/config.json', 'r') as f:
            config = json.load(f)
        
        test_result('shopify' in config, "Config has 'shopify' section")
        test_result('scraping' in config, "Config has 'scraping' section")
        test_result('database' in config, "Config has 'database' section")
        
        if config.get('shopify', {}).get('shop_url') == 'your-shop.myshopify.com':
            warning_result("Shopify URL not configured (still default)")
        else:
            print_success(f"Shopify URL: {config.get('shopify', {}).get('shop_url')}")
        
        if config.get('shopify', {}).get('access_token') == 'your_access_token_here':
            warning_result("Shopify token not configured (still default)")
        else:
            print_success("Shopify access token: Configured")
            
    except Exception as e:
        test_result(False, f"config.json validation failed: {e}")
    
    # Test settings.py
    print("\nChecking settings.py...")
    try:
        from config.settings import AppSettings
        settings = AppSettings()
        test_result(True, "AppSettings loads successfully")
        test_result(hasattr(settings, 'shopify'), "Settings has shopify config")
        test_result(hasattr(settings, 'scraping'), "Settings has scraping config")
    except Exception as e:
        test_result(False, f"Settings import failed: {e}")


# ============================================================================
# TEST 4: Database Setup
# ============================================================================

def test_database():
    print_header("TEST 4: Database")
    
    db_path = 'data/wilo_scraper.db'
    
    # Check if database exists
    db_exists = Path(db_path).exists()
    if db_exists:
        print_success(f"Database exists: {db_path}")
    else:
        print_info(f"Database will be created on first run: {db_path}")
    
    # If database exists, check schema
    if db_exists:
        try:
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            
            # Check for scraped_variants table
            cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='scraped_variants'")
            has_table = cur.fetchone() is not None
            test_result(has_table, "Table 'scraped_variants' exists")
            
            if has_table:
                # Check columns
                cur.execute("PRAGMA table_info(scraped_variants)")
                columns = [row[1] for row in cur.fetchall()]
                
                required_columns = ['variant_url', 'product_h1', 'sku', 'uploaded', 'shopify_product_id']
                for col in required_columns:
                    has_col = col in columns
                    test_result(has_col, f"Column '{col}' exists")
                
                # Get row count
                cur.execute("SELECT COUNT(*) FROM scraped_variants")
                count = cur.fetchone()[0]
                print_info(f"Database contains {count} scraped variants")
                
                # Get upload stats
                cur.execute("SELECT COUNT(*) FROM scraped_variants WHERE uploaded=1")
                uploaded = cur.fetchone()[0]
                print_info(f"Uploaded to Shopify: {uploaded} variants")
            
            conn.close()
            
        except Exception as e:
            test_result(False, f"Database check failed: {e}")


# ============================================================================
# TEST 5: Scraper Components
# ============================================================================

def test_scraper():
    print_header("TEST 5: Scraper Components")
    
    # Test browser manager
    try:
        from scraper.browser_manager import BrowserManager
        test_result(True, "BrowserManager imports successfully")
    except Exception as e:
        test_result(False, f"BrowserManager import failed: {e}")
    
    # Test catalog scraper
    try:
        from scraper.wilo_catalog_scraper import WiloCatalogScraper
        test_result(True, "WiloCatalogScraper imports successfully")
        
        # Check for pause/resume methods
        has_pause = hasattr(WiloCatalogScraper, 'pause')
        has_resume = hasattr(WiloCatalogScraper, 'resume')
        has_check = hasattr(WiloCatalogScraper, 'check_pause')
        
        if has_pause and has_resume and has_check:
            print_success("Pause/Resume functionality: Integrated")
        else:
            warning_result("Pause/Resume functionality: Not integrated (optional)")
            
    except Exception as e:
        test_result(False, f"WiloCatalogScraper import failed: {e}")


# ============================================================================
# TEST 6: GUI Components
# ============================================================================

def test_gui():
    print_header("TEST 6: GUI Components")
    
    # Test main window
    try:
        from gui.main_window import MainWindow
        test_result(True, "MainWindow imports successfully")
    except Exception as e:
        test_result(False, f"MainWindow import failed: {e}")
    
    # Test enhanced window (optional)
    try:
        from gui.main_window_enhanced import MainWindowEnhanced
        print_success("MainWindowEnhanced: Available (Enhanced GUI active)")
    except ImportError:
        warning_result("MainWindowEnhanced: Not available (using standard GUI)")
    
    # Test widgets
    widgets = [
        ('enhanced_scraper_controller', 'EnhancedScraperController'),
        ('shopify_config', 'ShopifyConfig'),
        ('progress_tracker', 'ProgressTracker'),
        ('results_table', 'ResultsTable'),
    ]
    
    for module_name, class_name in widgets:
        try:
            module = importlib.import_module(f'gui.widgets.{module_name}')
            has_class = hasattr(module, class_name)
            test_result(has_class, f"Widget: {class_name}")
        except Exception as e:
            test_result(False, f"Widget {class_name}: {e}")


# ============================================================================
# TEST 7: Shopify Integration
# ============================================================================

def test_shopify():
    print_header("TEST 7: Shopify Integration")
    
    try:
        from gui.widgets.shopify_config import ShopifyConfig
        
        # Check for DB tracking method
        has_tracking = hasattr(ShopifyConfig, '_mark_uploaded_in_db')
        if has_tracking:
            print_success("Shopify upload DB tracking: Integrated")
        else:
            warning_result("Shopify upload DB tracking: Not integrated")
        
        test_result(True, "ShopifyConfig component available")
        
    except Exception as e:
        test_result(False, f"Shopify integration check failed: {e}")


# ============================================================================
# TEST 8: Logging System
# ============================================================================

def test_logging():
    print_header("TEST 8: Logging System")
    
    try:
        from utils.logger import get_logger, setup_logging, LogCapture
        
        test_result(True, "Logger utilities import successfully")
        
        # Test logger creation
        logger = get_logger("test")
        test_result(logger is not None, "Logger creation works")
        
        # Check logs directory
        logs_exist = Path('logs').exists()
        test_result(logs_exist, "Logs directory exists")
        
        # Check screenshots directory
        screenshots_exist = Path('logs/screenshots').exists() or Path('screenshots').exists()
        if screenshots_exist:
            print_success("Screenshots directory configured")
        else:
            print_info("Screenshots directory will be created on first use")
            
    except Exception as e:
        test_result(False, f"Logging system check failed: {e}")


# ============================================================================
# TEST 9: Countries Configuration
# ============================================================================

def test_countries():
    print_header("TEST 9: Countries Configuration")
    
    try:
        from config.countries import COUNTRIES, get_all_countries
        
        countries = get_all_countries()
        test_result(len(countries) >= 8, f"Countries configured: {len(countries)}")
        
        # Check a few key countries
        key_countries = ['germany', 'france', 'united_kingdom']
        for country in key_countries:
            has_country = country in COUNTRIES
            test_result(has_country, f"Country '{country}' configured")
            
    except Exception as e:
        test_result(False, f"Countries configuration check failed: {e}")


# ============================================================================
# TEST 10: Integration Completeness
# ============================================================================

def test_integration():
    print_header("TEST 10: Integration Completeness")
    
    integration_checks = []
    
    # Check 1: Enhanced GUI available
    try:
        from gui.main_window_enhanced import MainWindowEnhanced
        integration_checks.append(("Enhanced GUI", True))
    except:
        integration_checks.append(("Enhanced GUI", False))
    
    # Check 2: Pause/Resume in scraper
    try:
        from scraper.wilo_catalog_scraper import WiloCatalogScraper
        has_pause = hasattr(WiloCatalogScraper, 'pause')
        integration_checks.append(("Scraper Pause/Resume", has_pause))
    except:
        integration_checks.append(("Scraper Pause/Resume", False))
    
    # Check 3: Shopify DB tracking
    try:
        from gui.widgets.shopify_config import ShopifyConfig
        has_tracking = hasattr(ShopifyConfig, '_mark_uploaded_in_db')
        integration_checks.append(("Shopify DB Tracking", has_tracking))
    except:
        integration_checks.append(("Shopify DB Tracking", False))
    
    # Check 4: Database exists
    db_exists = Path('data/wilo_scraper.db').exists()
    integration_checks.append(("Database Initialized", db_exists))
    
    # Report integration status
    print("Integration Status:")
    for feature, status in integration_checks:
        if status:
            print_success(f"{feature}: Integrated")
        else:
            warning_result(f"{feature}: Not integrated")
    
    # Calculate completion percentage
    integrated = sum(1 for _, status in integration_checks if status)
    total = len(integration_checks)
    percentage = (integrated / total * 100) if total > 0 else 0
    
    print(f"\n{Colors.BOLD}Integration Completion: {percentage:.0f}%{Colors.END}")
    
    if percentage >= 100:
        print_success("All integrations complete! 🎉")
    elif percentage >= 75:
        print_warning("Most integrations complete (some optional features missing)")
    else:
        print_warning("Several integrations incomplete - review warnings above")


# ============================================================================
# FINAL REPORT
# ============================================================================

def print_final_report():
    print_header("FINAL VALIDATION REPORT")
    
    total_tests = results['passed'] + results['failed']
    pass_rate = (results['passed'] / total_tests * 100) if total_tests > 0 else 0
    
    print(f"{Colors.BOLD}Test Results:{Colors.END}")
    print(f"  ✅ Passed:   {results['passed']}")
    print(f"  ❌ Failed:   {results['failed']}")
    print(f"  ⚠️  Warnings: {results['warnings']}")
    print(f"  📊 Pass Rate: {pass_rate:.1f}%")
    
    print(f"\n{Colors.BOLD}Overall Status:{Colors.END}")
    
    if results['failed'] == 0 and results['warnings'] == 0:
        print(f"{Colors.GREEN}{Colors.BOLD}🎉 PERFECT! Your project is 100% configured and ready!{Colors.END}")
        print(f"\n{Colors.BLUE}You can start the application with: python main.py{Colors.END}")
        return 0
    
    elif results['failed'] == 0:
        print(f"{Colors.YELLOW}{Colors.BOLD}✅ GOOD! Your project works, but has {results['warnings']} optional enhancements missing.{Colors.END}")
        print(f"\n{Colors.BLUE}You can start the application with: python main.py{Colors.END}")
        print(f"{Colors.YELLOW}Review warnings above for optional improvements.{Colors.END}")
        return 0
    
    elif results['failed'] <= 3:
        print(f"{Colors.YELLOW}{Colors.BOLD}⚠️  MOSTLY WORKING! Fix {results['failed']} critical issues above.{Colors.END}")
        print(f"\n{Colors.RED}Please resolve failed tests before running.{Colors.END}")
        return 1
    
    else:
        print(f"{Colors.RED}{Colors.BOLD}❌ NEEDS ATTENTION! Multiple critical issues found.{Colors.END}")
        print(f"\n{Colors.RED}Please review and fix the failed tests above.{Colors.END}")
        return 1


# ============================================================================
# MAIN EXECUTION
# ============================================================================

def main():
    """Run all validation tests"""
    
    print(f"\n{Colors.BOLD}{Colors.BLUE}")
    print("╔═══════════════════════════════════════════════════════════════════╗")
    print("║                                                                   ║")
    print("║          WILO SCRAPER - PROJECT VALIDATION SUITE                 ║")
    print("║                                                                   ║")
    print("║          Testing all components and configurations...            ║")
    print("║                                                                   ║")
    print("╚═══════════════════════════════════════════════════════════════════╝")
    print(f"{Colors.END}\n")
    
    # Ensure we're in the project root
    if not Path('main.py').exists():
        print_error("Please run this script from the project root directory")
        print_info("Current directory: " + os.getcwd())
        return 1
    
    # Run all tests
    try:
        test_project_structure()
        test_dependencies()
        test_configuration()
        test_database()
        test_scraper()
        test_gui()
        test_shopify()
        test_logging()
        test_countries()
        test_integration()
        
        # Print final report
        return print_final_report()
        
    except KeyboardInterrupt:
        print(f"\n\n{Colors.YELLOW}Validation interrupted by user{Colors.END}")
        return 1
    except Exception as e:
        print(f"\n\n{Colors.RED}Validation failed with error: {e}{Colors.END}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())