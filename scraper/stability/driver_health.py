"""
Driver Health - Monitor and check WebDriver health
"""
from selenium.common.exceptions import WebDriverException
from utils.logger import get_logger


class DriverHealthMonitor:
    """Monitor WebDriver health and detect crashes"""
    
    def __init__(self):
        self.logger = get_logger(__name__)
    
    def is_alive(self, driver) -> bool:
        """Check if driver is responsive"""
        try:
            _ = driver.current_url
            _ = driver.title
            return True
        except Exception as e:
            self.logger.warning(f"Driver health check failed: {e}")
            return False
    
    def is_fatal_error(self, error: Exception) -> bool:
        """Check if error is fatal and requires restart"""
        msg = (str(error) or "").lower()
        fatal_keywords = [
            "tab crashed",
            "target closed",
            "chrome not reachable",
            "disconnected",
            "invalid session id",
            "cannot determine loading status"
        ]
        return isinstance(error, WebDriverException) and any(
            keyword in msg for keyword in fatal_keywords
        )
    
    def ensure_alive(self, driver, context: str = "operation"):
        """Ensure driver is alive before critical operations"""
        if not self.is_alive(driver):
            raise WebDriverException(
                f"Driver is dead before {context}, restart required"
            )