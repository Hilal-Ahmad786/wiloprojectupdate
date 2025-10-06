# gui/widgets/catalog_url_manager.py
"""
Catalog URL Manager Widget
Allows adding multiple catalog URLs with their respective Stichwort filters
"""

import tkinter as tk
from tkinter import ttk, messagebox
import json
from pathlib import Path


class CatalogURLManager(ttk.LabelFrame):
    """Widget to manage multiple catalog URLs with Stichwort filters"""
    
    def __init__(self, parent, settings):
        super().__init__(parent, text="📋 Catalog URLs & Filters", padding=10)
        
        self.settings = settings
        self.catalog_entries = []  # List of {url, stichworts, enabled}
        
        self._create_widgets()
        self._load_catalog_entries()
    
    def _create_widgets(self):
        """Create the widget UI"""
        
        # Header with instructions
        header_frame = ttk.Frame(self)
        header_frame.pack(fill=tk.X, pady=(0, 10))
        
        instructions = ttk.Label(
            header_frame,
            text="Add catalog URLs with their Stichwort filters (comma-separated)",
            font=('Arial', 9, 'italic')
        )
        instructions.pack(anchor=tk.W)
        
        # Scrollable container for entries
        canvas_frame = ttk.Frame(self)
        canvas_frame.pack(fill=tk.BOTH, expand=True)
        
        self.canvas = tk.Canvas(canvas_frame, height=300)
        scrollbar = ttk.Scrollbar(canvas_frame, orient="vertical", command=self.canvas.yview)
        self.scrollable_frame = ttk.Frame(self.canvas)
        
        self.scrollable_frame.bind(
            "<Configure>",
            lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all"))
        )
        
        self.canvas.create_window((0, 0), window=self.scrollable_frame, anchor="nw")
        self.canvas.configure(yscrollcommand=scrollbar.set)
        
        self.canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
        
        # Button frame
        button_frame = ttk.Frame(self)
        button_frame.pack(fill=tk.X, pady=(10, 0))
        
        ttk.Button(
            button_frame,
            text="➕ Add Catalog URL",
            command=self._add_entry
        ).pack(side=tk.LEFT, padx=5)
        
        ttk.Button(
            button_frame,
            text="💾 Save All",
            command=self._save_catalog_entries
        ).pack(side=tk.LEFT, padx=5)
        
        ttk.Button(
            button_frame,
            text="📥 Load from File",
            command=self._load_from_file
        ).pack(side=tk.LEFT, padx=5)
        
        ttk.Button(
            button_frame,
            text="🗑️ Clear All",
            command=self._clear_all
        ).pack(side=tk.LEFT, padx=5)
    
    def _add_entry(self, url="", stichworts="", enabled=True):
        """Add a new catalog entry widget"""
        
        entry_frame = ttk.LabelFrame(
            self.scrollable_frame,
            text=f"Catalog #{len(self.catalog_entries) + 1}",
            padding=10
        )
        entry_frame.pack(fill=tk.X, pady=5)
        
        # Checkbox to enable/disable
        enabled_var = tk.BooleanVar(value=enabled)
        ttk.Checkbutton(
            entry_frame,
            text="Enable",
            variable=enabled_var
        ).grid(row=0, column=0, sticky=tk.W, pady=2)
        
        # URL input
        ttk.Label(entry_frame, text="Catalog URL:").grid(row=1, column=0, sticky=tk.W, pady=2)
        url_var = tk.StringVar(value=url)
        url_entry = ttk.Entry(entry_frame, textvariable=url_var)
        url_entry.grid(row=1, column=1, sticky="ew", pady=2, padx=5)

        # Stichworts input
        ttk.Label(entry_frame, text="Stichwort filters:").grid(row=2, column=0, sticky=tk.W, pady=2)
        stichworts_var = tk.StringVar(value=stichworts)
        stichworts_entry = ttk.Entry(entry_frame, textvariable=stichworts_var)
        stichworts_entry.grid(row=2, column=1, sticky="ew", pady=2, padx=5)

        # Make column 1 expand to fill available space
        entry_frame.grid_columnconfigure(1, weight=1)
        
        ttk.Label(
            entry_frame,
            text="(Comma-separated, e.g.: Feuerlöschanlage, Löschwasserpumpe, Bohrlochpumpe)",
            font=('Arial', 8, 'italic')
        ).grid(row=3, column=1, sticky=tk.W, pady=2, padx=5)
        
        # Remove button
        ttk.Button(
            entry_frame,
            text="❌ Remove",
            command=lambda: self._remove_entry(entry_frame, entry_data)
        ).grid(row=0, column=1, sticky=tk.E, pady=2)
        
        # Store entry data
        entry_data = {
            'frame': entry_frame,
            'enabled_var': enabled_var,
            'url_var': url_var,
            'stichworts_var': stichworts_var
        }
        
        self.catalog_entries.append(entry_data)
        
        return entry_data
    
    def _remove_entry(self, frame, entry_data):
        """Remove a catalog entry"""
        if messagebox.askyesno("Confirm", "Remove this catalog entry?"):
            frame.destroy()
            self.catalog_entries.remove(entry_data)
            self._renumber_entries()
    
    def _renumber_entries(self):
        """Renumber the entries after removal"""
        for idx, entry in enumerate(self.catalog_entries, 1):
            entry['frame'].configure(text=f"Catalog #{idx}")
    
    def _clear_all(self):
        """Clear all entries"""
        if not self.catalog_entries:
            messagebox.showinfo("Info", "No entries to clear")
            return
        
        if messagebox.askyesno("Confirm", "Remove all catalog entries?"):
            for entry in self.catalog_entries:
                entry['frame'].destroy()
            self.catalog_entries.clear()
    
    def get_catalog_list(self):
        """Get list of enabled catalogs with their filters"""
        catalogs = []
        
        for entry in self.catalog_entries:
            if entry['enabled_var'].get():
                url = entry['url_var'].get().strip()
                stichworts_raw = entry['stichworts_var'].get().strip()
                
                if not url:
                    continue
                
                # Parse stichworts (comma-separated)
                stichworts = []
                if stichworts_raw:
                    stichworts = [s.strip() for s in stichworts_raw.split(',') if s.strip()]
                
                catalogs.append({
                    'url': url,
                    'stichworts': stichworts
                })
        
        return catalogs
    
    def _save_catalog_entries(self):
        """Save all catalog entries to file"""
        try:
            catalogs = []
            for entry in self.catalog_entries:
                catalogs.append({
                    'enabled': entry['enabled_var'].get(),
                    'url': entry['url_var'].get().strip(),
                    'stichworts': entry['stichworts_var'].get().strip()
                })
            
            save_path = Path('config/catalog_urls.json')
            with open(save_path, 'w', encoding='utf-8') as f:
                json.dump(catalogs, f, indent=2, ensure_ascii=False)
            
            messagebox.showinfo("Success", f"Saved {len(catalogs)} catalog entries!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to save: {e}")
    
    def _load_catalog_entries(self):
        """Load catalog entries from file"""
        try:
            load_path = Path('config/catalog_urls.json')
            
            if not load_path.exists():
                # Add default entry
                self._add_entry(
                    url="https://wilo.com/de/de/Katalog/de/anwendung/industrie/heizung/heizung",
                    stichworts="",
                    enabled=True
                )
                return
            
            with open(load_path, 'r', encoding='utf-8') as f:
                catalogs = json.load(f)
            
            for catalog in catalogs:
                self._add_entry(
                    url=catalog.get('url', ''),
                    stichworts=catalog.get('stichworts', ''),
                    enabled=catalog.get('enabled', True)
                )
        
        except Exception as e:
            # On error, add default entry
            self._add_entry(
                url="https://wilo.com/de/de/Katalog/de/anwendung/industrie/heizung/heizung",
                stichworts="",
                enabled=True
            )
    
    def _load_from_file(self):
        """Load from file dialog"""
        from tkinter import filedialog
        
        file_path = filedialog.askopenfilename(
            title="Load Catalog URLs",
            filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
        )
        
        if not file_path:
            return
        
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                catalogs = json.load(f)
            
            # Clear existing
            for entry in self.catalog_entries:
                entry['frame'].destroy()
            self.catalog_entries.clear()
            
            # Load new
            for catalog in catalogs:
                self._add_entry(
                    url=catalog.get('url', ''),
                    stichworts=catalog.get('stichworts', ''),
                    enabled=catalog.get('enabled', True)
                )
            
            messagebox.showinfo("Success", f"Loaded {len(catalogs)} catalog entries!")
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to load: {e}")