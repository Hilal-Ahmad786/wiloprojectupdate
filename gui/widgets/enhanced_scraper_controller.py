# gui/widgets/enhanced_scraper_controller.py
"""
Enhanced scraper controller widget - ENGLISH VERSION
- Left pane is scrollable (no cut-off on small screens)
- Scope: "All" (unlimited) or "Limit first N" with any positive integer
- Listing Filter (apply/clear) wired to settings
- Browser settings via BrowserSettings widget
- Extra flags: run in background (no focus), force re-scrape
- Leaner vertical spacing + collapsible info to show more options up-front
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading

from scraper.wilo_catalog_scraper import WiloCatalogScraper
from gui.widgets.browser_settings import BrowserSettings
from gui.widgets.catalog_url_manager import CatalogURLManager


# ---- Scrollable container (compact, cross-platform wheel) -------------------
class ScrollableFrame(ttk.Frame):
    """A simple scrollable region that hosts a single inner frame."""

    def __init__(self, parent, *args, **kwargs):
        super().__init__(parent, *args, **kwargs)

        self.columnconfigure(0, weight=1)
        self.rowconfigure(0, weight=1)

        self._canvas = tk.Canvas(self, highlightthickness=0, bd=0)
        self._vbar = ttk.Scrollbar(self, orient="vertical", command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=self._vbar.set)

        self._canvas.grid(row=0, column=0, sticky="nsew")
        self._vbar.grid(row=0, column=1, sticky="ns")

        # The real content lives in this inner frame
        self.inner = ttk.Frame(self._canvas)
        self._win = self._canvas.create_window((0, 0), window=self.inner, anchor="nw")

        # Keep canvas region in sync with inner's requested size
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.bind("<Configure>", self._on_outer_configure)

        # Mouse wheel bindings (Windows/macOS) and Linux buttons
        self._canvas.bind("<Enter>", lambda _e: self._bind_mousewheel(True))
        self._canvas.bind("<Leave>", lambda _e: self._bind_mousewheel(False))

    # ---- mousewheel helpers
    def _bind_mousewheel(self, on: bool):
        fn = self._on_mousewheel
        fn_lin = self._on_mousewheel_linux
        target = self._canvas
        if on:
            target.bind_all("<MouseWheel>", fn, add="+")     # Windows/macOS
            target.bind_all("<Button-4>", fn_lin, add="+")   # Linux
            target.bind_all("<Button-5>", fn_lin, add="+")
        else:
            target.unbind_all("<MouseWheel>")
            target.unbind_all("<Button-4>")
            target.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        # macOS uses small deltas; normalize to "units"
        delta = -1 if event.delta > 0 else 1
        # On Windows event.delta is +/-120 * n; normalize:
        if abs(event.delta) >= 120:
            delta = int(-event.delta / 120)
        self._canvas.yview_scroll(delta, "units")

    def _on_mousewheel_linux(self, event):
        if event.num == 4:
            self._canvas.yview_scroll(-1, "units")
        elif event.num == 5:
            self._canvas.yview_scroll(1, "units")

    # ---- geometry sync
    def _on_inner_configure(self, _event=None):
        # Update scrollregion and force inner width == canvas width
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))
        self._canvas.itemconfigure(self._win, width=self._canvas.winfo_width())

    def _on_outer_configure(self, _event=None):
        self._canvas.itemconfigure(self._win, width=self._canvas.winfo_width())


class EnhancedScraperController(ttk.LabelFrame):
    """Enhanced controller for catalog scraper only - ENGLISH VERSION"""

    def __init__(self, parent, settings):
        super().__init__(parent, text="Catalog Scraping Controls", padding="10")

        self.parent = parent
        self.settings = settings
        self.scraped_products = []

        self.catalog_scraper = None
        self.is_scraping = False

        self.progress_callback = None
        self.products_callback = None

        # UI state variables
        self.filter_var = tk.StringVar(value=getattr(self.settings, "catalog_filter_text", ""))
        self.scope_var = tk.StringVar(value="limit")
        self.limit_var = tk.StringVar(value=str(getattr(self.settings, "scrape_limit", 10) or 10))
        self.background_var = tk.BooleanVar(
            value=bool(getattr(self.settings, "no_focus", False) or getattr(self.settings, "background", False))
        )
        self.force_var = tk.BooleanVar(value=bool(getattr(self.settings, "force_rescrape", False)))

        self._build_ui()

    # ---------------- UI ---------------- #
    def _build_ui(self):
        # Whole controller scrollable so nothing is cut off
        self.rowconfigure(0, weight=1)
        self.columnconfigure(0, weight=1)

        scroller = ScrollableFrame(self)
        scroller.grid(row=0, column=0, sticky="nsew")
        body = scroller.inner
        # --- Catalog URL Manager (NEW) ---
        self.catalog_manager = CatalogURLManager(body, self.settings)
        self.catalog_manager.grid(row=0, column=0, sticky="ew", pady=(0, 8))

        # Let top-level grids stretch
        body.grid_columnconfigure(0, weight=1)

        # Shared paddings
        pady_section = (2, 8)
        pady_dense = (1, 4)

        # --- Scraper Info (collapsible to save space) ---
        info = ttk.LabelFrame(body, text="Scraper Information", padding=6)
        info.grid(row=1, column=0, sticky="ew", pady=pady_section)
        info.grid_columnconfigure(0, weight=1)

        top_row = ttk.Frame(info)
        top_row.grid(row=0, column=0, sticky="ew")
        top_row.grid_columnconfigure(0, weight=1)

        brief = ttk.Label(
            top_row,
            text="✅ H1 names • ✅ real descriptions • ✅ multiple images • ✅ tables • ✅ works on all cards",
            justify="left",
            wraplength=700,
        )
        brief.grid(row=0, column=0, sticky="w")

        self._info_open = tk.BooleanVar(value=False)
        toggle = ttk.Button(
            top_row,
            text="Details ▾",
            width=10,
            command=lambda: self._toggle_info(details, toggle),
        )
        toggle.grid(row=0, column=1, sticky="e", padx=(8, 0))

        details = ttk.Label(
            info,
            text=("🆕 Catalog Scraper (wilo.com/katalog)\n"
                  "🧩 NEW: Listing Filter — type a checkbox label (e.g., 'Wasserversorgungspumpe')"),
            justify="left",
        )
        # start collapsed
        details.grid_remove()

        # --- Product Scope / Limit ---
        limit_frame = ttk.LabelFrame(body, text="Product Extraction Settings", padding=6)
        limit_frame.grid(row=2, column=0, sticky="ew", pady=pady_dense)
        limit_frame.grid_columnconfigure(0, weight=1)

        row1 = ttk.Frame(limit_frame)
        row1.grid(row=0, column=0, sticky="w")
        ttk.Label(row1, text="Scope:").pack(side="left")
        ttk.Radiobutton(row1, text="Limit first N cards", variable=self.scope_var, value="limit").pack(side="left", padx=6)
        ttk.Radiobutton(row1, text="All cards (until page ends)", variable=self.scope_var, value="all").pack(side="left", padx=6)

        row2 = ttk.Frame(limit_frame)
        row2.grid(row=1, column=0, sticky="w", pady=(2, 0))
        ttk.Label(row2, text="N:").pack(side="left")
        ent_limit = ttk.Entry(row2, textvariable=self.limit_var, width=8)
        ent_limit.pack(side="left", padx=6)
        ttk.Label(row2, text="(any positive number)").pack(side="left")

        # Enter on the limit box should start immediately (nice UX)
        ent_limit.bind("<Return>", lambda _e: self.start_scraping())

        # --- Listing Filter ---
        filter_frame = ttk.LabelFrame(body, text="Listing Filter (optional)", padding=6)
        filter_frame.grid(row=3, column=0, sticky="ew", pady=pady_dense)
        filter_frame.grid_columnconfigure(1, weight=1)

        ttk.Label(filter_frame, text="Checkbox label to select:").grid(row=0, column=0, sticky="w")
        ent_filter = ttk.Entry(filter_frame, textvariable=self.filter_var)
        ent_filter.grid(row=0, column=1, sticky="ew", padx=6)
        ttk.Button(filter_frame, text="Apply to Scraper", command=self._apply_filter_text).grid(row=0, column=2, padx=6)
        ttk.Button(filter_frame, text="Clear", command=self._clear_filter_text).grid(row=0, column=3)
        ttk.Label(filter_frame, text="Example: Wasserversorgungspumpe").grid(
            row=1, column=0, columnspan=4, sticky="w", pady=(3, 0)
        )

        # --- Browser Settings (headless / delay / timeout) ---
        bs_holder = ttk.LabelFrame(body, text="Browser Settings", padding=6)
        bs_holder.grid(row=4, column=0, sticky="ew", pady=pady_dense)
        bs_holder.grid_columnconfigure(0, weight=1)

        self.browser_settings = BrowserSettings(bs_holder, self.settings)
        self.browser_settings.grid(row=0, column=0, sticky="ew")

        # --- Extra flags ---
        flags = ttk.LabelFrame(body, text="Additional Options", padding=6)
        flags.grid(row=5, column=0, sticky="ew", pady=pady_dense)
        ttk.Checkbutton(
            flags, text="Run in background (don’t steal focus)", variable=self.background_var
        ).grid(row=0, column=0, sticky="w")
        ttk.Checkbutton(
            flags, text="Force re-scrape (ignore DB cache)", variable=self.force_var
        ).grid(row=0, column=1, sticky="w", padx=(10, 0))

        # --- Control Buttons (single row) ---
        buttons = ttk.Frame(body)
        buttons.grid(row=6, column=0, sticky="ew", pady=(6, 8))
        buttons.grid_columnconfigure(0, weight=1)
        self.start_button = ttk.Button(buttons, text="🚀 Start Catalog Scraping", command=self.start_scraping)
        self.start_button.grid(row=0, column=0, sticky="w")
        self.stop_button = ttk.Button(buttons, text="⏹ Stop Scraping", command=self.stop_scraping, state="disabled")
        self.stop_button.grid(row=0, column=1, sticky="w", padx=(6, 0))
        self.pause_button = ttk.Button(buttons, text="⏸️ Pause", command=self.toggle_pause, state="disabled")
        self.pause_button.grid(row=0, column=2, sticky="w", padx=(6, 0))
        ttk.Button(buttons, text="🧪 Test Navigation", command=self.test_navigation).grid(row=0, column=2, sticky="w", padx=(6, 0))

        # --- Quick actions ---
        quick = ttk.Frame(body)
        quick.grid(row=7, column=0, sticky="w", pady=(0, 6))
        ttk.Button(quick, text="📊 View Results", command=self.show_results).pack(side="left", padx=(0, 6))
        ttk.Button(quick, text="🔄 Clear All", command=self.clear_results).pack(side="left")

        # --- Status + progress (compact) ---
        status = ttk.LabelFrame(body, text="Status", padding=6)
        status.grid(row=8, column=0, sticky="ew", pady=(0, 8))
        status.grid_columnconfigure(0, weight=1)
        self.status_var = tk.StringVar(value="Ready to start catalog scraping")
        ttk.Label(status, textvariable=self.status_var).grid(row=0, column=0, sticky="w")
        self.progress_bar = ttk.Progressbar(status, mode="indeterminate")
        self.progress_bar.grid(row=1, column=0, sticky="ew", pady=(4, 0))

        count = ttk.Frame(status)
        count.grid(row=2, column=0, sticky="w", pady=(4, 0))
        ttk.Label(count, text="Extracted Products:").pack(side="left")
        self.product_count_var = tk.StringVar(value="0")
        ttk.Label(count, textvariable=self.product_count_var, font=("Arial", 11, "bold")).pack(side="left", padx=5)

    def _toggle_info(self, details_label: ttk.Label, btn: ttk.Button):
        self._info_open.set(not self._info_open.get())
        if self._info_open.get():
            details_label.grid()  # show
            btn.configure(text="Details ▴")
        else:
            details_label.grid_remove()  # hide
            btn.configure(text="Details ▾")

    # ---------------- callbacks hooks ---------------- #
    def set_progress_callback(self, callback):
        self.progress_callback = callback

    def set_products_callback(self, callback):
        self.products_callback = callback

    # ---------------- actions ---------------- #
    def start_scraping(self):
        if self.is_scraping:
            return
        try:
            # Pull browser settings
            bs = self.browser_settings.get_settings()
            self.settings.headless_mode = bs.get('headless_mode', getattr(self.settings, "headless_mode", False))
            self.settings.browser_timeout = bs.get('browser_timeout', getattr(self.settings, "browser_timeout", 30))
            self.settings.page_load_delay = bs.get('page_load_delay', getattr(self.settings, "page_load_delay", 2))

            # Flags
            self.settings.no_focus = bool(self.background_var.get())
            self.settings.background = bool(self.background_var.get())
            self.settings.force_rescrape = bool(self.force_var.get())

            # Scope
            if self.scope_var.get() == "all":
                max_products = None  # unlimited
                self.settings.scrape_limit = None
            else:
                max_products = self._read_limit()
                self.settings.scrape_limit = max_products

            # UI state
            self.is_scraping = True
            self.start_button.configure(state="disabled")
            self.stop_button.configure(state="normal")
            self.pause_button.configure(state="normal")


            self.progress_bar.start(10)

            # Get catalog list from manager
            catalog_list = self.catalog_manager.get_catalog_list()
            
            if not catalog_list:
                messagebox.showerror("Error", "No catalog URLs configured!\n\nPlease add at least one catalog URL.")
                self._reset_ui()
                return
            
            # Scraper
            self.catalog_scraper = WiloCatalogScraper(self.settings)
            self.catalog_scraper.set_progress_callback(self._update_progress)
            self.catalog_scraper.set_products_callback(self._add_product)
            
            # Set catalog list (multiple URLs with filters)
            self.catalog_scraper.set_catalog_list(catalog_list)




            setattr(self.settings, "catalog_filter_text", current_filter)

            scope_text = "ALL cards" if max_products is None else f"first {max_products} cards"
            catalog_count = len(catalog_list)
            total_filters = sum(len(cat['stichworts']) for cat in catalog_list)
            
            self.status_var.set(
                f"Starting scraping {catalog_count} catalog(s) with {total_filters} filter(s) ({scope_text})..."
            )

            threading.Thread(target=self._catalog_scraping_worker, args=(max_products,), daemon=True).start()

        except Exception as e:
            messagebox.showerror("Error", f"Failed to start scraping: {e}")
            self._reset_ui()

    def _catalog_scraping_worker(self, max_products):
        try:
            products = self.catalog_scraper.start_scraping(max_products)
            self.scraped_products.extend(products)
            self.after(0, self._on_scraping_completed, len(products), "catalog")
        except Exception as e:
            self.after(0, self._on_scraping_failed, str(e))

    def _update_progress(self, message, start_progress=False, stop_progress=False):
        self.status_var.set(message)
        if start_progress:
            try:
                self.progress_bar.start(10)
            except Exception:
                pass
        if stop_progress:
            try:
                self.progress_bar.stop()
            except Exception:
                pass
        if self.progress_callback:
            self.progress_callback(message, start_progress, stop_progress)

    def _add_product(self, product_data):
        self.scraped_products.append(product_data)
        self.product_count_var.set(str(len(self.scraped_products)))
        if self.products_callback:
            self.products_callback(product_data)

    def _on_scraping_completed(self, product_count, _scraper_type):
        self._reset_ui()
        self.status_var.set(f"Catalog scraping completed! Found {product_count} products")
        message = (
            "✅ Catalog scraping completed!\n\n"
            f"Found {product_count} new products\n"
            f"Total products: {len(self.scraped_products)}"
        )
        messagebox.showinfo("Scraping Complete", message)

    def _on_scraping_failed(self, error_message):
        self._reset_ui()
        self.status_var.set("Scraping failed")
        messagebox.showerror("Error", f"❌ Scraping failed: {error_message}")

    def _reset_ui(self):
        self.is_scraping = False
        self.start_button.configure(state="normal")
        self.stop_button.configure(state="disabled")
        self.progress_bar.stop()
        self.pause_button.configure(state="disabled", text="⏸️ Pause")

    def stop_scraping(self):
        if self.catalog_scraper:
            try:
                self.catalog_scraper.stop()
            except Exception:
                pass
        self.status_var.set("Stopping scraping...")
        self._reset_ui()

    def test_navigation(self):
        try:
            self.status_var.set("Testing navigation...")
            self.settings.no_focus = bool(self.background_var.get())
            self.settings.background = bool(self.background_var.get())
            self.settings.force_rescrape = bool(self.force_var.get())
            setattr(self.settings, "catalog_filter_text", (self.filter_var.get() or "").strip())

            test_scraper = WiloCatalogScraper(self.settings)
            test_scraper.set_progress_callback(self._update_progress)
            test_scraper.set_filter_text((self.filter_var.get() or "").strip())

            threading.Thread(target=self._test_navigation_worker, args=(test_scraper,), daemon=True).start()
        except Exception as e:
            messagebox.showerror("Error", f"Navigation test failed: {e}")

    def _test_navigation_worker(self, test_scraper):
        try:
            success = test_scraper.test_navigation()
            self.after(0, self._on_navigation_test_completed, success)
        except Exception as e:
            self.after(0, self._on_navigation_test_failed, str(e))

    def _on_navigation_test_completed(self, success):
        if success:
            self.status_var.set("Navigation test successful!")
            messagebox.showinfo("Success", "✅ Navigation test successful!")
        else:
            self.status_var.set("Navigation test failed")
            messagebox.showerror("Error", "❌ Navigation test failed")

    def _on_navigation_test_failed(self, error_message):
        self.status_var.set("Navigation test failed")
        messagebox.showerror("Error", f"❌ Navigation test failed: {error_message}")

    def show_results(self):
        if not self.scraped_products:
            messagebox.showinfo("No Results", "No products have been scraped yet.")
            return
        win = tk.Toplevel(self)
        win.title("Scraping Results")
        win.geometry("800x600")

        # Scrollable text
        frame = ttk.Frame(win)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        txt = tk.Text(frame, wrap="word")
        sb = ttk.Scrollbar(frame, orient="vertical", command=txt.yview)
        txt.configure(yscrollcommand=sb.set)
        txt.pack(side="left", fill="both", expand=True)
        sb.pack(side="right", fill="y")

        header = f"=== CATALOG SCRAPING RESULTS ({len(self.scraped_products)} products) ===\n\n"
        txt.insert("1.0", header)
        for i, product in enumerate(self.scraped_products, 1):
            txt.insert("end", f"{i}. {product.get('name', 'Unknown')}\n")
            txt.insert("end", f"   Source: {product.get('source', 'catalog')}\n")
            txt.insert("end", f"   Category: {product.get('category', 'Unknown')}\n")
            txt.insert("end", f"   Images: {len(product.get('product_images', []))} product + {1 if product.get('card_image_url') else 0} card\n")
            if product.get('short_description'):
                desc = product['short_description'][:100] + "..." if len(product['short_description']) > 100 else product['short_description']
                txt.insert("end", f"   Description: {desc}\n")
            if product.get('advantages'):
                txt.insert("end", f"   Advantages: {len(product['advantages'])} items\n")
            if product.get('technical_specifications'):
                txt.insert("end", f"   Technical Tables: {len(product['technical_specifications'])} tables\n")
            if product.get('weight_kg') is not None:
                txt.insert("end", f"   Weight: {product.get('weight_kg')} kg\n")
            txt.insert("end", "\n")
        txt.config(state="disabled")

    def get_scraped_products(self):
        return self.scraped_products

    def clear_results(self):
        if not self.scraped_products:
            messagebox.showinfo("No Results", "No products to clear.")
            return
        if messagebox.askyesno("Clear Results", f"Clear all {len(self.scraped_products)} scraped products?"):
            self.scraped_products.clear()
            self.product_count_var.set("0")
            self.status_var.set("Results cleared")

    def _apply_filter_text(self):
        txt = (self.filter_var.get() or "").strip()
        try:
            setattr(self.settings, "catalog_filter_text", txt)
            if hasattr(self.settings, "save"):
                self.settings.save()
        except Exception:
            pass
        try:
            if self.catalog_scraper:
                self.catalog_scraper.set_filter_text(txt)
        except Exception:
            pass
        messagebox.showinfo("Filter", f"Filter set to: {txt or '(empty)'}")

    def _clear_filter_text(self):
        self.filter_var.set("")
        try:
            setattr(self.settings, "catalog_filter_text", "")
            if hasattr(self.settings, "save"):
                self.settings.save()
        except Exception:
            pass







    def toggle_pause(self):
        """Toggle pause/resume state"""
        try:
            if not self.catalog_scraper:
                return
            
            # Check if scraper has pause support
            if not hasattr(self.catalog_scraper, 'is_paused_state'):
                messagebox.showwarning("Not Supported", "Pause/resume requires scraper update")
                return
            
            if self.catalog_scraper.is_paused_state():
                # Currently paused, so resume
                self.catalog_scraper.resume()
                self.pause_button.configure(text="⏸️ Pause")
                self.status_var.set("▶️ Resumed scraping...")
            else:
                # Currently running, so pause
                self.catalog_scraper.pause()
                self.pause_button.configure(text="▶️ Resume")
                self.status_var.set("⏸️ Paused - Click Resume to continue")
                
        except Exception as e:
            messagebox.showerror("Error", f"Pause/resume failed: {e}")





     
            

    def _read_limit(self) -> int:
        try:
            v = int(str(self.limit_var.get()).strip())
            if v <= 0:
                raise ValueError
            # allow very large values; soft cap to avoid silly mistakes
            return min(v, 1_000_000)
        except Exception:
            self.limit_var.set("10")
            return 10

    @property
    def logger(self):
        from utils.logger import get_logger
        return get_logger(__name__)
