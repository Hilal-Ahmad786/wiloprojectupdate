"""
URL Utilities - URL normalization and canonicalization
"""
from urllib.parse import urlparse, urlunparse


def canonical_url(url: str) -> str:
    """
    Return canonical form of a Wilo URL:
    - Ensure scheme/host when given a path
    - Strip query string and fragment
    - Normalize to lowercase
    """
    if not url:
        return url
    
    u = url.strip()
    
    # Add scheme if missing
    if u.startswith("//"):
        u = "https:" + u
    elif u.startswith("/"):
        u = "https://wilo.com" + u
    
    # Parse and normalize
    parsed = urlparse(u)
    
    # Strip query and fragment
    canon = parsed._replace(query="", fragment="")
    
    # Lowercase scheme and netloc
    scheme = (canon.scheme or "https").lower()
    netloc = (canon.netloc or "wilo.com").lower()
    
    canon = canon._replace(scheme=scheme, netloc=netloc)
    
    return urlunparse(canon)


def normalize_wilo_url(url: str) -> str:
    """Normalize Wilo URL (add https:// or domain if needed)"""
    if not url:
        return url
    
    url = url.strip()
    
    if url.startswith('//'):
        return f"https:{url}"
    elif url.startswith('/'):
        return f"https://wilo.com{url}"
    else:
        return url