#!/usr/bin/env python3
"""
Wilo Product Scraper - Main Entry Point (ENHANCED EDITION)
"""

import sys
import os
import tkinter as tk
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).parent))

def main():
    """Main application entry point with enhanced GUI"""
    try:
        from config.settings import AppSettings
        from utils.logger import setup_logging, get_logger
        
        # Try to import enhanced window first, fallback to basic if not available
        try:
            from gui.main_window_enhanced import MainWindowEnhanced
            window_class = MainWindowEnhanced
            edition = "Enhanced"
        except ImportError:
            from gui.main_window import MainWindow
            window_class = MainWindow
            edition = "Standard"
            print("⚠️ Enhanced GUI not found, using standard GUI")
        
        # Load settings first
        settings = AppSettings()
        
        # Setup logging with proper level
        setup_logging()
        logger = get_logger(__name__)
        
        logger.info(f"🚀 Starting Wilo Scraper Application ({edition} Edition)")
        
        # Create GUI
        root = tk.Tk()
        app = window_class(root, settings)
        
        # Start application
        logger.info("✅ GUI initialized successfully")
        root.mainloop()
        
    except Exception as e:
        print(f"❌ Error starting application: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)

if __name__ == "__main__":
    main()