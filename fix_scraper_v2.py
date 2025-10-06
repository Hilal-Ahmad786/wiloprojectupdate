#!/usr/bin/env python3
"""
Enhanced diagnostic and fix script for wilo_catalog_scraper.py
"""

import re
import os
import traceback

def diagnose_and_fix(file_path='scraper/wilo_catalog_scraper.py'):
    """Diagnose and fix all attribute issues"""
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    original_content = content
    
    print("="*70)
    print("DIAGNOSTIC SCAN")
    print("="*70)
    
    # Find __init__ method
    init_match = re.search(r'def __init__\(self.*?\):(.*?)(?=\n    def )', content, re.DOTALL)
    
    if init_match:
        init_content = init_match.group(1)
        
        # Check for required attributes
        checks = {
            'current_catalog_url': 'self.current_catalog_url' in init_content,
            'catalog_url alias': 'self.catalog_url = self.current_catalog_url' in init_content,
            'filter_text': 'self.filter_text =' in init_content,
            'catalog_list': 'self.catalog_list' in init_content,
        }
        
        print("\nAttribute initialization check:")
        for attr, exists in checks.items():
            status = "✓" if exists else "✗ MISSING"
            print(f"  {status} {attr}")
        
        # Find where current_catalog_url is set
        catalog_url_line = None
        for i, line in enumerate(init_content.split('\n')):
            if 'self.current_catalog_url' in line and '=' in line:
                catalog_url_line = i
                print(f"\n✓ Found current_catalog_url at line {i} in __init__")
                break
        
        # Check if filter_text line exists
        filter_text_exists = False
        for line in init_content.split('\n'):
            if 'self.filter_text' in line and '=' in line:
                filter_text_exists = True
                print(f"✓ Found filter_text initialization")
                break
        
        if not filter_text_exists:
            print("✗ filter_text NOT initialized in __init__!")
    
    print("\n" + "="*70)
    print("APPLYING FIXES")
    print("="*70)
    
    changes_made = False
    
    # Fix 1: Ensure filter_text is initialized EARLY in __init__
    # Place it right after the basic attributes (settings, browser_manager, logger)
    filter_text_pattern = r'(self\.logger = get_logger\(__name__\))\n(\s+)(self\.is_running = False)'
    filter_text_init = r'\1\n\2self.is_running = False\n\2\n\2# Initialize filter_text and catalog attributes early\n\2self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""\n\2self.catalog_list = []\n\2self.current_catalog_url = "https://wilo.com/de/de/Katalog/de/anwendung/industrie/heizung/heizung"\n\2self.catalog_url = self.current_catalog_url  # Alias for compatibility'
    
    # Check if filter_text is already after is_running
    if not re.search(r'self\.is_running = False\s+.*?self\.filter_text', content, re.DOTALL):
        # Remove any existing filter_text/catalog_url definitions
        content = re.sub(r'\n\s+self\.filter_text = .*?\n', '\n', content)
        content = re.sub(r'\n\s+self\.catalog_list = .*?\n', '\n', content)
        content = re.sub(r'\n\s+self\.current_catalog_url = .*?\n', '\n', content)
        content = re.sub(r'\n\s+self\.catalog_url = self\.current_catalog_url.*?\n', '\n', content)
        
        # Add them in the right place
        content = re.sub(filter_text_pattern, filter_text_init, content)
        print("✓ Added filter_text and catalog attributes early in __init__")
        changes_made = True
    else:
        print("- filter_text already properly positioned")
    
    # Fix 2: Ensure filter_text is used correctly in methods
    # In _scrape_catalog_with_filter, it should use the passed filter_text parameter, not self.filter_text
    
    # Fix 3: In get_product_details_safe error handler, protect filter_text access
    error_handler_pattern = r'(# Re-apply filter if configured\s+if self\.filter_text:)'
    error_handler_replacement = r'# Re-apply filter if configured\n                if hasattr(self, "filter_text") and self.filter_text:'
    
    if 'if self.filter_text:' in content and 'if hasattr(self, "filter_text")' not in content:
        content = re.sub(r'if self\.filter_text:', r'if hasattr(self, "filter_text") and self.filter_text:', content)
        print("✓ Protected filter_text access with hasattr() checks")
        changes_made = True
    else:
        print("- filter_text access already protected")
    
    # Check if changes were made
    if content == original_content:
        print("\n✗ No changes made - but error still exists!")
        print("\nDEEP DIAGNOSTIC:")
        
        # Search for the exact error location
        lines = content.split('\n')
        for i, line in enumerate(lines):
            if 'self.filter_text' in line and 'hasattr' not in line:
                print(f"  Line {i+1}: {line.strip()}")
        
        return False
    
    # Create backup
    backup_path = file_path + '.backup_fix2'
    with open(backup_path, 'w', encoding='utf-8') as f:
        f.write(original_content)
    print(f"\n✓ Backup created: {backup_path}")
    
    # Write fixed content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"✓ Fixed file written: {file_path}")
    
    return changes_made

def verify_initialization(file_path='scraper/wilo_catalog_scraper.py'):
    """Verify that all attributes are properly initialized"""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Extract __init__ method
    init_match = re.search(r'def __init__\(self.*?\):(.*?)(?=\n    def )', content, re.DOTALL)
    
    if not init_match:
        print("✗ Could not find __init__ method!")
        return False
    
    init_content = init_match.group(1)
    init_lines = [l.strip() for l in init_content.split('\n') if l.strip()]
    
    print("\n" + "="*70)
    print("INITIALIZATION ORDER:")
    print("="*70)
    
    # Find initialization order
    important_attrs = ['is_running', 'filter_text', 'catalog_list', 'current_catalog_url', 'catalog_url']
    
    for attr in important_attrs:
        for i, line in enumerate(init_lines):
            if f'self.{attr}' in line and '=' in line:
                print(f"{i:3d}. {line[:60]}")
                break
    
    # Check that filter_text comes before methods that use it
    filter_text_pos = None
    for i, line in enumerate(init_lines):
        if 'self.filter_text' in line and '=' in line:
            filter_text_pos = i
            break
    
    if filter_text_pos is None:
        print("\n✗ CRITICAL: filter_text not initialized!")
        return False
    
    if filter_text_pos > 20:
        print(f"\n⚠ WARNING: filter_text initialized late (position {filter_text_pos})")
        print("   It should be initialized early, right after basic setup")
    else:
        print(f"\n✓ filter_text initialized early (position {filter_text_pos})")
    
    return True

def main():
    print("="*70)
    print("ENHANCED WILO SCRAPER DIAGNOSTIC & FIX")
    print("="*70)
    print()
    
    file_path = 'scraper/wilo_catalog_scraper.py'
    
    if not os.path.exists(file_path):
        print(f"✗ Error: File not found: {file_path}")
        return
    
    # Run diagnosis and fix
    changes_made = diagnose_and_fix(file_path)
    
    # Verify initialization
    verify_initialization(file_path)
    
    print("\n" + "="*70)
    print("RECOMMENDED ACTIONS:")
    print("="*70)
    print("1. Review the __init__ method manually")
    print("2. Ensure filter_text is initialized BEFORE it's used")
    print("3. Test with: python main.py")
    print("4. If still failing, check the exact line causing the error")
    print("="*70)

if __name__ == '__main__':
    main()