"""
Backward compatibility wrapper - redirects to new modular architecture
"""
from scraper.coordinator import WiloScraperCoordinator as WiloCatalogScraper

__all__ = ['WiloCatalogScraper']
