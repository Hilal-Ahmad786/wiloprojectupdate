# gui/widgets/manual_upload_button.py
"""
Manual Upload Button - Upload scraped products on demand
"""
import tkinter as tk
from tkinter import ttk, messagebox
import threading
from gui.widgets.shopify_config import ShopifyClient


class ManualUploadButton(ttk.LabelFrame):
    """Widget with manual upload button and auto-upload toggle"""
    
    def __init__(self, parent, settings, scraper_controller):
        super().__init__(parent, text="📤 Upload Control", padding=10)
        
        self.settings = settings
        self.scraper_controller = scraper_controller
        self.is_uploading = False
        
        self._create_widgets()
    
    def _create_widgets(self):
        """Create upload control widgets"""
        
        # Auto-upload checkbox
        self.auto_upload_var = tk.BooleanVar(
            value=getattr(self.settings, 'auto_upload_chunks', True)
        )
        
        auto_check = ttk.Checkbutton(
            self,
            text="✓ Auto-upload after every 20 variants",
            variable=self.auto_upload_var,
            command=self._toggle_auto_upload
        )
        auto_check.pack(anchor='w', pady=(0, 10))
        
        # Manual upload button
        button_frame = ttk.Frame(self)
        button_frame.pack(fill='x')
        
        self.upload_button = ttk.Button(
            button_frame,
            text="⬆️  Upload Scraped Products Now",
            command=self._manual_upload,
            style="Accent.TButton"
        )
        self.upload_button.pack(side='left', padx=(0, 10))
        
        # Product count
        self.count_label = ttk.Label(
            button_frame,
            text="0 products ready to upload"
        )
        self.count_label.pack(side='left')
        
        # Status
        self.status_label = ttk.Label(self, text="")
        self.status_label.pack(anchor='w', pady=(5, 0))
        
        # Update count periodically
        self._update_count()
    
    def _toggle_auto_upload(self):
        """Toggle auto-upload setting"""
        enabled = self.auto_upload_var.get()
        self.settings.auto_upload_chunks = enabled
        
        # Update scraper if it exists
        if hasattr(self.scraper_controller, 'scraper'):
            scraper = self.scraper_controller.scraper
            if scraper:
                scraper.auto_upload = enabled
        
        status = "✓ Enabled" if enabled else "✗ Disabled"
        self.status_label.config(
            text=f"Auto-upload: {status}",
            foreground="green" if enabled else "orange"
        )
    
    def _update_count(self):
        """Update product count"""
        try:
            if hasattr(self.scraper_controller, 'get_scraped_products'):
                products = self.scraper_controller.get_scraped_products()
                count = len(products)
                self.count_label.config(text=f"{count} products ready to upload")
        except:
            pass
        
        # Update every 2 seconds
        self.after(2000, self._update_count)
    
    def _manual_upload(self):
        """Manually trigger upload"""
        if self.is_uploading:
            messagebox.showinfo("Uploading", "Upload already in progress...")
            return
        
        # Get scraped products
        try:
            products = self.scraper_controller.get_scraped_products()
            
            if not products:
                messagebox.showinfo("No Products", "No products to upload")
                return
            
            # Confirm
            result = messagebox.askyesno(
                "Confirm Upload",
                f"Upload {len(products)} products to Shopify?"
            )
            
            if not result:
                return
            
            # Start upload in background thread
            self.is_uploading = True
            self.upload_button.config(state='disabled', text="⏳ Uploading...")
            
            thread = threading.Thread(
                target=self._upload_worker,
                args=(products,),
                daemon=True
            )
            thread.start()
            
        except Exception as e:
            messagebox.showerror("Error", f"Failed to get products: {e}")
    
    def _upload_worker(self, products):
        """Upload products in background"""
        try:
            # Create Shopify client
            client = ShopifyClient(
                getattr(self.settings, 'shopify_shop_url', ''),
                getattr(self.settings, 'shopify_access_token', '')
            )
            
            successful = 0
            failed = 0
            
            for i, product in enumerate(products, 1):
                try:
                    self.after(0, lambda i=i: self.status_label.config(
                        text=f"Uploading {i}/{len(products)}..."
                    ))
                    
                    result = client.create_product(
                        product,
                        status='draft',
                        default_inventory=1000
                    )
                    
                    if result:
                        successful += 1
                        
                        # Mark in tracker
                        if hasattr(self.scraper_controller, 'scraper'):
                            scraper = self.scraper_controller.scraper
                            if scraper and hasattr(scraper, 'upload_tracker'):
                                scraper.upload_tracker.mark_uploaded(
                                    product,
                                    result.get('id')
                                )
                    else:
                        failed += 1
                    
                    import time
                    time.sleep(0.5)
                    
                except Exception as e:
                    print(f"Upload error: {e}")
                    failed += 1
            
            # Show results
            self.after(0, lambda: self._upload_complete(successful, failed))
            
        except Exception as e:
            self.after(0, lambda: messagebox.showerror(
                "Upload Failed",
                f"Error: {e}"
            ))
        finally:
            self.after(0, self._reset_button)
    
    def _upload_complete(self, successful, failed):
        """Show upload results"""
        total = successful + failed
        
        messagebox.showinfo(
            "Upload Complete",
            f"✅ Successfully uploaded: {successful}/{total}\n"
            f"❌ Failed: {failed}"
        )
        
        self.status_label.config(
            text=f"Last upload: {successful} successful, {failed} failed"
        )
        
        # Clear scraped products
        if hasattr(self.scraper_controller, 'clear_results'):
            self.scraper_controller.clear_results()
    
    def _reset_button(self):
        """Reset upload button"""
        self.is_uploading = False
        self.upload_button.config(
            state='normal',
            text="⬆️  Upload Scraped Products Now"
        )