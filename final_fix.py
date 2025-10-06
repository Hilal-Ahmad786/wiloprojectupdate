#!/usr/bin/env python3
"""
Final fix: Add missing filter_text initialization
"""

import re

def final_fix():
    file_path = 'scraper/wilo_catalog_scraper.py'
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # Backup
    with open(file_path + '.backup_final', 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("Looking for where to add filter_text...")
    
    # Find the exact location after catalog_url initialization
    # Pattern: Find where catalog_url is set, then add filter_text right after
    pattern = r'(self\.catalog_url = self\.current_catalog_url.*?\n)'
    
    match = re.search(pattern, content)
    if match:
        print(f"✓ Found catalog_url line")
        
        # Check if filter_text already exists after it
        next_lines = content[match.end():match.end()+200]
        if 'self.filter_text' in next_lines:
            print("✓ filter_text already exists nearby")
        else:
            print("✗ filter_text is MISSING - adding it now")
            
            # Add filter_text right after catalog_url
            replacement = match.group(1) + '        self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""\n'
            content = content[:match.start()] + replacement + content[match.end():]
            
            # Write the fix
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            print("✓ Added filter_text initialization")
            print("\nThe line added:")
            print('        self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""')
            return True
    else:
        print("✗ Could not find catalog_url line")
        
        # Alternative: Add after current_catalog_url
        pattern2 = r'(self\.current_catalog_url = .*?\n)'
        match2 = re.search(pattern2, content)
        if match2:
            print("✓ Found current_catalog_url, adding both catalog_url and filter_text")
            
            replacement = (match2.group(1) + 
                         '        self.catalog_url = self.current_catalog_url  # Alias\n' +
                         '        self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""\n')
            
            content = content[:match2.start()] + replacement + content[match2.end():]
            
            with open(file_path, 'w', encoding='utf-8') as f:
                f.write(content)
            
            print("✓ Added both catalog_url and filter_text")
            return True
    
    return False

if __name__ == '__main__':
    print("="*70)
    print("FINAL FIX - Adding missing filter_text")
    print("="*70)
    
    if final_fix():
        print("\n" + "="*70)
        print("SUCCESS! Now test with: python3 main.py")
        print("="*70)
    else:
        print("\n" + "="*70)
        print("MANUAL FIX NEEDED")
        print("="*70)
        print("\nOpen scraper/wilo_catalog_scraper.py")
        print("Find the __init__ method")
        print("After the line: self.catalog_url = self.current_catalog_url")
        print("Add this line:")
        print('        self.filter_text = getattr(settings, "catalog_filter_text", "").strip() or ""')
        print("="*70)