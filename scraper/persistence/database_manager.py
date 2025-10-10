"""
Database Manager - Handles all SQLite operations for scraped variants
"""
import os
import sqlite3
import threading
from utils.logger import get_logger


class DatabaseManager:
    """Manages SQLite database for tracking scraped variants"""
    
    def __init__(self, db_path="data/wilo_scraper.db"):
        self.db_path = db_path
        self.logger = get_logger(__name__)
        self._db_conn = None
        self._db_lock = threading.Lock()
        self._init_database()
    
    def _connect(self):
        """Get or create database connection"""
        if self._db_conn is None:
            os.makedirs(os.path.dirname(self.db_path) or ".", exist_ok=True)
            self._db_conn = sqlite3.connect(
                self.db_path,
                timeout=30,
                check_same_thread=False
            )
            self._db_conn.row_factory = sqlite3.Row
        return self._db_conn
    
    def _init_database(self):
        """Initialize database schema"""
        try:
            conn = self._connect()
            cur = conn.cursor()
            
            # Check if table exists
            cur.execute("""
                SELECT name FROM sqlite_master 
                WHERE type='table' AND name='scraped_variants'
            """)
            table_exists = cur.fetchone()
            
            if not table_exists:
                # Create new table
                cur.execute("""
                    CREATE TABLE scraped_variants (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        variant_url TEXT UNIQUE,
                        product_h1 TEXT,
                        version_title TEXT,
                        article_number TEXT,
                        sku TEXT,
                        scraped_at TEXT DEFAULT CURRENT_TIMESTAMP,
                        uploaded INTEGER DEFAULT 0,
                        shopify_product_id TEXT
                    );
                """)
                self.logger.info("✅ Created scraped_variants table")
            else:
                # Verify schema and add missing columns
                cur.execute("PRAGMA table_info(scraped_variants)")
                columns = {row[1] for row in cur.fetchall()}
                
                missing_columns = {
                    'version_title': 'TEXT',
                    'scraped_at': 'TEXT',
                    'uploaded': 'INTEGER DEFAULT 0',
                    'shopify_product_id': 'TEXT'
                }
                
                for col_name, col_type in missing_columns.items():
                    if col_name not in columns:
                        self.logger.warning(f"⚠️  Adding missing column: {col_name}")
                        cur.execute(f"ALTER TABLE scraped_variants ADD COLUMN {col_name} {col_type}")
            
            # Create indexes
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_sku ON scraped_variants(sku);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_article ON scraped_variants(article_number);")
            cur.execute("CREATE INDEX IF NOT EXISTS idx_scraped_variants_uploaded ON scraped_variants(uploaded);")
            
            conn.commit()
            self.logger.info("✅ Database initialized successfully")
            
        except Exception as e:
            self.logger.error(f"❌ DB init failed: {e}")
    
    def is_scraped(self, variant_url: str) -> bool:
        """Check if variant URL is already scraped"""
        try:
            with self._db_lock:
                conn = self._connect()
                cur = conn.cursor()
                cur.execute(
                    "SELECT 1 FROM scraped_variants WHERE variant_url = ? LIMIT 1;",
                    (variant_url,)
                )
                return cur.fetchone() is not None
        except Exception as e:
            self.logger.warning(f"is_scraped error: {e}")
            return False
    
    def mark_scraped(self, *, variant_url: str, product_h1: str, 
                    version_title: str, article_number: str | None, 
                    sku: str | None):
        """Mark variant as scraped"""
        try:
            import datetime
            timestamp = datetime.datetime.now().isoformat()
            
            with self._db_lock:
                conn = self._connect()
                cur = conn.cursor()
                
                # Try update first
                cur.execute("""
                    UPDATE scraped_variants
                    SET product_h1 = COALESCE(?, product_h1),
                        version_title = COALESCE(?, version_title),
                        article_number = COALESCE(?, article_number),
                        sku = COALESCE(?, sku),
                        scraped_at = ?
                    WHERE variant_url = ?;
                """, (product_h1 or None, version_title or None, 
                    article_number or None, sku or None, timestamp, variant_url))
                
                # If no update, insert
                if cur.rowcount == 0:
                    cur.execute("""
                        INSERT OR IGNORE INTO scraped_variants
                            (variant_url, product_h1, version_title, article_number, sku, scraped_at)
                        VALUES (?, ?, ?, ?, ?, ?);
                    """, (variant_url, product_h1 or None, version_title or None,
                        article_number or None, sku or None, timestamp))
                
                conn.commit()
        except Exception as e:
            self.logger.warning(f"mark_scraped error: {e}")



    def mark_uploaded(self, sku: str, shopify_product_id: str | None = None):
        """Mark variant as uploaded to Shopify"""
        try:
            if not sku:
                return
            with self._db_lock:
                conn = self._connect()
                cur = conn.cursor()
                
                if shopify_product_id:
                    cur.execute(
                        "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE sku=?;",
                        (str(shopify_product_id), sku)
                    )
                else:
                    cur.execute(
                        "UPDATE scraped_variants SET uploaded=1 WHERE sku=?;",
                        (sku,)
                    )
                
                conn.commit()
        except Exception as e:
            self.logger.warning(f"mark_uploaded error: {e}")
    
    def get_unuploaded_count(self) -> int:
        """Get count of scraped but not uploaded variants"""
        try:
            conn = self._connect()
            cur = conn.cursor()
            cur.execute("SELECT COUNT(*) FROM scraped_variants WHERE uploaded = 0;")
            result = cur.fetchone()
            return result[0] if result else 0
        except Exception as e:
            self.logger.warning(f"get_unuploaded_count error: {e}")
            return 0
    
    def close(self):
        """Close database connection"""
        if self._db_conn:
            self._db_conn.close()
            self._db_conn = None