# gui/widgets/enhanced_scraper_controller.py
"""
Enhanced scraper controller widget - CLEAN VERSION
- Chunked upload integration
- Full UI controls
- Non-blocking with pause/resume
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
from typing import Any, Dict, List, Optional

from scraper.wilo_catalog_scraper import WiloCatalogScraper
from gui.widgets.browser_settings import BrowserSettings
from gui.widgets.catalog_url_manager import CatalogURLManager
from utils.logger import get_logger


# =================== Scrollable Frame ===================
class ScrollableFrame(ttk.Frame):
    """Scrollable container for content"""
    def __init__(self, parent, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self._canvas = tk.Canvas(self, highlightthickness=0, bd=0)
        self._vbar = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._vbar.set)

        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._vbar.grid(row=0, column=1, sticky="ns")

        self.inner = ttk.Frame(self._canvas)
        self._win = self._canvas.create_window((0, 0), window=self.inner, anchor="nw")

        self.inner.bind("<Configure>", self._on_inner_configure)
        self.bind("<Configure>", self._on_outer_configure)

        self._canvas.bind("<Enter>", lambda _e: self._bind_mousewheel(True))
        self._canvas.bind("<Leave>", lambda _e: self._bind_mousewheel(False))

    def _bind_mousewheel(self, on: bool):
        if on:
            self._canvas.bind_all("<MouseWheel>", self._on_mousewheel, add="+")
            self._canvas.bind_all("<Button-4>", self._on_mousewheel_linux, add="+")
            self._canvas.bind_all("<Button-5>", self._on_mousewheel_linux, add="+")
        else:
            self._canvas.unbind_all("<MouseWheel>")
            self._canvas.unbind_all("<Button-4>")
            self._canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        delta = -1 if event.delta > 0 else 1
        if abs(event.delta) >= 120:
            delta = int(-event.delta / 120)
        self._canvas.yview_scroll(delta, "units")

    def _on_mousewheel_linux(self, event):
        if event.num == 4:
            self._canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self._canvas.yview_scroll(1, "units")

    def _on_inner_configure(self, _event=None):
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._canvas.itemconfigure(self._win, width=self._canvas.winfo_width())

    def _on_outer_configure(self, _event=None):
        self._canvas.itemconfigure(self._win, width=self._canvas.winfo_width())


# =================== Enhanced Scraper Controller ===================
class EnhancedScraperController(ttk.LabelFrame):
    """Complete scraper controller with chunked upload support"""

    def __init__(self, parent, settings):
        super().__init__(parent, text="Catalog Scraping Controls", padding="10")

        self.parent = parent
        self.settings = settings
        self.scraped_products: List[Dict[str, Any]] = []
        self.catalog_scraper: Optional[WiloCatalogScraper] = None
        self.is_scraping = False

        # UI variables
        self.scope_var = tk.StringVar(value="limit")
        self.limit_var = tk.StringVar(value=str(getattr(settings, "scrape_limit", 10) or 10))
        self.background_var = tk.BooleanVar(value=bool(getattr(settings, "no_focus", False)))
        self.force_var = tk.BooleanVar(value=bool(getattr(settings, "force_rescrape", False)))

        # External callbacks (optional)
        self.progress_callback = None
        self.products_callback = None

        self._build_ui()
        self._start_status_monitor()

    # =================== CRITICAL: Chunked Upload Methods ===================

    def get_scraped_products(self) -> List[Dict[str, Any]]:
        """DEPRECATED: Use get_all_products()"""
        return self.get_all_products()

    def get_all_products(self) -> List[Dict[str, Any]]:
        """Get ALL products including ready-for-upload buffer"""
        all_products: List[Dict[str, Any]] = list(self.scraped_products)
        
        try:
            if self.catalog_scraper and hasattr(self.catalog_scraper, "get_ready_for_upload"):
                ready_variants = self.catalog_scraper.get_ready_for_upload() or []
                
                if isinstance(ready_variants, list):
                    if len(all_products) > 0:
                        self.logger.info(
                            f"✅ get_all_products: {len(self.scraped_products)} + {len(ready_variants)} = {len(all_products)}"
                        )
        except Exception as e:
            self.logger.warning(f"⚠️ get_all_products error: {e}")
        
        return all_products

    def mark_as_uploaded(self, uploaded_skus: List[str]) -> None:
        """Mark products as uploaded"""
        if not uploaded_skus:
            return

        try:
            # Remove from local list
            self.scraped_products = [p for p in self.scraped_products if p.get("sku") not in uploaded_skus]

            # Clear from coordinator
            if self.catalog_scraper and hasattr(self.catalog_scraper, "clear_uploaded"):
                self.catalog_scraper.clear_uploaded(uploaded_skus)
                self.logger.info(f"✅ Marked {len(uploaded_skus)} as uploaded")
        except Exception as e:
            self.logger.warning(f"⚠️ mark_as_uploaded error: {e}")
        finally:
            # Refresh UI count
            self.product_count_var.set(str(self._get_ready_product_count()))

    # =================== UI Building ===================

    def _build_ui(self):
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        scroller = ScrollableFrame(self)
        scroller.grid(row=0, column=0, sticky="nsew")
        body = scroller.inner
        body.grid_columnconfigure(0, weight=1)

        # Catalog URL Manager
        self.catalog_manager = CatalogURLManager(body, self.settings)
        self.catalog_manager.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        # Product Scope
        limit_frame = ttk.LabelFrame(body, text="Product Extraction Settings", padding=6)
        limit_frame.grid(row=1, column=0, sticky="ew", pady=(0, 8))

        row1 = ttk.Frame(limit_frame)
        row1.pack(fill="x")
        ttk.Label(row1, text="Scope:").pack(side="left")
        ttk.Radiobutton(row1, text="Limit first N", variable=self.scope_var, value="limit").pack(
            side="left", padx=6
        )
        ttk.Radiobutton(row1, text="All (unlimited)", variable=self.scope_var, value="all").pack(side="left")

        row2 = ttk.Frame(limit_frame)
        row2.pack(fill="x", pady=(4, 0))
        ttk.Label(row2, text="N:").pack(side="left")
        ttk.Entry(row2, textvariable=self.limit_var, width=8).pack(side="left", padx=6)


        # Chunk Settings
        chunk_frame = ttk.LabelFrame(body, text="Upload Chunk Settings", padding=6)
        chunk_frame.grid(row=2, column=0, sticky="ew", pady=(0, 8))

        chunk_row = ttk.Frame(chunk_frame)
        chunk_row.pack(fill="x")
        ttk.Label(chunk_row, text="Products per upload chunk:").pack(side="left")
        self.chunk_size_var = tk.IntVar(value=210)  # Default 30
        ttk.Spinbox(chunk_row, from_=10, to=100, textvariable=self.chunk_size_var, width=8).pack(side="left", padx=6)
        ttk.Label(chunk_row, text="(Scraper will pause after this many products)", font=("Arial", 8)).pack(side="left", padx=5)

        # Browser Settings
        bs_frame = ttk.LabelFrame(body, text="Browser Settings", padding=6)
        bs_frame.grid(row=2, column=0, sticky="ew", pady=(0, 8))
        self.browser_settings = BrowserSettings(bs_frame, self.settings)
        self.browser_settings.pack(fill="x")

        # Additional Options
        flags_frame = ttk.LabelFrame(body, text="Additional Options", padding=6)
        flags_frame.grid(row=3, column=0, sticky="ew", pady=(0, 8))
        ttk.Checkbutton(flags_frame, text="Run in background", variable=self.background_var).pack(anchor="w")
        ttk.Checkbutton(flags_frame, text="Force re-scrape", variable=self.force_var).pack(anchor="w")

        # Control Buttons
        buttons = ttk.Frame(body)
        buttons.grid(row=4, column=0, sticky="ew", pady=(6, 8))

        self.start_button = ttk.Button(buttons, text="🚀 Start Scraping", command=self.start_scraping)
        self.start_button.grid(row=0, column=0, sticky="w")

        self.stop_button = ttk.Button(buttons, text="⏹ Stop", command=self.stop_scraping, state="disabled")
        self.stop_button.grid(row=0, column=1, sticky="w", padx=(6, 0))

        self.pause_button = ttk.Button(buttons, text="⏸️ Pause", command=self.toggle_pause, state="disabled")
        self.pause_button.grid(row=0, column=2, sticky="w", padx=(6, 0))

        # Quick Actions
        quick = ttk.Frame(body)
        quick.grid(row=5, column=0, sticky="w", pady=(0, 8))
        ttk.Button(quick, text="📊 View Results", command=self.show_results).pack(side="left", padx=(0, 6))
        ttk.Button(quick, text="🔄 Clear All", command=self.clear_results).pack(side="left")

        # Status
        status = ttk.LabelFrame(body, text="Status", padding=6)
        status.grid(row=6, column=0, sticky="ew")
        status.grid_columnconfigure(0, weight=1)

        self.status_var = tk.StringVar(value="Ready")
        ttk.Label(status, textvariable=self.status_var).grid(row=0, column=0, sticky="w")

        self.progress_bar = ttk.Progressbar(status, mode="indeterminate")
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        count_frame = ttk.Frame(status)
        count_frame.grid(row=2, column=0, sticky="w", pady=(4, 0))
        ttk.Label(count_frame, text="Extracted Products:").pack(side="left")
        self.product_count_var = tk.StringVar(value="0")
        ttk.Label(count_frame, textvariable=self.product_count_var, font=("Arial", 11, "bold")).pack(
            side="left", padx=5
        )

    # =================== Status Monitoring ===================

    def _start_status_monitor(self):
        def monitor():
            while True:
                try:
                    if self.catalog_scraper:
                        is_running = bool(getattr(self.catalog_scraper, "is_running", False))
                        is_paused = bool(getattr(self.catalog_scraper, "is_paused", False))
                        
                        if hasattr(self.catalog_scraper, "is_paused_state"):
                            try:
                                is_paused = bool(self.catalog_scraper.is_paused_state())
                            except Exception:
                                pass

                        if is_running and is_paused:
                            self.after(0, lambda: self._update_pause_button("▶️ Resume", "normal"))
                        elif is_running and not is_paused:
                            self.after(0, lambda: self._update_pause_button("⏸ Pause", "normal"))
                        else:
                            self.after(0, lambda: self._update_pause_button("⏸ Pause", "disabled"))

                        count = self._get_ready_product_count()
                        self.after(0, lambda c=count: self.product_count_var.set(str(c)))

                    time.sleep(0.5)
                except Exception:
                    time.sleep(1)

        threading.Thread(target=monitor, daemon=True).start()

    def _update_pause_button(self, text: str, state: str):
        try:
            self.pause_button.config(text=text, state=state)
        except Exception:
            pass

    def _get_ready_product_count(self) -> int:
        count = len(self.scraped_products)
        if self.catalog_scraper and hasattr(self.catalog_scraper, "get_ready_for_upload"):
            try:
                count += len(self.catalog_scraper.get_ready_for_upload() or [])
            except Exception:
                pass
        return count

    # =================== Scraping Control ===================

    def start_scraping(self):
        if self.is_scraping:
            messagebox.showwarning("Warning", "Scraping already in progress")
            return

        try:
            # Apply browser settings
            bs = self.browser_settings.get_settings()
            self.settings.headless_mode = bs.get("headless_mode", False)
            self.settings.browser_timeout = bs.get("browser_timeout", 30)
            self.settings.page_load_delay = bs.get("page_load_delay", 2)
            self.settings.no_focus = self.background_var.get()
            self.settings.background = self.background_var.get()
            self.settings.force_rescrape = self.force_var.get()

            # Determine limit
            max_products = None if self.scope_var.get() == "all" else self._read_limit()
            self.settings.scrape_limit = max_products

            # Get catalogs
            catalog_list = self.catalog_manager.get_catalog_list()
            if not catalog_list:
                messagebox.showerror("Error", "No catalog URLs configured!")
                return

            # Create scraper
            self.catalog_scraper = WiloCatalogScraper(self.settings)
            # Set chunk size from UI
            if hasattr(self.catalog_scraper, 'coordinator') and self.catalog_scraper.coordinator:
                self.catalog_scraper.coordinator._chunk_size = self.chunk_size_var.get()
            if hasattr(self.catalog_scraper, "set_progress_callback"):
                self.catalog_scraper.set_progress_callback(self._update_progress)
            if hasattr(self.catalog_scraper, "set_products_callback"):
                self.catalog_scraper.set_products_callback(self._add_product)
            if hasattr(self.catalog_scraper, "set_catalog_list"):
                self.catalog_scraper.set_catalog_list(catalog_list)

            # UI state
            self.is_scraping = True
            self.scraped_products.clear()
            self.start_button.config(state="disabled")
            self.stop_button.config(state="normal")
            self.pause_button.config(state="normal")
            self.progress_bar.start(10)
            self.status_var.set("Scraping...")

            # Start worker thread
            threading.Thread(
                target=self._catalog_scraping_worker, args=(max_products,), daemon=True
            ).start()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to start: {e}")
            self._reset_ui()

    def _catalog_scraping_worker(self, max_products):
        try:
            products = self.catalog_scraper.start_scraping(max_products)  # type: ignore[arg-type]
            if isinstance(products, list) and products:
                self.scraped_products.extend(products)
            self.after(0, lambda: self._on_scraping_completed(len(products or [])))
        except Exception as e:
            self.after(0, lambda: self._on_scraping_failed(str(e)))

    def _update_progress(self, message: str, *args, **kwargs):
        self.status_var.set(message)
        if self.progress_callback:
            try:
                self.progress_callback(message)
            except Exception:
                pass

    def _add_product(self, product_data: Dict[str, Any]):
        self.scraped_products.append(product_data)
        if self.products_callback:
            try:
                self.products_callback(product_data)
            except Exception:
                pass

    def _on_scraping_completed(self, count: int):
        self._reset_ui()
        self.status_var.set(f"Complete! Found {count} products")
        messagebox.showinfo("Complete", f"✅ Scraped {count} products!")

    def _on_scraping_failed(self, error: str):
        self._reset_ui()
        self.status_var.set("Failed")
        messagebox.showerror("Error", f"❌ Scraping failed: {error}")

    def _reset_ui(self):
        self.is_scraping = False
        self.start_button.config(state="normal")
        self.stop_button.config(state="disabled")
        self.pause_button.config(state="disabled", text="⏸️ Pause")
        try:
            self.progress_bar.stop()
        except Exception:
            pass

    def stop_scraping(self):
        if self.catalog_scraper and hasattr(self.catalog_scraper, "stop"):
            try:
                self.catalog_scraper.stop()
            except Exception:
                pass
        self._reset_ui()

    def toggle_pause(self):
        try:
            if not self.catalog_scraper:
                return

            if hasattr(self.catalog_scraper, "is_paused_state"):
                paused = bool(self.catalog_scraper.is_paused_state())
            else:
                paused = bool(getattr(self.catalog_scraper, "is_paused", False))

            if paused:
                self.catalog_scraper.resume()
                self.status_var.set("▶️ Resumed")
                self.pause_button.configure(text="⏸ Pause", state="normal")
            else:
                self.catalog_scraper.pause()
                self.status_var.set("⏸️ Paused - Click Resume to continue")
                self.pause_button.configure(text="▶️ Resume", state="normal")
        except Exception as e:
            self.logger.error(f"Pause error: {e}")
            messagebox.showerror("Error", f"Failed to toggle pause: {e}")

    def show_results(self):
        products = self.get_all_products()
        if not products:
            messagebox.showinfo("No Results", "No products scraped yet")
            return
        messagebox.showinfo("Results", f"Total products: {len(products)}")

    def clear_results(self):
        if not self.scraped_products:
            messagebox.showinfo("No Data", "Nothing to clear")
            return

        if messagebox.askyesno("Clear", f"Clear {len(self.scraped_products)} products?"):
            self.scraped_products.clear()
            self.product_count_var.set("0")

    def _read_limit(self) -> int:
        try:
            v = int(self.limit_var.get().strip())
            return max(1, min(v, 1_000_000))
        except Exception:
            return 10

    # =================== External callback setters ===================

    def set_progress_callback(self, callback):
        self.progress_callback = callback

    def set_products_callback(self, callback):
        self.products_callback = callback

    # =================== Logger ===================

    @property
    def logger(self):
        return get_logger(__name__)