# gui/main_window_enhanced.py
"""
FIXED Enhanced Main Window - All issues resolved:
✅ Database tab shows ALL products (DB + buffer)
✅ Export CSV/JSON exports ALL products
✅ Product counts are accurate
"""

import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import threading
import json
import csv
from datetime import datetime
from pathlib import Path

from gui.widgets.progress_tracker import ProgressTracker
from gui.widgets.results_table import ResultsTable
from gui.widgets.shopify_config import ShopifyConfig
from gui.widgets.enhanced_scraper_controller import EnhancedScraperController
from utils.logger import get_logger, LogCapture, GUILogHandler


class ModernStyle:
    """Modern color scheme and styling constants"""
    BG_PRIMARY = "#f8f9fa"
    BG_SECONDARY = "#ffffff"
    BG_ACCENT = "#e3f2fd"
    
    COLOR_PRIMARY = "#1976d2"
    COLOR_SUCCESS = "#2e7d32"
    COLOR_WARNING = "#f57c00"
    COLOR_ERROR = "#c62828"
    COLOR_INFO = "#0288d1"
    
    TEXT_PRIMARY = "#212121"
    TEXT_SECONDARY = "#757575"
    
    FONT_HEADER = ("Segoe UI", 11, "bold")
    FONT_BODY = ("Segoe UI", 10)
    FONT_SMALL = ("Segoe UI", 9)
    FONT_MONO = ("Consolas", 9)


class MainWindowEnhanced:
    """Modern enhanced main application window"""
    
    def __init__(self, root, settings):
        self.root = root
        self.settings = settings
        self.logger = get_logger(__name__)
        
        # State
        self.scraped_products = []
        self.is_paused = False
        
        # Setup logging
        self.log_capture = LogCapture()
        self.gui_log_handler = GUILogHandler(self.log_capture)
        self.logger.addHandler(self.gui_log_handler)
        
        # Apply modern styling
        self._apply_modern_theme()
        
        # Setup window
        self._setup_window()
        
        # Create GUI
        self._create_widgets()
        
        # Load initial stats
        self._update_db_stats()
        
        # Start auto-refresh for DB stats
        self._start_db_stats_monitor()
    
    def _apply_modern_theme(self):
        """Apply modern ttk theme"""
        style = ttk.Style()
        
        available_themes = style.theme_names()
        if 'clam' in available_themes:
            style.theme_use('clam')
        elif 'alt' in available_themes:
            style.theme_use('alt')
        
        style.configure('.', background=ModernStyle.BG_PRIMARY, foreground=ModernStyle.TEXT_PRIMARY, font=ModernStyle.FONT_BODY)
        style.configure('Header.TLabel', font=ModernStyle.FONT_HEADER, foreground=ModernStyle.COLOR_PRIMARY)
        style.configure('Success.TLabel', foreground=ModernStyle.COLOR_SUCCESS, font=ModernStyle.FONT_BODY)
        style.configure('Warning.TLabel', foreground=ModernStyle.COLOR_WARNING, font=ModernStyle.FONT_BODY)
        style.configure('Primary.TButton', font=ModernStyle.FONT_BODY)
        style.map('Primary.TButton', foreground=[('active', ModernStyle.COLOR_PRIMARY)])
    
    def _setup_window(self):
        """Setup main window properties"""
        self.root.title("🚀 Wilo Product Scraper & Shopify Manager - Pro Edition")
        self.root.geometry("1600x1000")
        self.root.minsize(1200, 800)
        self.root.configure(bg=ModernStyle.BG_PRIMARY)
        
        self.root.update_idletasks()
        x = (self.root.winfo_screenwidth() - self.root.winfo_width()) // 2
        y = (self.root.winfo_screenheight() - self.root.winfo_height()) // 2
        self.root.geometry(f"+{x}+{y}")
    
    def _create_widgets(self):
        """Create main widgets with modern design"""
        main_container = ttk.Frame(self.root, padding="10")
        main_container.pack(fill=tk.BOTH, expand=True)
        
        self._create_top_bar(main_container)
        
        self.notebook = ttk.Notebook(main_container)
        self.notebook.pack(fill=tk.BOTH, expand=True, pady=(10, 0))
        
        self.scraper_frame = ttk.Frame(self.notebook)
        self.shopify_frame = ttk.Frame(self.notebook)
        self.results_frame = ttk.Frame(self.notebook)
        self.database_frame = ttk.Frame(self.notebook)
        
        self.notebook.add(self.scraper_frame, text="  🔍 Scraper  ")
        self.notebook.add(self.shopify_frame, text="  🛒 Shopify  ")
        self.notebook.add(self.results_frame, text="  📊 Results  ")
        self.notebook.add(self.database_frame, text="  💾 Database  ")
        
        self._create_scraper_tab()
        self._create_shopify_tab()
        self._create_results_tab()
        self._create_database_tab()
        
        self._create_status_bar()
    
    def _create_top_bar(self, parent):
        """Create top bar with DB statistics"""
        top_frame = ttk.Frame(parent)
        top_frame.pack(fill=tk.X, pady=(0, 10))
        
        title_label = ttk.Label(top_frame, text="Wilo Product Manager", style='Header.TLabel')
        title_label.pack(side=tk.LEFT)
        
        stats_frame = ttk.Frame(top_frame)
        stats_frame.pack(side=tk.RIGHT)
        
        ttk.Label(stats_frame, text="Database:", font=ModernStyle.FONT_SMALL).grid(row=0, column=0, padx=(0, 10))
        
        self.db_total_label = ttk.Label(stats_frame, text="Total: 0", font=ModernStyle.FONT_SMALL)
        self.db_total_label.grid(row=0, column=1, padx=5)
        
        self.db_scraped_label = ttk.Label(stats_frame, text="Scraped: 0", style='Success.TLabel', font=ModernStyle.FONT_SMALL)
        self.db_scraped_label.grid(row=0, column=2, padx=5)
        
        self.db_uploaded_label = ttk.Label(stats_frame, text="Uploaded: 0", style='Success.TLabel', font=ModernStyle.FONT_SMALL)
        self.db_uploaded_label.grid(row=0, column=3, padx=5)
        
        self.db_pending_label = ttk.Label(stats_frame, text="Pending: 0", style='Warning.TLabel', font=ModernStyle.FONT_SMALL)
        self.db_pending_label.grid(row=0, column=4, padx=5)
        
        ttk.Button(stats_frame, text="🔄", width=3, command=self._update_db_stats).grid(row=0, column=5, padx=(10, 0))
    
    def _create_scraper_tab(self):
        """Create scraper tab"""
        left_panel = ttk.Frame(self.scraper_frame)
        left_panel.pack(side=tk.LEFT, fill=tk.Y, padx=5, pady=5)
        
        self.scraper_controller = EnhancedScraperController(left_panel, self.settings)
        self.scraper_controller.pack(fill=tk.X, pady=5)
        
        self.scraper_controller.set_progress_callback(self.update_progress)
        self.scraper_controller.set_products_callback(self.add_product)
        
        control_frame = ttk.LabelFrame(left_panel, text="🎮 Scraping Controls", padding=10)
        control_frame.pack(fill=tk.X, pady=5)
        
        self.pause_button = ttk.Button(control_frame, text="⏸️ Pause", command=self.toggle_pause, state=tk.DISABLED)
        self.pause_button.pack(fill=tk.X, pady=2)
        
        quick_frame = ttk.LabelFrame(left_panel, text="⚡ Quick Actions", padding=10)
        quick_frame.pack(fill=tk.X, pady=5)
        
        ttk.Button(quick_frame, text="📊 View Results", command=self.view_results).pack(fill=tk.X, pady=2)
        ttk.Button(quick_frame, text="🛒 Upload to Shopify", command=self.quick_shopify_upload, state=tk.DISABLED).pack(fill=tk.X, pady=2)
        ttk.Button(quick_frame, text="💾 Export CSV", command=self.export_csv).pack(fill=tk.X, pady=2)
        ttk.Button(quick_frame, text="📋 Export JSON", command=self.export_json).pack(fill=tk.X, pady=2)
        ttk.Button(quick_frame, text="🗑️ Clear All", command=self.clear_all_results).pack(fill=tk.X, pady=2)
        
        stats_frame = ttk.LabelFrame(left_panel, text="📈 Session Statistics", padding=10)
        stats_frame.pack(fill=tk.X, pady=5)
        
        self.stats_text = tk.Text(stats_frame, height=8, state='disabled', font=ModernStyle.FONT_MONO)
        self.stats_text.pack(fill=tk.X)
        
        right_panel = ttk.Frame(self.scraper_frame)
        right_panel.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True, padx=5, pady=5)
        
        self.progress_tracker = ProgressTracker(right_panel, self.log_capture)
        self.progress_tracker.pack(fill=tk.BOTH, expand=True)
    
    def _create_shopify_tab(self):
        """Create Shopify tab"""
        self.shopify_config = ShopifyConfig(
            self.shopify_frame, 
            self.settings,
            scraper_controller=self.scraper_controller
        )
        self.shopify_config.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
    
    def _create_results_tab(self):
        """Create results tab"""
        self.results_table = ResultsTable(self.results_frame)
        self.results_table.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        
        button_frame = ttk.Frame(self.results_frame)
        button_frame.pack(fill=tk.X, padx=10, pady=5)
        
        ttk.Button(button_frame, text="📄 Export CSV", command=self.export_csv).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="📋 Export JSON", command=self.export_json).pack(side=tk.LEFT, padx=5)
        ttk.Button(button_frame, text="🗑️ Clear", command=self.clear_results).pack(side=tk.LEFT, padx=5)
    
    def _create_database_tab(self):
        """Create database management tab"""
        db_frame = ttk.Frame(self.database_frame, padding=10)
        db_frame.pack(fill=tk.BOTH, expand=True)
        
        stats_section = ttk.LabelFrame(db_frame, text="📊 Database Statistics", padding=10)
        stats_section.pack(fill=tk.X, pady=5)
        
        self.db_stats_text = tk.Text(stats_section, height=10, state='disabled', font=ModernStyle.FONT_MONO)
        self.db_stats_text.pack(fill=tk.X)
        
        actions_section = ttk.LabelFrame(db_frame, text="🔧 Database Actions", padding=10)
        actions_section.pack(fill=tk.X, pady=5)
        
        actions_grid = ttk.Frame(actions_section)
        actions_grid.pack(fill=tk.X)
        
        ttk.Button(actions_grid, text="🔄 Refresh Stats", command=self._update_db_stats).grid(row=0, column=0, padx=5, pady=2, sticky="ew")
        ttk.Button(actions_grid, text="📤 Export DB to JSON", command=self._export_db).grid(row=0, column=1, padx=5, pady=2, sticky="ew")
        ttk.Button(actions_grid, text="🗑️ Clear Scraped Data", command=self._clear_db_scraped).grid(row=1, column=0, padx=5, pady=2, sticky="ew")
        ttk.Button(actions_grid, text="💾 Backup Database", command=self._backup_db).grid(row=1, column=1, padx=5, pady=2, sticky="ew")
        
        actions_grid.columnconfigure(0, weight=1)
        actions_grid.columnconfigure(1, weight=1)
    
    def _create_status_bar(self):
        """Create modern status bar"""
        status_frame = ttk.Frame(self.root, relief=tk.SUNKEN)
        status_frame.pack(side=tk.BOTTOM, fill=tk.X)
        
        self.status_var = tk.StringVar()
        self.status_var.set("✅ Ready - Choose scraping mode and start")
        
        status_label = ttk.Label(status_frame, textvariable=self.status_var, font=ModernStyle.FONT_SMALL)
        status_label.pack(side=tk.LEFT, padx=10, pady=5)
        
        self.time_var = tk.StringVar()
        self._update_time()
        time_label = ttk.Label(status_frame, textvariable=self.time_var, font=ModernStyle.FONT_SMALL)
        time_label.pack(side=tk.RIGHT, padx=10, pady=5)
    
    def _update_time(self):
        """Update time display"""
        self.time_var.set(datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
        self.root.after(1000, self._update_time)
    
    # ==================== DATABASE METHODS ====================
    
    def _start_db_stats_monitor(self):
        """Auto-refresh DB stats every 2 seconds"""
        def monitor():
            while True:
                try:
                    self.root.after(0, self._update_db_stats)
                    import time
                    time.sleep(2)
                except:
                    import time
                    time.sleep(2)
        
        threading.Thread(target=monitor, daemon=True).start()
    
    def _update_db_stats(self):
        """✅ FIXED: Update database statistics including buffer products"""
        try:
            import sqlite3
            db_path = getattr(self.settings, "scraper_db_path", "data/wilo_scraper.db")
            
            # Get DB counts
            db_total = 0
            db_uploaded = 0
            
            if Path(db_path).exists():
                conn = sqlite3.connect(db_path)
                cur = conn.cursor()
                
                cur.execute("SELECT COUNT(*) FROM scraped_variants")
                db_total = cur.fetchone()[0]
                
                cur.execute("SELECT COUNT(*) FROM scraped_variants WHERE uploaded = 1")
                db_uploaded = cur.fetchone()[0]
                
                conn.close()
            
            # ✅ ADD: Get buffer products from scraper controller
            buffer_count = 0
            if self.scraper_controller and hasattr(self.scraper_controller, 'catalog_scraper'):
                catalog_scraper = self.scraper_controller.catalog_scraper
                if catalog_scraper and hasattr(catalog_scraper, 'get_ready_for_upload'):
                    try:
                        ready_variants = catalog_scraper.get_ready_for_upload() or []
                        buffer_count = len(ready_variants)
                    except:
                        pass
            
            # ✅ Calculate totals INCLUDING buffer
            total = db_total + buffer_count
            scraped = db_total + buffer_count
            pending = total - db_uploaded
            
            # Update labels
            self.db_total_label.config(text=f"Total: {total}")
            self.db_scraped_label.config(text=f"Scraped: {scraped}")
            self.db_uploaded_label.config(text=f"Uploaded: {db_uploaded}")
            self.db_pending_label.config(text=f"Pending: {pending}")
            
            # Update detailed stats
            self.db_stats_text.config(state='normal')
            self.db_stats_text.delete(1.0, tk.END)
            
            stats = f"Database Statistics\n"
            stats += f"{'=' * 50}\n\n"
            stats += f"In Database:             {db_total}\n"
            stats += f"In Buffer (ready):       {buffer_count}\n"
            stats += f"Total Variants:          {total}\n"
            stats += f"Uploaded to Shopify:     {db_uploaded}\n"
            stats += f"Pending Upload:          {pending}\n"
            stats += f"\nDatabase Location:\n{db_path}\n"
            
            self.db_stats_text.insert(1.0, stats)
            self.db_stats_text.config(state='disabled')
            
        except Exception as e:
            self.logger.error(f"Error updating DB stats: {e}")
    
    def _export_db(self):
        """Export database to JSON"""
        try:
            import sqlite3
            db_path = getattr(self.settings, "scraper_db_path", "data/wilo_scraper.db")
            
            if not Path(db_path).exists():
                messagebox.showwarning("No Database", "Database file not found")
                return
            
            file_path = filedialog.asksaveasfilename(
                title="Export Database",
                defaultextension=".json",
                initialfile=f"wilo_db_export_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
            )
            
            if not file_path:
                return
            
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            cur = conn.cursor()
            
            cur.execute("SELECT * FROM scraped_variants")
            rows = cur.fetchall()
            
            data = [dict(row) for row in rows]
            
            conn.close()
            
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
            
            messagebox.showinfo("Success", f"✅ Exported {len(data)} records to JSON!")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Export failed: {e}")
    
    def _clear_db_scraped(self):
        """Clear scraped data from database"""
        try:
            result = messagebox.askyesno(
                "Clear Database",
                "⚠️ Clear all scraped data?\n\nThis will delete all records but keep the database structure."
            )
            
            if not result:
                return
            
            import sqlite3
            db_path = getattr(self.settings, "scraper_db_path", "data/wilo_scraper.db")
            
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            
            cur.execute("DELETE FROM scraped_variants")
            conn.commit()
            conn.close()
            
            self._update_db_stats()
            messagebox.showinfo("Success", "✅ Database cleared!")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Failed to clear database: {e}")
    
    def _backup_db(self):
        """Backup database file"""
        try:
            import shutil
            db_path = getattr(self.settings, "scraper_db_path", "data/wilo_scraper.db")
            
            if not Path(db_path).exists():
                messagebox.showwarning("No Database", "Database file not found")
                return
            
            backup_name = f"wilo_scraper_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.db"
            backup_path = Path(db_path).parent / backup_name
            
            shutil.copy2(db_path, backup_path)
            
            messagebox.showinfo("Success", f"✅ Database backed up to:\n{backup_path}")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Backup failed: {e}")
    
    # ==================== SCRAPING METHODS ====================
    
    def toggle_pause(self):
        """Toggle pause/resume"""
        self.is_paused = not self.is_paused
        
        if self.is_paused:
            self.pause_button.config(text="▶️ Resume")
            self.status_var.set("⏸️ Paused - Click Resume to continue")
            if hasattr(self.scraper_controller, 'toggle_pause'):
                self.scraper_controller.toggle_pause()
        else:
            self.pause_button.config(text="⏸️ Pause")
            self.status_var.set("▶️ Resumed scraping...")
            if hasattr(self.scraper_controller, 'toggle_pause'):
                self.scraper_controller.toggle_pause()
    
    def update_progress(self, message, start_progress=False, stop_progress=False):
        """Update progress display"""
        self.status_var.set(message)
        self.progress_tracker.update_progress(message, start_progress, stop_progress)
        
        if start_progress:
            self.pause_button.config(state=tk.NORMAL)
        if stop_progress:
            self.pause_button.config(state=tk.DISABLED)
            self.is_paused = False
            self.pause_button.config(text="⏸️ Pause")
    
    def add_product(self, product_data):
        """Add product to results"""
        self.scraped_products.append(product_data)
        self.results_table.add_product(product_data)
        self._update_statistics()
        self._update_db_stats()
    
    def _update_statistics(self):
        """Update statistics display"""
        try:
            # ✅ FIXED: Get ALL products
            all_products = self.scraper_controller.get_all_products()
            
            if not all_products:
                return
            
            total = len(all_products)
            catalog = sum(1 for p in all_products if p.get('source') == 'catalog')
            
            categories = set(p.get('category', 'Unknown') for p in all_products)
            
            self.stats_text.config(state='normal')
            self.stats_text.delete(1.0, tk.END)
            
            stats = f"Total Products:      {total}\n"
            stats += f"Catalog Products:    {catalog}\n"
            stats += f"Unique Categories:   {len(categories)}\n\n"
            
            if all_products:
                last = all_products[-1]
                stats += f"Last Added:\n{last.get('name', 'Unknown')[:40]}...\n"
            
            self.stats_text.insert(1.0, stats)
            self.stats_text.config(state='disabled')
            
        except Exception as e:
            self.logger.error(f"Error updating statistics: {e}")
    
    # ==================== EXPORT METHODS ====================
    
    def export_csv(self):
        """✅ FIXED: Export ALL results to CSV"""
        try:
            # ✅ Get ALL products including buffer
            products = self.scraper_controller.get_all_products()
            
            if not products:
                messagebox.showwarning("No Data", "No products to export")
                return
            
            file_path = filedialog.asksaveasfilename(
                title="Export to CSV",
                defaultextension=".csv",
                initialfile=f"wilo_products_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv",
                filetypes=[("CSV files", "*.csv"), ("All files", "*.*")]
            )
            
            if not file_path:
                return
            
            with open(file_path, 'w', newline='', encoding='utf-8') as f:
                fieldnames = ['name', 'sku', 'article_number', 'category', 'weight_kg', 'product_url']
                writer = csv.DictWriter(f, fieldnames=fieldnames, extrasaction='ignore')
                writer.writeheader()
                
                for product in products:
                    writer.writerow(product)
            
            messagebox.showinfo("Success", f"✅ Exported {len(products)} products to CSV!")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ CSV export failed: {e}")
    
    def export_json(self):
        """✅ FIXED: Export ALL results to JSON"""
        try:
            # ✅ Get ALL products including buffer
            products = self.scraper_controller.get_all_products()
            
            if not products:
                messagebox.showwarning("No Data", "No products to export")
                return
            
            file_path = filedialog.asksaveasfilename(
                title="Export to JSON",
                defaultextension=".json",
                initialfile=f"wilo_products_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json",
                filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
            )
            
            if not file_path:
                return
            
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(products, f, indent=2, ensure_ascii=False)
            
            messagebox.showinfo("Success", f"✅ Exported {len(products)} products to JSON!")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ JSON export failed: {e}")
    
    # ==================== OTHER METHODS ====================
    
    def quick_shopify_upload(self):
        """Quick Shopify upload"""
        try:
            products = self.scraper_controller.get_all_products()
            
            if not products:
                messagebox.showwarning("No Products", "No products to upload.")
                return
            
            self.notebook.select(1)
            self.shopify_config.upload_scraped_products()
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Quick upload failed: {e}")
    
    def view_results(self):
        """View detailed results"""
        products = self.scraper_controller.get_all_products()
        
        if not products:
            messagebox.showinfo("No Results", "No products to display")
            return
        
        messagebox.showinfo("Results", f"Total products available: {len(products)}")
    
    def clear_all_results(self):
        """Clear all results"""
        try:
            products = self.scraper_controller.get_all_products()
            
            if not products:
                messagebox.showinfo("No Data", "No products to clear.")
                return
            
            result = messagebox.askyesno(
                "Clear All Results",
                f"Clear all {len(products)} scraped products?\n\nThis cannot be undone."
            )
            
            if result:
                self.scraped_products.clear()
                if hasattr(self.scraper_controller, 'clear_results'):
                    self.scraper_controller.clear_results()
                self.results_table.clear()
                self._update_statistics()
                self.status_var.set("All results cleared")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Failed to clear results: {e}")
    
    def clear_results(self):
        """Clear results table"""
        try:
            result = messagebox.askyesno(
                "Clear Results",
                "Clear results table?\n\nThis will not affect scraped products."
            )
            
            if result:
                self.results_table.clear()
                self.status_var.set("Results table cleared")
            
        except Exception as e:
            messagebox.showerror("Error", f"❌ Failed to clear results: {e}")