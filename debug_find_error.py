# debug_find_error.py
"""
Debug script to find all references to 'current_filter' variable
"""

import re
import os

def find_undefined_variable(file_path, variable_name):
    """Find all references to a variable in a Python file"""
    
    print(f"\n{'='*80}")
    print(f"SEARCHING FOR: '{variable_name}' in {file_path}")
    print(f"{'='*80}\n")
    
    if not os.path.exists(file_path):
        print(f"❌ File not found: {file_path}")
        return
    
    with open(file_path, 'r', encoding='utf-8') as f:
        lines = f.readlines()
    
    findings = []
    
    for line_num, line in enumerate(lines, 1):
        # Look for the variable name
        if variable_name in line:
            # Check if it's a comment
            is_comment = line.strip().startswith('#')
            
            # Check if it's in a string (simple check)
            in_string = False
            if "'" in line or '"' in line:
                # More sophisticated check needed for production
                pass
            
            findings.append({
                'line_num': line_num,
                'line': line.rstrip(),
                'is_comment': is_comment
            })
    
    if findings:
        print(f"Found {len(findings)} reference(s) to '{variable_name}':\n")
        
        for finding in findings:
            status = "💬 COMMENT" if finding['is_comment'] else "⚠️  CODE"
            print(f"{status} | Line {finding['line_num']:4d} | {finding['line']}")
        
        print(f"\n{'='*80}")
        print("DETAILED CONTEXT:")
        print(f"{'='*80}\n")
        
        for finding in findings:
            if not finding['is_comment']:
                line_num = finding['line_num']
                start = max(0, line_num - 3)
                end = min(len(lines), line_num + 3)
                
                print(f"\n--- Around Line {line_num} ---")
                for i in range(start, end):
                    marker = ">>>" if i == line_num - 1 else "   "
                    print(f"{marker} {i+1:4d} | {lines[i].rstrip()}")
    else:
        print(f"✅ No references to '{variable_name}' found")
    
    print(f"\n{'='*80}\n")

# Run the check
if __name__ == "__main__":
    file_path = "scraper/wilo_catalog_scraper.py"
    find_undefined_variable(file_path, "current_filter")
    
    print("\n\n" + "="*80)
    print("ADDITIONAL CHECKS")
    print("="*80 + "\n")
    
    # Also check for self.filter_text usage to ensure it's handled correctly
    print("Also checking 'self.filter_text' usage in multi-catalog context...\n")
    find_undefined_variable(file_path, "self.filter_text")