"""
Media Extractor - Extract images and videos from product pages
"""
import time
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.common.exceptions import TimeoutException
from scraper.utils.url_utils import normalize_wilo_url
from utils.logger import get_logger


class MediaExtractor:
    """Extract product images and videos"""
    
    def __init__(self, driver):
        self.driver = driver
        self.logger = get_logger(__name__)
    
    def extract_all_media(self) -> dict:
        """
        Extract all media by clicking thumbnails
        
        Returns:
            dict with 'images', 'videos', 'all_media' lists
        """
        media_items = {'images': [], 'videos': [], 'all_media': []}
        
        # Find thumbnails
        thumbs = self.driver.find_elements(
            By.XPATH,
            "//div[contains(@class,'cl-image-preview')][.//img]"
        )
        
        self.logger.info(f"Found {len(thumbs)} thumbnail tiles")
        
        if not thumbs:
            # No thumbnails - try to capture single main image
            return self._extract_single_main_image()
        
        # Process each thumbnail
        prev_src = None
        
        for idx, tile in enumerate(thumbs, start=1):
            try:
                # Scroll into view
                self.driver.execute_script(
                    "arguments[0].scrollIntoView({block:'center'});", 
                    tile
                )
                time.sleep(0.1)
                
                # Click thumbnail
                try:
                    tile.click()
                except:
                    self.driver.execute_script("arguments[0].click();", tile)
                
                # Wait for media to update
                media_type, media_src = self._wait_for_media_change(prev_src)
                
                # Record media
                if media_src:
                    self._add_media_item(media_items, media_type, media_src, idx)
                    prev_src = media_src
                    
            except Exception as e:
                self.logger.warning(f"Error processing thumbnail {idx}: {e}")
                continue
        
        self.logger.info(
            f"Media extraction complete - Images: {len(media_items['images'])}, "
            f"Videos: {len(media_items['videos'])}"
        )
        
        return media_items
    
    def _wait_for_media_change(self, prev_src: str, timeout: int = 8):
        """Wait for active carousel media to change"""
        def _check_change(drv):
            media_type, src = self._get_active_media_src()
            if src and src != (prev_src or ""):
                return (media_type, src)
            return False
        
        try:
            result = WebDriverWait(self.driver, timeout).until(_check_change)
            return result
        except TimeoutException:
            # Fallback: get current media
            return self._get_active_media_src()
    
    def _get_active_media_src(self):
        """Get (type, src) from active carousel slide"""
        try:
            active = self.driver.find_element(
                By.XPATH,
                "//div[contains(@class,'carousel-inner')]"
                "//div[contains(@class,'carousel-item') and "
                "contains(@class,'active')]"
            )
        except:
            return None, None
        
        # Try image first
        try:
            img = active.find_element(
                By.XPATH, 
                ".//img[@src or @data-src or @srcset]"
            )
            src = self._extract_image_src(img)
            return "image", normalize_wilo_url(src)
        except:
            pass
        
        # Try video iframe
        try:
            iframe = active.find_element(By.XPATH, ".//iframe[@src]")
            src = iframe.get_attribute('src') or ""
            return "video", normalize_wilo_url(src)
        except:
            pass
        
        return None, None
    
    def _extract_image_src(self, img_element):
        """Extract image src from img element"""
        src = img_element.get_attribute('src') or \
              img_element.get_attribute('data-src') or ""
        
        if not src:
            srcset = img_element.get_attribute('srcset') or ""
            if srcset:
                parts = [p.strip() for p in srcset.split(',') if p.strip()]
                if parts:
                    src = parts[-1].split(' ')[0]
        
        return src
    
    def _add_media_item(self, media_items: dict, media_type: str, 
                        src: str, index: int):
        """Add media item to collection"""
        if media_type == "video":
            if src not in media_items['videos']:
                media_items['videos'].append(src)
                media_items['all_media'].append({
                    'type': 'video',
                    'url': src,
                    'title': f'Product Video {len(media_items["videos"])}',
                    'source': 'carousel'
                })
                self.logger.info(f"[thumb {index}] Added video: {src}")
        else:
            if src not in media_items['images']:
                media_items['images'].append(src)
                media_items['all_media'].append({
                    'type': 'image',
                    'url': src,
                    'alt': f'Carousel Image {len(media_items["images"])}',
                    'source': 'carousel'
                })
                self.logger.info(f"[thumb {index}] Added image: {src}")
    
    def _extract_single_main_image(self) -> dict:
        """Extract single main product image as fallback"""
        media_items = {'images': [], 'videos': [], 'all_media': []}
        
        self.logger.info("No thumbnails - trying to capture main image")
        
        try:
            media_type, src = self._get_active_media_src()
            
            if src and media_type == "image":
                media_items['images'].append(src)
                media_items['all_media'].append({
                    'type': 'image',
                    'url': src,
                    'alt': 'Main Product Image',
                    'source': 'carousel'
                })
                self.logger.info(f"[single] Added main image: {src}")
            elif src and media_type == "video":
                media_items['videos'].append(src)
                media_items['all_media'].append({
                    'type': 'video',
                    'url': src,
                    'title': 'Product Video 1',
                    'source': 'carousel'
                })
                self.logger.info(f"[single] Added main video: {src}")
        except Exception as e:
            self.logger.error(f"Error capturing single image: {e}")
        
        return media_items