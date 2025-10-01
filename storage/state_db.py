# storage/state_db.py
import os
import sqlite3
import hashlib
from datetime import datetime, timedelta

class StateDB:
    """
    Minimal product-state DB.
    Key = canonical source_url (no query, no trailing slash).
    status: 'new'|'scraped'|'uploaded'|'error'
    """

    def __init__(self, path: str = "data/state.db"):
        self.path = path
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.execute("""
        CREATE TABLE IF NOT EXISTS products (
            id                  INTEGER PRIMARY KEY AUTOINCREMENT,
            source_url          TEXT UNIQUE,
            article_number      TEXT,
            title_norm          TEXT,
            pumpentyp           TEXT,
            series              TEXT,
            weight_kg           REAL,
            hash_signature      TEXT,
            scraped_at          TEXT,
            uploaded_at         TEXT,
            shopify_product_id  INTEGER,
            status              TEXT,
            last_error          TEXT,
            attempts            INTEGER DEFAULT 0
        );
        """)
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_products_status ON products(status)")
        self._conn.execute("CREATE INDEX IF NOT EXISTS idx_products_article ON products(article_number)")
        self._conn.commit()

    # ---------- helpers ----------
    @staticmethod
    def canonicalize_url(url: str) -> str:
        if not url:
            return ""
        u = url.split("?", 1)[0].rstrip("/")
        return u

    @staticmethod
    def _now_str() -> str:
        return datetime.utcnow().strftime("%Y-%m-%d %H:%M:%S")

    @staticmethod
    def make_signature(*parts) -> str:
        s = "|".join("" if p is None else str(p) for p in parts)
        return hashlib.sha1(s.encode("utf-8", errors="ignore")).hexdigest()

    # ---------- queries ----------
    def get_row(self, url: str):
        cu = self.canonicalize_url(url)
        cur = self._conn.execute("SELECT * FROM products WHERE source_url = ?", (cu,))
        return cur.fetchone()

    def is_scraped_or_uploaded(self, url: str) -> bool:
        cu = self.canonicalize_url(url)
        cur = self._conn.execute(
            "SELECT 1 FROM products WHERE source_url=? AND status IN ('scraped','uploaded')",
            (cu,)
        )
        return cur.fetchone() is not None

    def should_skip(self, url: str, force: bool = False, refresh_days: int | None = None) -> bool:
        """
        True => skip scraping.
        If force=True => never skip.
        If refresh_days set, rows older than that are NOT skipped.
        """
        if force:
            return False
        cu = self.canonicalize_url(url)
        cur = self._conn.execute(
            "SELECT scraped_at, status FROM products WHERE source_url=?", (cu,)
        )
        row = cur.fetchone()
        if not row:
            return False
        scraped_at, status = row[0], row[1]
        if refresh_days:
            try:
                dt = datetime.strptime(scraped_at, "%Y-%m-%d %H:%M:%S")
                if datetime.utcnow() - dt > timedelta(days=refresh_days):
                    return False
            except Exception:
                pass
        return status in ("scraped", "uploaded")

    def mark_scraped(self, url: str, *, article_number=None, title_norm=None,
                     pumpentyp=None, series=None, weight_kg=None, signature=None):
        cu = self.canonicalize_url(url)
        if not signature:
            signature = self.make_signature(title_norm, pumpentyp, series, weight_kg, article_number)
        now = self._now_str()
        self._conn.execute("""
        INSERT INTO products
            (source_url, article_number, title_norm, pumpentyp, series, weight_kg, hash_signature,
             scraped_at, status, attempts)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'scraped', 1)
        ON CONFLICT(source_url) DO UPDATE SET
            article_number=excluded.article_number,
            title_norm=excluded.title_norm,
            pumpentyp=excluded.pumpentyp,
            series=excluded.series,
            weight_kg=excluded.weight_kg,
            hash_signature=excluded.hash_signature,
            scraped_at=excluded.scraped_at,
            status='scraped',
            attempts=products.attempts+1
        """, (cu, article_number, title_norm, pumpentyp, series, weight_kg, signature, now))
        self._conn.commit()

    def mark_uploaded(self, url: str, shopify_product_id: int | None):
        cu = self.canonicalize_url(url)
        now = self._now_str()
        self._conn.execute("""
        UPDATE products
           SET uploaded_at=?, shopify_product_id=?, status='uploaded'
         WHERE source_url=?
        """, (now, shopify_product_id, cu))
        self._conn.commit()

    def record_error(self, url: str, message: str):
        cu = self.canonicalize_url(url)
        self._conn.execute("""
        INSERT INTO products (source_url, status, last_error, attempts)
        VALUES (?, 'error', ?, 1)
        ON CONFLICT(source_url) DO UPDATE SET
            status='error',
            last_error=excluded.last_error,
            attempts=products.attempts+1
        """, (cu, message[:2000]))
        self._conn.commit()

    def close(self):
        try:
            self._conn.close()
        except Exception:
            pass
