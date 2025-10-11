# gui/widgets/upload_history.py
"""
Upload History Widget - View and manage upload tracking
"""
import tkinter as tk
from tkinter import ttk, messagebox, filedialog
from scraper.persistence.upload_tracker import UploadTracker


class UploadHistoryWidget(ttk.LabelFrame):
    """Widget to view and manage upload history"""
    
    def __init__(self, parent, settings):
        super().__init__(parent, text="📋 Upload History", padding=10)
        
        self.settings = settings
        self.upload_tracker = UploadTracker(
            tracker_path=getattr(settings, 'upload_tracker_path', 'data/upload_tracker.json')
        )
        
        self._create_widgets()
        self._refresh_stats()
    
    def _create_widgets(self):
        """Create widget UI"""
        
        # Statistics frame
        stats_frame = ttk.LabelFrame(self, text="Statistics", padding=5)
        stats_frame.pack(fill=tk.X, pady=(0, 10))
        
        self.total_label = ttk.Label(stats_frame, text="Total Uploads: 0")
        self.total_label.pack(anchor=tk.W)
        
        self.category_label = ttk.Label(stats_frame, text="By Category: N/A")
        self.category_label.pack(anchor=tk.W)
        
        self.filter_label = ttk.Label(stats_frame, text="By Filter: N/A")
        self.filter_label.pack(anchor=tk.W)
        
        # Upload list frame with scrollbar
        list_frame = ttk.LabelFrame(self, text="Recent Uploads (Last 50)", padding=5)
        list_frame.pack(fill=tk.BOTH, expand=True, pady=(0, 10))
        
        # Create treeview
        columns = ('SKU', 'Name', 'Category', 'Uploaded')
        self.tree = ttk.Treeview(list_frame, columns=columns, show='headings', height=10)
        
        # Configure columns
        self.tree.heading('SKU', text='SKU')
        self.tree.heading('Name', text='Product Name')
        self.tree.heading('Category', text='Category')
        self.tree.heading('Uploaded', text='Upload Date')
        
        self.tree.column('SKU', width=150)
        self.tree.column('Name', width=300)
        self.tree.column('Category', width=150)
        self.tree.column('Uploaded', width=150)
        
        # Scrollbars
        vsb = ttk.Scrollbar(list_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(list_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        
        # Pack
        self.tree.grid(row=0, column=0, sticky='nsew')
        vsb.grid(row=0, column=1, sticky='ns')
        hsb.grid(row=1, column=0, sticky='ew')
        
        list_frame.grid_rowconfigure(0, weight=1)
        list_frame.grid_columnconfigure(0, weight=1)
        
        # Action buttons
        button_frame = ttk.Frame(self)
        button_frame.pack(fill=tk.X)
        
        ttk.Button(
            button_frame,
            text="🔄 Refresh",
            command=self._refresh_stats
        ).pack(side=tk.LEFT, padx=2)
        
        ttk.Button(
            button_frame,
            text="📤 Export",
            command=self._export_history
        ).pack(side=tk.LEFT, padx=2)
        
        ttk.Button(
            button_frame,
            text="🗑️ Clear History",
            command=self._clear_history
        ).pack(side=tk.LEFT, padx=2)
    
    def _refresh_stats(self):
        """Refresh statistics and upload list"""
        try:
            # Get stats
            stats = self.upload_tracker.get_upload_stats()
            
            # Update labels
            self.total_label.config(text=f"Total Uploads: {stats['total_uploaded']}")
            
            # Format category stats
            cat_text = "By Category: " + ", ".join(
                f"{k}: {v}" for k, v in list(stats['by_category'].items())[:3]
            )
            self.category_label.config(text=cat_text)
            
            # Format filter stats
            filter_text = "By Filter: " + ", ".join(
                f"{k}: {v}" for k, v in list(stats['by_filter'].items())[:3]
            )
            self.filter_label.config(text=filter_text)
            
            # Update tree
            self._update_tree()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to refresh stats: {e}")
    
    def _update_tree(self):
        """Update the treeview with recent uploads"""
        try:
            # Clear existing items
            for item in self.tree.get_children():
                self.tree.delete(item)
            
            # Get recent uploads (last 50)
            uploaded = self.upload_tracker._uploaded
            items = sorted(
                uploaded.values(),
                key=lambda x: x.get('uploaded_at', ''),
                reverse=True
            )[:50]
            
            # Populate tree
            for item in items:
                sku = item.get('sku', 'N/A')
                name = item.get('name', 'Unknown')[:50]
                category = item.get('category', 'N/A')
                uploaded_at = item.get('uploaded_at', 'N/A')[:19]  # Trim to date+time
                
                self.tree.insert('', tk.END, values=(
                    sku, name, category, uploaded_at
                ))
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to update list: {e}")
    
    def _export_history(self):
        """Export upload history to file"""
        try:
            filepath = filedialog.asksaveasfilename(
                title="Export Upload History",
                defaultextension=".json",
                filetypes=[("JSON files", "*.json"), ("All files", "*.*")]
            )
            
            if filepath:
                self.upload_tracker.export_uploaded_list(filepath)
                messagebox.showinfo("Success", f"Exported to:\n{filepath}")
        
        except Exception as e:
            messagebox.showerror("Error", f"Export failed: {e}")
    
    def _clear_history(self):
        """Clear upload history with confirmation"""
        result = messagebox.askyesno(
            "Confirm Clear",
            "⚠️ This will clear ALL upload history!\n\n"
            "Products will be re-uploaded on next scrape.\n\n"
            "Are you sure?"
        )
        
        if result:
            try:
                self.upload_tracker.clear_history()
                self._refresh_stats()
                messagebox.showinfo("Success", "Upload history cleared")
            except Exception as e:
                messagebox.showerror("Error", f"Failed to clear: {e}")
    
    def get_upload_tracker(self):
        """Get the upload tracker instance"""
        return self.upload_tracker