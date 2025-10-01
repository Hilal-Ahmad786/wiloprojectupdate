# uploader/uploader.py
"""
Variant Uploader: wires scraped variants to your store backend and records results
in the same SQLite DB (tables: scraped_variants, uploaded_variants).

Features
- Modes: "all", "new_only", "retry_failed"
- Uses settings.scraper_db_path (default: data/wilo_scraper.db)
- Shopify REST uploader (optional). If no creds, can run in mock mode.
- Writes to uploaded_variants: (variant_url UNIQUE, sku, uploaded_utc, status, error)

Requirements (optional for real Shopify uploads):
- settings.shopify_store_domain   e.g. "yourstore.myshopify.com"
- settings.shopify_access_token   Admin API token
- settings.shopify_api_version    e.g. "2024-04" (default supplied)
- settings.mock_uploads           bool; if True, simulate successful uploads

Usage
    from uploader.uploader import Uploader

    up = Uploader(settings)
    # upload from scraped variants you just got in-memory:
    up.upload_batch(variants, mode="new_only")

    # OR upload from DB without passing variants:
    up.upload_from_db(mode="retry_failed", limit=100)
"""

from __future__ import annotations
import json
import sqlite3
import time
from typing import Iterable, Dict, Any, Optional

import requests  # only used if doing real Shopify uploads


class Uploader:
    def __init__(self, settings):
        self.settings = settings
        self.db_path = getattr(settings, "scraper_db_path", "data/wilo_scraper.db")
        self.mock_uploads = bool(getattr(settings, "mock_uploads", False))

        # Shopify bits (optional)
        self.shop_domain = getattr(settings, "shopify_store_domain", "") or ""
        self.shop_token = getattr(settings, "shopify_access_token", "") or ""
        self.api_version = getattr(settings, "shopify_api_version", "2024-04")

        self._ensure_schema()

    # -------------------------- Public API --------------------------

    def upload_batch(self, variants: Iterable[Dict[str, Any]], mode: str = "new_only") -> Dict[str, int]:
        """
        Upload a batch already in memory (e.g., just scraped).
        mode: "all" | "new_only" | "retry_failed"
        """
        stats = {"total": 0, "skipped": 0, "success": 0, "failed": 0}
        for v in variants:
            stats["total"] += 1
            vurl = (v.get("product_url") or "").split("?", 1)[0]
            sku = (v.get("sku") or "").strip()

            if not self._should_upload(vurl, mode):
                stats["skipped"] += 1
                continue

            ok, err = self._upload_one(v)
            if ok:
                self._mark_uploaded(vurl, sku, status="uploaded", error=None)
                stats["success"] += 1
            else:
                self._mark_uploaded(vurl, sku, status="failed", error=(err or "upload error"))
                stats["failed"] += 1
        return stats

    def upload_from_db(self, mode: str = "new_only", limit: Optional[int] = None) -> Dict[str, int]:
        """
        Pull candidates from scraped_variants and upload based on mode.
        If limit is None, upload all candidates.
        """
        candidates = self._list_candidates_from_db(mode=mode, limit=limit)
        return self.upload_batch(candidates, mode=mode)

    # -------------------------- Core upload --------------------------

    def _upload_one(self, variant: Dict[str, Any]) -> (bool, Optional[str]):
        """
        Upload a single variant to Shopify (or mock). Returns (ok, error_message).
        """
        if self.mock_uploads:
            # Simulate success for local testing
            time.sleep(0.1)
            return True, None

        if not self._has_shopify_creds():
            return False, "Missing Shopify credentials (set shopify_store_domain + shopify_access_token) or enable mock_uploads"

        try:
            # Build a minimal product payload (1 product : 1 variant)
            # You can extend with images, options, tags, metafields etc.
            payload = self._build_shopify_payload(variant)
            url = f"https://{self.shop_domain}/admin/api/{self.api_version}/products.json"
            headers = {
                "X-Shopify-Access-Token": self.shop_token,
                "Content-Type": "application/json",
                "Accept": "application/json",
            }
            resp = requests.post(url, headers=headers, data=json.dumps(payload), timeout=30)

            if resp.status_code in (200, 201):
                return True, None

            # Read error details from Shopify
            try:
                data = resp.json()
            except Exception:
                data = {"text": resp.text}
            return False, f"Shopify {resp.status_code}: {data}"

        except requests.RequestException as e:
            return False, f"Network error: {e}"
        except Exception as e:
            return False, str(e)

    def _build_shopify_payload(self, v: Dict[str, Any]) -> Dict[str, Any]:
        """
        Construct a minimal Shopify product with a single variant.
        """
        title = v.get("name") or v.get("specifications", {}).get("series") or "Wilo Product"
        body_html = v.get("full_description") or v.get("long_description") or v.get("short_description") or ""
        vendor = v.get("specifications", {}).get("brand") or "Wilo"
        sku = v.get("sku") or ""
        grams = None
        if v.get("weight_kg") is not None:
            try:
                grams = int(float(v["weight_kg"]) * 1000)
            except Exception:
                grams = None

        # If you have images URLs, Shopify wants them at product level
        images = []
        for url in (v.get("product_images") or []):
            images.append({"src": url})

        product = {
            "product": {
                "title": title,
                "body_html": body_html,
                "vendor": vendor,
                "status": "draft",  # safer to create as draft
                "images": images[:10],  # avoid spamming; adjust as needed
                "variants": [
                    {
                        "sku": sku,
                        "price": "0.00",     # fill later or map from your data
                        "requires_shipping": True if grams else False,
                        **({"weight": float(v["weight_kg"]), "weight_unit": "kg"} if v.get("weight_kg") else {}),
                    }
                ],
            }
        }
        return product

    # -------------------------- DB helpers --------------------------

    def _ensure_schema(self):
        con = sqlite3.connect(self.db_path)
        cur = con.cursor()
        # scraped_variants
        cur.execute("""
        CREATE TABLE IF NOT EXISTS scraped_variants (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          family_h1 TEXT NOT NULL,
          variant_url TEXT NOT NULL UNIQUE,
          article_number TEXT,
          sku TEXT,
          weight_kg REAL,
          scraped_utc TEXT NOT NULL DEFAULT (datetime('now'))
        );
        """)
        # uploaded_variants
        cur.execute("""
        CREATE TABLE IF NOT EXISTS uploaded_variants (
          id INTEGER PRIMARY KEY AUTOINCREMENT,
          variant_url TEXT NOT NULL UNIQUE,
          sku TEXT,
          uploaded_utc TEXT NOT NULL DEFAULT (datetime('now')),
          status TEXT NOT NULL DEFAULT 'uploaded',
          error TEXT
        );
        """)
        con.commit()
        con.close()

    def _get_upload_status(self, variant_url: str) -> Optional[str]:
        con = sqlite3.connect(self.db_path)
        cur = con.cursor()
        cur.execute("SELECT status FROM uploaded_variants WHERE variant_url=? ORDER BY uploaded_utc DESC LIMIT 1", (variant_url,))
        row = cur.fetchone()
        con.close()
        return row[0] if row else None

    def _mark_uploaded(self, variant_url: str, sku: str, status: str, error: Optional[str]):
        con = sqlite3.connect(self.db_path)
        cur = con.cursor()
        cur.execute("""
            INSERT INTO uploaded_variants (variant_url, sku, uploaded_utc, status, error)
            VALUES (?, ?, datetime('now'), ?, ?)
            ON CONFLICT(variant_url) DO UPDATE SET
              sku=excluded.sku,
              uploaded_utc=excluded.uploaded_utc,
              status=excluded.status,
              error=excluded.error
        """, (variant_url, sku, status, error))
        con.commit()
        con.close()

    def _should_upload(self, variant_url: str, mode: str) -> bool:
        """
        Decide based on previous upload status.
        - "all": always True
        - "new_only": upload if never uploaded successfully
        - "retry_failed": upload only if last status == 'failed'
        """
        if mode == "all":
            return True
        status = self._get_upload_status(variant_url)
        if mode == "new_only":
            return status != "uploaded"
        if mode == "retry_failed":
            return status == "failed"
        # default: play safe like new_only
        return status != "uploaded"

    def _list_candidates_from_db(self, mode: str, limit: Optional[int]) -> list[Dict[str, Any]]:
        """
        Pull rows from scraped_variants and attach fields expected by _upload_one.
        """
        con = sqlite3.connect(self.db_path)
        cur = con.cursor()

        # Base query: all scraped variants
        cur.execute("SELECT family_h1, variant_url, article_number, sku, weight_kg FROM scraped_variants")
        all_rows = cur.fetchall()
        con.close()

        results = []
        for family_h1, variant_url, article_number, sku, weight_kg in all_rows:
            vurl = (variant_url or "").split("?", 1)[0]
            if not self._should_upload(vurl, mode):
                continue

            # Minimal structure for uploader; expand as you need
            results.append({
                "name": family_h1,
                "full_description": "",
                "long_description": "",
                "short_description": "",
                "specifications": {"brand": "Wilo", "series": family_h1},
                "product_images": [],
                "product_url": vurl,
                "sku": sku or (article_number or ""),
                "weight_kg": weight_kg,
            })
            if limit and len(results) >= limit:
                break

        return results

    # -------------------------- Shopify helpers --------------------------

    def _has_shopify_creds(self) -> bool:
        return bool(self.shop_domain and self.shop_token)
