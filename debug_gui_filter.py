# debug_gui_filter.py
"""
Find current_filter references in GUI files
"""

import os
import re

def search_files_for_pattern(pattern, extensions=['.py']):
    """Search all Python files for a pattern"""
    
    findings = []
    
    for root, dirs, files in os.walk('.'):
        # Skip venv and other directories
        dirs[:] = [d for d in dirs if d not in ['venv', '__pycache__', '.git', 'node_modules']]
        
        for file in files:
            if any(file.endswith(ext) for ext in extensions):
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        lines = f.readlines()
                    
                    for line_num, line in enumerate(lines, 1):
                        if pattern in line and not line.strip().startswith('#'):
                            findings.append({
                                'file': filepath,
                                'line_num': line_num,
                                'line': line.strip()
                            })
                except Exception as e:
                    continue
    
    return findings

if __name__ == "__main__":
    print("\n" + "="*80)
    print("SEARCHING FOR: 'current_filter' in all Python files")
    print("="*80 + "\n")
    
    findings = search_files_for_pattern('current_filter')
    
    if findings:
        print(f"Found {len(findings)} reference(s):\n")
        
        for f in findings:
            print(f"📁 {f['file']}")
            print(f"   Line {f['line_num']:4d} | {f['line']}")
            print()
    else:
        print("✅ No references found")
    
    print("\n" + "="*80)
    print("ALSO CHECKING: f-strings with undefined variables")
    print("="*80 + "\n")
    
    # Check for potential f-string issues
    fstring_findings = []
    for root, dirs, files in os.walk('.'):
        dirs[:] = [d for d in dirs if d not in ['venv', '__pycache__', '.git']]
        
        for file in files:
            if file.endswith('.py'):
                filepath = os.path.join(root, file)
                try:
                    with open(filepath, 'r', encoding='utf-8') as f:
                        content = f.read()
                    
                    # Find f-strings
                    fstring_pattern = r'f["\'][^"\']*\{[^}]*\}[^"\']*["\']'
                    matches = re.finditer(fstring_pattern, content)
                    
                    for match in matches:
                        if 'filter' in match.group().lower():
                            # Find line number
                            line_num = content[:match.start()].count('\n') + 1
                            fstring_findings.append({
                                'file': filepath,
                                'line_num': line_num,
                                'match': match.group()
                            })
                except Exception:
                    continue
    
    if fstring_findings:
        print(f"Found {len(fstring_findings)} f-strings with 'filter':\n")
        for f in fstring_findings:
            print(f"📁 {f['file']}")
            print(f"   Line {f['line_num']:4d} | {f['match'][:80]}")
            print()