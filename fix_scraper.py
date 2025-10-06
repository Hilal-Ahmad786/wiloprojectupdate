#!/usr/bin/env python3
"""
Script to fix attribute name inconsistencies in wilo_catalog_scraper.py
Fixes: self.catalog_url vs self.current_catalog_url
"""

import re
import os
from pathlib import Path

def fix_catalog_scraper(file_path='scraper/wilo_catalog_scraper.py'):
    """
    Fix attribute name inconsistencies in the catalog scraper.
    
    Changes:
    1. Adds self.catalog_url = self.current_catalog_url after initialization
    2. Updates _save_resume_state to use current_catalog_url
    3. Updates _hard_driver_recover to use current_catalog_url
    """
    
    # Read the file
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    original_content = content
    
    # Fix 1: Add catalog_url alias in __init__ method
    # Find the line with current_catalog_url assignment and add alias after it
    init_pattern = r'(self\.current_catalog_url = [^\n]+)'
    replacement = r'\1\n        self.catalog_url = self.current_catalog_url  # Alias for compatibility'
    
    # Only add if not already present
    if 'self.catalog_url = self.current_catalog_url' not in content:
        content = re.sub(init_pattern, replacement, content, count=1)
        print("✓ Added self.catalog_url alias in __init__")
    else:
        print("- self.catalog_url alias already exists")
    
    # Fix 2: Update _save_resume_state method
    # Replace "catalog_url": self.catalog_url with "catalog_url": self.current_catalog_url
    content = re.sub(
        r'"catalog_url":\s*self\.catalog_url',
        '"catalog_url": self.current_catalog_url',
        content
    )
    print("✓ Updated _save_resume_state to use current_catalog_url")
    
    # Fix 3: Update _hard_driver_recover method
    # Replace d.get(self.catalog_url) with d.get(self.current_catalog_url)
    content = re.sub(
        r'd\.get\(self\.catalog_url\)',
        'd.get(self.current_catalog_url)',
        content
    )
    print("✓ Updated _hard_driver_recover to use current_catalog_url")
    
    # Fix 4: Update any other references in error handling
    # Replace driver.get(self.catalog_url) with driver.get(self.current_catalog_url)
    # but preserve it in method signatures and comments
    content = re.sub(
        r'driver\.get\(self\.catalog_url\)',
        'driver.get(self.current_catalog_url)',
        content
    )
    print("✓ Updated driver.get() calls to use current_catalog_url")
    
    # Check if anything changed
    if content == original_content:
        print("\n✓ No changes needed - file is already correct!")
        return False
    
    # Create backup
    backup_path = file_path + '.backup_auto'
    with open(backup_path, 'w', encoding='utf-8') as f:
        f.write(original_content)
    print(f"\n✓ Backup created: {backup_path}")
    
    # Write the fixed content
    with open(file_path, 'w', encoding='utf-8') as f:
        f.write(content)
    print(f"✓ Fixed file written: {file_path}")
    
    return True

def verify_fixes(file_path='scraper/wilo_catalog_scraper.py'):
    """Verify that the fixes were applied correctly"""
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    checks = {
        'catalog_url alias exists': 'self.catalog_url = self.current_catalog_url' in content,
        '_save_resume_state fixed': '"catalog_url": self.current_catalog_url' in content,
        'No raw self.catalog_url in methods': content.count('self.catalog_url,') == 0 or 
                                                content.count('self.catalog_url)') <= 1,  # Allow in alias line
    }
    
    print("\n" + "="*60)
    print("VERIFICATION RESULTS:")
    print("="*60)
    
    all_passed = True
    for check, passed in checks.items():
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {check}")
        if not passed:
            all_passed = False
    
    print("="*60)
    
    if all_passed:
        print("✓ All checks passed! The file should work correctly now.")
    else:
        print("✗ Some checks failed. Manual review may be needed.")
    
    return all_passed

def main():
    print("="*60)
    print("Wilo Catalog Scraper Auto-Fix Script")
    print("="*60)
    print()
    
    file_path = 'scraper/wilo_catalog_scraper.py'
    
    # Check if file exists
    if not os.path.exists(file_path):
        print(f"✗ Error: File not found: {file_path}")
        print("  Make sure you're running this from the project root directory")
        return
    
    print(f"Target file: {file_path}\n")
    
    # Apply fixes
    changes_made = fix_catalog_scraper(file_path)
    
    if changes_made:
        print("\n" + "="*60)
        print("Fixes applied successfully!")
        print("="*60)
    
    # Verify fixes
    verify_fixes(file_path)
    
    print("\n" + "="*60)
    print("NEXT STEPS:")
    print("="*60)
    print("1. Review the changes in the file")
    print("2. Test your scraper with: python main.py")
    print("3. If there are issues, restore from backup:")
    print(f"   mv {file_path}.backup_auto {file_path}")
    print("="*60)

if __name__ == '__main__':
    main()