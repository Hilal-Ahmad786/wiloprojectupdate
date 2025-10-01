# scraper/browser_manager.py
"""
Browser Manager with headless, no-focus, and background options.
Keeps the same simple public API used by the scraper:
  - setup_driver()
  - get_driver()
  - navigate_to(url)
  - take_screenshot(filename=None)
  - quit()
"""

import os
import time
import platform
from pathlib import Path

from selenium import webdriver
from selenium.webdriver.chrome.service import Service as ChromeService
from utils.logger import get_logger


class BrowserManager:
    """Chrome / Selenium bootstrap with stability flags and focus controls."""

    def __init__(self, settings):
        self.settings = settings
        self.driver = None
        self.logger = get_logger(__name__)

        # ---- toggles / fallbacks from settings ----
        # keep backward compatibility with your previous "headless_mode" flag
        self.headless = bool(getattr(settings, "headless", getattr(settings, "headless_mode", False)))
        self.no_focus = bool(getattr(settings, "no_focus", False))        # don't steal focus
        self.background = bool(getattr(settings, "background", False))    # start minimized

        # optional overrides
        self.chrome_binary = getattr(settings, "chrome_binary", None)
        self.chrome_driver_path = getattr(settings, "chrome_driver_path", None)
        self.user_agent = getattr(settings, "user_agent", None)

        # timeouts / strategy
        self.page_load_timeout = int(getattr(settings, "page_load_timeout", 60))
        self.implicit_wait = int(getattr(settings, "implicit_wait", 0))
        self.page_load_strategy = getattr(settings, "page_load_strategy", None)  # "normal" | "eager" | "none"

        # paths
        self.download_dir = Path(getattr(settings, "download_dir", "downloads")).resolve()
        self.screenshot_dir = Path(getattr(settings, "screenshot_dir", "logs/screenshots")).resolve()
        self._ensure_dir(self.download_dir)
        self._ensure_dir(self.screenshot_dir)

    # ------------------------------------------------------------------ #
    # public api
    # ------------------------------------------------------------------ #
    def setup_driver(self) -> bool:
        """Create a Chrome WebDriver with the configured options."""
        try:
            if self.driver:
                return True

            options = webdriver.ChromeOptions()

            # binary override (if provided). on mac, try default app path as a fallback
            if not self.chrome_binary and platform.system() == "Darwin":
                mac_path = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
                if os.path.exists(mac_path):
                    self.chrome_binary = mac_path
            if self.chrome_binary:
                options.binary_location = self.chrome_binary

            # headless
            if self.headless:
                options.add_argument("--headless=new")

            # stability & perf
            options.add_argument("--no-sandbox")
            options.add_argument("--disable-dev-shm-usage")
            options.add_argument("--disable-gpu")
            options.add_argument("--disable-features=TranslateUI")
            options.add_argument("--disable-features=InfiniteSessionRestore")
            options.add_argument("--disable-features=RendererCodeIntegrity")
            options.add_argument("--disable-background-networking")
            options.add_argument("--disable-background-timer-throttling")
            options.add_argument("--disable-client-side-phishing-detection")
            options.add_argument("--disable-default-apps")
            options.add_argument("--disable-hang-monitor")
            options.add_argument("--disable-popup-blocking")
            options.add_argument("--disable-prompt-on-repost")
            options.add_argument("--metrics-recording-only")
            options.add_argument("--no-first-run")
            options.add_argument("--safebrowsing-disable-auto-update")
            options.add_argument("--window-size=1280,900")

            # don't steal focus (headed only)
            if not self.headless and self.no_focus:
                # move the window off visible area and avoid occlusion throttling
                options.add_argument("--window-position=2000,2000")
                options.add_argument("--disable-features=CalculateNativeWinOcclusion")

            # user agent
            if self.user_agent:
                options.add_argument(f"--user-agent={self.user_agent}")

            # chrome prefs
            prefs = {
                "download.default_directory": str(self.download_dir),
                "download.prompt_for_download": False,
                "download.directory_upgrade": True,
                "safebrowsing.enabled": True,
                "credentials_enable_service": False,
                "profile.password_manager_enabled": False,
                "intl.accept_languages": "de-DE,de,en-US,en",
                "profile.default_content_setting_values.notifications": 2,
            }
            options.add_experimental_option("prefs", prefs)

            # quiet down banners/log spam
            options.add_experimental_option("excludeSwitches", ["enable-automation", "enable-logging"])
            options.add_experimental_option("useAutomationExtension", False)

            # page load strategy (optional)
            if self.page_load_strategy in {"normal", "eager", "none"}:
                options.set_capability("pageLoadStrategy", self.page_load_strategy)

            # build driver
            if self.chrome_driver_path:
                service = ChromeService(executable_path=self.chrome_driver_path)
                self.driver = webdriver.Chrome(service=service, options=options)
            else:
                self.driver = webdriver.Chrome(options=options)

            # timeouts
            try:
                self.driver.set_page_load_timeout(self.page_load_timeout)
            except Exception:
                pass
            try:
                self.driver.implicitly_wait(self.implicit_wait)
            except Exception:
                pass

            # background start (headed)
            if not self.headless and self.background:
                try:
                    self.driver.minimize_window()
                except Exception:
                    # fallback: move off-screen
                    try:
                        self.driver.set_window_rect(x=2000, y=2000, width=1280, height=900)
                    except Exception:
                        pass

            # quick smoke test (data URL)
            try:
                self.driver.get("about:blank")
            except Exception:
                pass

            self.logger.info(
                f"Chrome started | headless={self.headless} no_focus={self.no_focus} background={self.background}"
            )
            return True

        except Exception as e:
            self.logger.error(f"Failed to setup Chrome driver: {e}")
            self._safe_quit()
            return False

    def get_driver(self):
        """Return a WebDriver instance, creating one if needed."""
        if not self.driver:
            ok = self.setup_driver()
            if not ok:
                raise RuntimeError("BrowserManager could not create a WebDriver instance.")
        return self.driver

    def navigate_to(self, url: str) -> bool:
        """Navigate to a URL with a small wait."""
        try:
            drv = self.get_driver()
            self.logger.info(f"Going to: {url}")
            drv.get(url)
            time.sleep(2)
            return True
        except Exception as e:
            self.logger.error(f"Navigation failed: {e}")
            return False

    def take_screenshot(self, filename: str = None) -> str:
        """Save a screenshot into logs/screenshots (or settings.screenshot_dir)."""
        try:
            if not filename:
                timestamp = time.strftime("%Y%m%d_%H%M%S")
                filename = f"screenshot_{timestamp}.png"
            if not filename.lower().endswith(".png"):
                filename = f"{filename}.png"

            # prefix with timestamp to avoid collisions
            ts = time.strftime("%Y%m%d-%H%M%S")
            full_path = self.screenshot_dir / f"{ts}_{os.path.basename(filename)}"
            self._ensure_dir(full_path.parent)

            drv = self.get_driver()
            drv.save_screenshot(str(full_path))
            self.logger.info(f"Screenshot: {full_path}")
            return str(full_path)
        except Exception as e:
            self.logger.error(f"Screenshot failed: {e}")
            return ""

    def quit(self):
        """Close browser (safe)."""
        if self.driver:
            try:
                self.logger.info("Closing browser...")
                self.driver.quit()
                self.logger.info("✅ Browser closed")
            except Exception:
                pass
            finally:
                self.driver = None

    # ------------------------------------------------------------------ #
    # internal helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _ensure_dir(path: Path):
        try:
            path.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass

    def _safe_quit(self):
        try:
            if self.driver:
                try:
                    self.driver.quit()
                except Exception:
                    try:
                        self.driver.close()
                    except Exception:
                        pass
        finally:
            self.driver = None
