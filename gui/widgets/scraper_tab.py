# gui/widgets/scraper_tab.py
"""
Main scraper tab (enhanced)
- All vs. Limit controls
- Headless + Background (don't steal focus)
- Force re-scrape
- Catalog filter text
- Progress + live log
"""

import tkinter as tk
from tkinter import ttk, messagebox
import threading
from datetime import datetime

from config.countries import get_all_countries, COUNTRIES
from utils.logger import get_logger

# scraper entrypoint
from scraper.wilo_catalog_scraper import WiloCatalogScraper


class ScraperTab:
    """Main scraper tab"""

    def __init__(self, parent, settings):
        self.parent = parent
        self.settings = settings
        self.logger = get_logger(__name__)

        # state
        self.scrape_thread = None
        self.is_running = False

        self.frame = ttk.Frame(parent)
        self.create_widgets()

    # ---------------- UI ---------------- #
    def create_widgets(self):
        """Create tab widgets"""

        # Country selection
        country_frame = ttk.LabelFrame(self.frame, text="Country Selection", padding=10)
        country_frame.pack(fill=tk.X, padx=10, pady=5)

        ttk.Label(country_frame, text="Select Country:").pack(anchor=tk.W)

        self.country_var = tk.StringVar()
        self.country_combo = ttk.Combobox(
            country_frame,
            textvariable=self.country_var,
            values=[COUNTRIES[key]['name'] for key in get_all_countries()],
            state="readonly",
            width=30
        )
        self.country_combo.pack(anchor=tk.W, pady=5)
        self.country_combo.set("Deutschland")

        # Scrape Options
        opts = ttk.LabelFrame(self.frame, text="Scrape Options", padding=10)
        opts.pack(fill=tk.X, padx=10, pady=5)

        # Filter text (feeds listing-page checkbox like "Wasserversorgungspumpe")
        frow = ttk.Frame(opts)
        frow.pack(fill=tk.X, pady=2)
        ttk.Label(frow, text="Catalog filter text:").pack(side=tk.LEFT)
        self.filter_var = tk.StringVar(value=getattr(self.settings, "catalog_filter_text", ""))
        self.filter_entry = ttk.Entry(frow, textvariable=self.filter_var, width=40)
        self.filter_entry.pack(side=tk.LEFT, padx=6)

        # Scope: All vs Limit
        srow = ttk.Frame(opts)
        srow.pack(fill=tk.X, pady=6)
        ttk.Label(srow, text="Scope:").pack(side=tk.LEFT)

        self.scope_var = tk.StringVar(value="limit")
        self.rb_limit = ttk.Radiobutton(srow, text="Limit first N cards", variable=self.scope_var, value="limit")
        self.rb_all = ttk.Radiobutton(srow, text="All cards (until page ends)", variable=self.scope_var, value="all")
        self.rb_limit.pack(side=tk.LEFT, padx=6)
        self.rb_all.pack(side=tk.LEFT, padx=6)

        ttk.Label(srow, text="N:").pack(side=tk.LEFT, padx=(12, 4))
        self.limit_var = tk.StringVar(value=str(getattr(self.settings, "scrape_limit", 10)))
        self.limit_entry = ttk.Entry(srow, textvariable=self.limit_var, width=8)
        self.limit_entry.pack(side=tk.LEFT)

        # Execution flags
        flags = ttk.Frame(opts)
        flags.pack(fill=tk.X, pady=6)

        self.headless_var = tk.BooleanVar(value=bool(getattr(self.settings, "headless", getattr(self.settings, "headless_mode", False))))
        self.cb_headless = ttk.Checkbutton(flags, text="Run headless (no window)", variable=self.headless_var)
        self.cb_headless.pack(side=tk.LEFT, padx=(0, 12))

        self.background_var = tk.BooleanVar(value=bool(getattr(self.settings, "no_focus", False) or getattr(self.settings, "background", False)))
        self.cb_background = ttk.Checkbutton(flags, text="Run in background (don’t steal focus)", variable=self.background_var)
        self.cb_background.pack(side=tk.LEFT, padx=(0, 12))

        self.force_var = tk.BooleanVar(value=bool(getattr(self.settings, "force_rescrape", False)))
        self.cb_force = ttk.Checkbutton(flags, text="Force re-scrape (ignore DB cache)", variable=self.force_var)
        self.cb_force.pack(side=tk.LEFT)

        # DB path (informational)
        db_frame = ttk.Frame(opts)
        db_frame.pack(fill=tk.X, pady=(6, 0))
        db_path = getattr(self.settings, "scraper_db_path", "data/wilo_scraper.db")
        ttk.Label(db_frame, text=f"DB: {db_path}").pack(side=tk.LEFT)

        # Control buttons
        control_frame = ttk.LabelFrame(self.frame, text="Scraping Control", padding=10)
        control_frame.pack(fill=tk.X, padx=10, pady=5)

        self.start_button = ttk.Button(control_frame, text="🚀 Start Scraping", command=self.start_scraping)
        self.start_button.pack(side=tk.LEFT, padx=5)

        self.stop_button = ttk.Button(control_frame, text="⏹ Stop", command=self.stop_scraping, state=tk.DISABLED)
        self.stop_button.pack(side=tk.LEFT, padx=5)

        self.test_button = ttk.Button(control_frame, text="🧪 Test Navigation", command=self.test_navigation)
        self.test_button.pack(side=tk.LEFT, padx=5)

        # Progress + log
        prog_frame = ttk.LabelFrame(self.frame, text="Progress", padding=10)
        prog_frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)

        self.progress_var = tk.StringVar(value="Idle")
        ttk.Label(prog_frame, textvariable=self.progress_var).pack(anchor=tk.W)

        self.pb = ttk.Progressbar(prog_frame, mode="indeterminate")
        self.pb.pack(fill=tk.X, pady=6)

        log_frame = ttk.Frame(prog_frame)
        log_frame.pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(log_frame, height=12, wrap="word")
        self.log_text.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self.log_scroll = ttk.Scrollbar(log_frame, orient="vertical", command=self.log_text.yview)
        self.log_scroll.pack(side=tk.RIGHT, fill=tk.Y)
        self.log_text.configure(yscrollcommand=self.log_scroll.set)
        self._log("Scraper tab ready.")

    # ---------------- actions ---------------- #
    def start_scraping(self):
        """Start scraping process (threaded)"""
        if self.is_running:
            return

        # persist settings from UI
        self._apply_settings_from_ui()

        # validate limit
        limit = self._read_limit()

        # start thread
        self.is_running = True
        self.start_button.config(state=tk.DISABLED)
        self.stop_button.config(state=tk.NORMAL)
        self.pb.start(10)
        self._set_progress("Starting scraper…")

        def _run():
            try:
                scraper = WiloCatalogScraper(self.settings)
                scraper.set_progress_callback(self._progress_callback)
                scraper.set_products_callback(self._product_callback)

                # choose max_products
                if self.scope_var.get() == "all":
                    max_products = 100000  # effectively "all" (page will end long before this)
                else:
                    max_products = limit

                self._log(f"Launching: headless={self.headless_var.get()} background={self.background_var.get()} "
                          f"force_rescrape={self.force_var.get()} filter='{self.filter_var.get()}' "
                          f"max_cards={max_products}")

                products = scraper.start_scraping(max_products=max_products)
                self._log(f"Done. Extracted {len(products)} item(s).")
                messagebox.showinfo("Scraper", f"Completed. Extracted {len(products)} item(s).")

            except Exception as e:
                self._log(f"ERROR: {e}")
                messagebox.showerror("Scraper", f"Failed: {e}")
            finally:
                try:
                    scraper.stop()
                except Exception:
                    pass
                self._on_done()

        self.scrape_thread = threading.Thread(target=_run, daemon=True)
        self.scrape_thread.start()

    def stop_scraping(self):
        """Signal stop to the scraper (best effort)"""
        if not self.is_running:
            return
        try:
            # best-effort stop; scraper checks is_running internally
            self._set_progress("Stopping…")
            self._log("Stop requested by user.")
        except Exception:
            pass
        finally:
            # UI will fully reset on thread end; just disable Stop for now
            self.stop_button.config(state=tk.DISABLED)

    def test_navigation(self):
        """Test navigation to Wilo website (threaded)"""
        if self.is_running:
            messagebox.showinfo("Busy", "Please wait until current run finishes.")
            return

        # persist current settings that affect the browser
        self._apply_settings_from_ui()

        self.pb.start(10)
        self._set_progress("Testing navigation…")

        def _run():
            try:
                scraper = WiloCatalogScraper(self.settings)
                ok = scraper.test_navigation()
                if ok:
                    self._log("Navigation test: ✅ success")
                    messagebox.showinfo("Navigation", "Navigation test successful.")
                else:
                    self._log("Navigation test: ❌ failed")
                    messagebox.showwarning("Navigation", "Navigation test failed.")
            except Exception as e:
                self._log(f"Navigation test error: {e}")
                messagebox.showerror("Navigation", f"Error: {e}")
            finally:
                self.pb.stop()
                self._set_progress("Idle")

        threading.Thread(target=_run, daemon=True).start()

    # ---------------- callbacks from scraper ---------------- #
    def _progress_callback(self, msg: str, start_progress: bool = False, stop_progress: bool = False):
        # called from worker thread → marshal to UI thread
        def _ui():
            if start_progress:
                try:
                    self.pb.start(10)
                except Exception:
                    pass
            if stop_progress:
                try:
                    self.pb.stop()
                except Exception:
                    pass
            self._set_progress(msg)
            # also mirror to log
            self._log(msg)
        self.frame.after(0, _ui)

    def _product_callback(self, product: dict):
        # called per extracted product/variant
        def _ui():
            name = product.get("name", "Unnamed")
            url = product.get("product_url", "")
            self._log(f"• {name}{' — ' + url if url else ''}")
        self.frame.after(0, _ui)

    # ---------------- helpers ---------------- #
    def _apply_settings_from_ui(self):
        """Copy UI values into self.settings and persist if available."""
        # flags
        setattr(self.settings, "headless", bool(self.headless_var.get()))
        setattr(self.settings, "headless_mode", bool(self.headless_var.get()))  # backward compat
        setattr(self.settings, "no_focus", bool(self.background_var.get()))
        setattr(self.settings, "background", bool(self.background_var.get()))
        setattr(self.settings, "force_rescrape", bool(self.force_var.get()))

        # filter
        setattr(self.settings, "catalog_filter_text", self.filter_var.get().strip())

        # scope
        if self.scope_var.get() == "limit":
            setattr(self.settings, "scrape_limit", self._read_limit())
        else:
            setattr(self.settings, "scrape_limit", None)

        # optional persist
        try:
            if hasattr(self.settings, "save") and callable(self.settings.save):
                self.settings.save()
        except Exception:
            pass

    def _read_limit(self) -> int:
        """Return a sane integer limit from the UI; fallback to 10."""
        try:
            v = int(str(self.limit_var.get()).strip())
            if v <= 0:
                raise ValueError
            # allow very large values; cap just to avoid accidental overflow
            return min(v, 1_000_000)
        except Exception:
            self.limit_var.set("10")
            return 10

    def _on_done(self):
        def _ui():
            self.is_running = False
            self.pb.stop()
            self._set_progress("Idle")
            self.start_button.config(state=tk.NORMAL)
            self.stop_button.config(state=tk.DISABLED)
        self.frame.after(0, _ui)

    def _set_progress(self, text: str):
        self.progress_var.set(text)

    def _log(self, text: str):
        ts = datetime.now().strftime("%H:%M:%S")
        try:
            self.log_text.insert(tk.END, f"[{ts}] {text}\n")
            self.log_text.see(tk.END)
        except Exception:
            pass
