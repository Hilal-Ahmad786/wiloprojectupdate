#!/usr/bin/env python3
"""
Auto-Apply Variant Collection Patch
Automatically updates wilo_catalog_scraper.py with improved variant collection
"""

import sys
import re
from pathlib import Path
from datetime import datetime
import shutil

def backup_file(filepath):
    """Create timestamped backup"""
    timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
    backup_path = f"{filepath}.backup_{timestamp}"
    shutil.copy2(filepath, backup_path)
    print(f"✅ Backup created: {backup_path}")
    return backup_path

def apply_patch():
    """Apply the improved variant collection patch"""
    
    scraper_file = Path('scraper/wilo_catalog_scraper.py')
    
    if not scraper_file.exists():
        print("❌ File not found: scraper/wilo_catalog_scraper.py")
        return False
    
    # Backup first
    backup_file(scraper_file)
    
    # Read current content
    with open(scraper_file, 'r', encoding='utf-8') as f:
        content = f.read()
    
    # ============================================================================
    # PATCH 1: Replace _collect_version_rows method
    # ============================================================================
    
    new_collect_method = '''    def _collect_version_rows(self):
        """
        Collect version <tr> rows with comprehensive detection and validation.
        Returns: list of row elements
        """
        driver = self.browser_manager.get_driver()
        
        try:
            # Find all plausible tbody containers
            tbodies = driver.find_elements(
                By.XPATH,
                "//th[contains(translate(normalize-space(.),"
                " 'ÄÖÜABCDEFGHIJKLMNOPQRSTUVWXYZ', 'äöüabcdefghijklmnopqrstuvwxyz'), 'produktbezeichnung')]"
                "/ancestor::table[1]//tbody | "
                "//table[contains(@class,'cl-table-collapse')]//tbody | "
                "//div[contains(@class,'tab-pane') and contains(@class,'active')]//table//tbody"
            )
            
            if not tbodies:
                self.logger.warning("No tbody elements found")
                return []
            
            all_rows = []
            stats = {
                'total_trs': 0,
                'rows_with_links': 0,
                'rows_without_links': 0,
                'skipped_rows': []
            }
            
            for tb_idx, tb in enumerate(tbodies):
                # Get ALL <tr> rows in this tbody
                all_trs = tb.find_elements(By.XPATH, "./tr")
                stats['total_trs'] += len(all_trs)
                
                self.logger.info(f"Tbody #{tb_idx+1}: Found {len(all_trs)} total <tr> rows")
                
                for row_idx, row in enumerate(all_trs):
                    try:
                        # Strategy 1: Check if first cell has a link
                        first_cell_link = None
                        try:
                            first_cell_link = row.find_element(By.XPATH, ".//td[1]//a[@href]")
                        except:
                            pass
                        
                        # Strategy 2: Check if ANY cell has a link with variant-like characteristics
                        if not first_cell_link:
                            try:
                                # Look for links anywhere in the row
                                all_links = row.find_elements(By.XPATH, ".//a[@href]")
                                
                                for link in all_links:
                                    href = link.get_attribute('href') or ''
                                    # Check if link looks like a product/variant link
                                    if any(keyword in href.lower() for keyword in ['/produkt', '/product', 'wilo']):
                                        first_cell_link = link
                                        self.logger.info(f"  Row {row_idx+1}: Found link in alternate cell")
                                        break
                            except:
                                pass
                        
                        # Strategy 3: Check if row is clickable itself
                        if not first_cell_link:
                            try:
                                # Some rows might be clickable via data attributes or onclick
                                onclick = row.get_attribute('onclick')
                                data_href = row.get_attribute('data-href')
                                
                                if onclick or data_href:
                                    all_rows.append(row)
                                    stats['rows_with_links'] += 1
                                    self.logger.info(f"  Row {row_idx+1}: Clickable row (via attribute)")
                                    continue
                            except:
                                pass
                        
                        # If we found a link, add the row
                        if first_cell_link:
                            all_rows.append(row)
                            stats['rows_with_links'] += 1
                            
                            # Log the variant name for debugging
                            try:
                                variant_name = first_cell_link.text.strip()
                                if variant_name:
                                    self.logger.debug(f"  Row {row_idx+1}: {variant_name[:50]}")
                            except:
                                pass
                        else:
                            # Row without link - might be header or separator
                            row_text = row.text.strip()
                            
                            # Skip if it's clearly a header row (has <th> elements)
                            th_count = len(row.find_elements(By.XPATH, ".//th"))
                            if th_count > 0:
                                self.logger.debug(f"  Row {row_idx+1}: Skipped (header row)")
                                continue
                            
                            # Skip if empty
                            if not row_text:
                                self.logger.debug(f"  Row {row_idx+1}: Skipped (empty)")
                                continue
                            
                            # Log rows we're skipping
                            stats['rows_without_links'] += 1
                            stats['skipped_rows'].append({
                                'index': row_idx + 1,
                                'text': row_text[:100]
                            })
                            self.logger.warning(f"  Row {row_idx+1}: NO LINK - Text: {row_text[:100]}")
                            
                    except Exception as e:
                        self.logger.error(f"  Row {row_idx+1}: Error processing: {e}")
                        continue
            
            # Log final statistics
            self.logger.info("="*70)
            self.logger.info("VARIANT ROW COLLECTION STATISTICS:")
            self.logger.info(f"  Total <tr> rows found: {stats['total_trs']}")
            self.logger.info(f"  Rows with links (collected): {stats['rows_with_links']}")
            self.logger.info(f"  Rows without links (skipped): {stats['rows_without_links']}")
            
            if stats['skipped_rows']:
                self.logger.warning(f"⚠️  MISSING VARIANTS? {len(stats['skipped_rows'])} rows had no links:")
                for skipped in stats['skipped_rows'][:5]:  # Show first 5
                    self.logger.warning(f"    Row {skipped['index']}: {skipped['text']}")
            
            # Validation check
            if stats['rows_without_links'] > 0:
                coverage = (stats['rows_with_links'] / stats['total_trs'] * 100) if stats['total_trs'] > 0 else 0
                self.logger.warning(f"⚠️  Coverage: {coverage:.1f}% ({stats['rows_with_links']}/{stats['total_trs']} rows)")
                
                if coverage < 80:
                    self.logger.error("❌ LOW COVERAGE! May be missing variants!")
            else:
                self.logger.info(f"✅ 100% Coverage: All {stats['total_trs']} rows collected")
            
            self.logger.info("="*70)
            
            return all_rows
            
        except Exception as e:
            self.logger.error(f"Failed to collect version rows: {e}")
            return []'''
    
    # Find and replace the old _collect_version_rows method
    pattern = r'def _collect_version_rows\(self\):.*?(?=\n    def |\nclass |\Z)'
    
    if re.search(pattern, content, re.DOTALL):
        content = re.sub(pattern, new_collect_method + '\n\n', content, flags=re.DOTALL)
        print("✅ Replaced _collect_version_rows method")
    else:
        print("⚠️  Could not find _collect_version_rows method to replace")
        print("    Manual intervention may be needed")
    
    # ============================================================================
    # PATCH 2: Enhance _open_produktauswahl_and_collect_rows with validation
    # ============================================================================
    
    new_open_method = '''    def _open_produktauswahl_and_collect_rows(self):
        """Open tab and collect rows with validation."""
        try:
            self._open_produktauswahl_tab()
            time.sleep(0.8)

            rows = self._collect_version_rows()
            
            if not rows:
                # Scroll to trigger lazy render
                driver = self.browser_manager.get_driver()
                driver.execute_script("window.scrollBy(0, 400);")
                time.sleep(0.5)
                self._wait_for_produktlist_body()
                rows = self._collect_version_rows()
            
            # VALIDATION: Check if we got a reasonable number
            if rows:
                self.logger.info(f"✅ Collected {len(rows)} variant rows")
            else:
                self.logger.error("❌ No variant rows collected!")
                self.browser_manager.take_screenshot("no_variants_found.png")
            
            return rows
            
        except Exception as e:
            self.logger.warning(f"Could not open Produktauswahl or collect rows: {e}")
            self.browser_manager.take_screenshot("produktauswahl_error.png")
            return []'''
    
    # Find and replace _open_produktauswahl_and_collect_rows
    pattern2 = r'def _open_produktauswahl_and_collect_rows\(self\):.*?(?=\n    def |\nclass |\Z)'
    
    if re.search(pattern2, content, re.DOTALL):
        content = re.sub(pattern2, new_open_method + '\n\n', content, flags=re.DOTALL)
        print("✅ Enhanced _open_produktauswahl_and_collect_rows method")
    else:
        print("⚠️  Could not find _open_produktauswahl_and_collect_rows method")
    
    # ============================================================================
    # PATCH 3: Add extraction tracking in extract_product_page_details
    # ============================================================================
    
    # This is more complex - add tracking code after version_rows collection
    if 'version_rows = self._open_produktauswahl_and_collect_rows()' in content:
        # Add tracking variables
        tracking_code = '''
            # Track extraction success
            total_rows = len(version_rows)
            successfully_extracted = 0
            failed_extractions = []
            
            self.logger.info(f"📊 Starting extraction: {total_rows} variants to process")'''
        
        content = content.replace(
            'version_rows = self._open_produktauswahl_and_collect_rows()',
            'version_rows = self._open_produktauswahl_and_collect_rows()' + tracking_code
        )
        print("✅ Added extraction tracking variables")
        
        # Add success counter increment (after variant_products.append)
        if 'variant_products.append(variant_product)' in content:
            content = content.replace(
                'variant_products.append(variant_product)',
                '''variant_products.append(variant_product)
                    successfully_extracted += 1'''
            )
            print("✅ Added success counter")
        
        # Add failure tracking in exception handler
        if 'except Exception as e:' in content and 'self.logger.warning(f"Error on version {idx+1}/{total_rows}: {e}")' in content:
            content = content.replace(
                'self.logger.warning(f"Error on version {idx+1}/{total_rows}: {e}")',
                '''failed_extractions.append({'index': idx + 1, 'error': str(e)})
                    self.logger.error(f"❌ Variant {idx+1}/{total_rows} extraction failed: {e}")'''
            )
            print("✅ Added failure tracking")
        
        # Add final statistics reporting
        stats_code = '''
            # Final validation
            self.logger.info("="*70)
            self.logger.info("VARIANT EXTRACTION COMPLETE:")
            self.logger.info(f"  Total variants in table: {total_rows}")
            self.logger.info(f"  Successfully extracted: {successfully_extracted}")
            self.logger.info(f"  Failed extractions: {len(failed_extractions)}")
            
            if failed_extractions:
                self.logger.warning("⚠️  Some variants failed:")
                for fail in failed_extractions[:5]:
                    self.logger.warning(f"    Variant {fail['index']}: {fail['error']}")
            
            success_rate = (successfully_extracted / total_rows * 100) if total_rows > 0 else 0
            
            if success_rate >= 95:
                self.logger.info(f"✅ Excellent: {success_rate:.1f}% success rate")
            elif success_rate >= 80:
                self.logger.warning(f"⚠️  Good: {success_rate:.1f}% success rate")
            else:
                self.logger.error(f"❌ Low: {success_rate:.1f}% success rate - investigate!")
            
            self.logger.info("="*70)
'''
        
        # Add before the final return variant_products
        if 'return variant_products' in content:
            content = content.replace(
                '            return variant_products',
                stats_code + '            return variant_products'
            )
            print("✅ Added extraction statistics reporting")
    
    # Write back
    with open(scraper_file, 'w', encoding='utf-8') as f:
        f.write(content)
    
    print("\n" + "="*70)
    print("✅ PATCH APPLIED SUCCESSFULLY!")
    print("="*70)
    
    return True

def main():
    print("╔═══════════════════════════════════════════════════════════════════╗")
    print("║                                                                   ║")
    print("║          AUTO-APPLY VARIANT COLLECTION PATCH                     ║")
    print("║                                                                   ║")
    print("║          Improving variant detection and validation...           ║")
    print("║                                                                   ║")
    print("╚═══════════════════════════════════════════════════════════════════╝\n")
    
    # Check project root
    if not Path('main.py').exists():
        print("❌ Please run from project root directory")
        return 1
    
    print("📂 Project root detected\n")
    print("🔧 Applying patches to wilo_catalog_scraper.py...\n")
    
    if apply_patch():
        print("\n✅ All patches applied successfully!\n")
        print("📋 What was changed:")
        print("   1. _collect_version_rows() - Now has 3 detection strategies")
        print("   2. _open_produktauswahl_and_collect_rows() - Added validation")
        print("   3. extract_product_page_details() - Added extraction tracking\n")
        print("🎯 Benefits:")
        print("   ✅ Counts all <tr> rows before filtering")
        print("   ✅ Detects links in any cell position")
        print("   ✅ Handles clickable rows via onclick/data-href")
        print("   ✅ Shows detailed statistics and coverage %")
        print("   ✅ Tracks extraction success rate")
        print("   ✅ Takes screenshots on errors\n")
        print("📊 Next steps:")
        print("   1. Test: python test_project.py")
        print("   2. Run: python main.py")
        print("   3. Check logs for statistics output\n")
        return 0
    else:
        print("\n❌ Patch failed - please check errors above")
        print("💡 You can restore from backup if needed\n")
        return 1

if __name__ == "__main__":
    sys.exit(main())