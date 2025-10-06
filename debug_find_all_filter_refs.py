# debug_find_all_filter_refs.py
"""
Find ALL filter-related variable references
"""

import re
import traceback

def find_all_patterns(file_path):
    """Find all filter variable patterns"""
    
    with open(file_path, 'r', encoding='utf-8') as f:
        content = f.read()
        lines = content.split('\n')
    
    patterns = [
        r'\bcurrent_filter\b',           # current_filter (standalone)
        r'\bself\.current_filter\b',     # self.current_filter
        r'\bself\._current_filter\b',    # self._current_filter
        r'getattr\([^)]*filter[^)]*\)',  # getattr with filter
        r'f"[^"]*\{[^}]*filter[^}]*\}',  # f-strings with filter variable
        r"f'[^']*\{[^}]*filter[^}]*\}",  # f-strings with filter variable (single quotes)
    ]
    
    all_findings = []
    
    for pattern in patterns:
        for line_num, line in enumerate(lines, 1):
            matches = re.finditer(pattern, line)
            for match in matches:
                if not line.strip().startswith('#'):  # Skip comments
                    all_findings.append({
                        'line_num': line_num,
                        'line': line.strip(),
                        'match': match.group(),
                        'pattern': pattern
                    })
    
    # Sort by line number
    all_findings.sort(key=lambda x: x['line_num'])
    
    # Remove duplicates
    seen = set()
    unique_findings = []
    for finding in all_findings:
        key = (finding['line_num'], finding['line'])
        if key not in seen:
            seen.add(key)
            unique_findings.append(finding)
    
    print(f"\n{'='*80}")
    print(f"FOUND {len(unique_findings)} POTENTIAL ISSUES")
    print(f"{'='*80}\n")
    
    for finding in unique_findings:
        print(f"Line {finding['line_num']:4d} | {finding['match']:30s} | {finding['line']}")
    
    print(f"\n{'='*80}")
    print("DETAILED CONTEXT")
    print(f"{'='*80}\n")
    
    for finding in unique_findings:
        line_num = finding['line_num']
        start = max(0, line_num - 3)
        end = min(len(lines), line_num + 2)
        
        print(f"\n--- Line {line_num} ---")
        for i in range(start, end):
            marker = ">>>" if i == line_num - 1 else "   "
            print(f"{marker} {i+1:4d} | {lines[i]}")

if __name__ == "__main__":
    try:
        find_all_patterns("scraper/wilo_catalog_scraper.py")
    except Exception as e:
        print(f"\nERROR: {e}")
        traceback.print_exc()