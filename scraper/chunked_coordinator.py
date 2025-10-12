# scraper/chunked_coordinator.py
"""
Chunked Scraping Coordinator - Non-blocking Manual Upload Workflow

Scrapes variants in CHUNKS:
  - Buffers variants until `chunk_size`
  - Saves chunk to an in-memory "ready for upload" list
  - PAUSES (non-blocking) so you can upload via GUI/tools
  - You call `resume()` to continue
"""

import time
from typing import Any, Dict, List, Optional

from scraper.coordinator import WiloScraperCoordinator
from scraper.persistence.upload_tracker import UploadTracker
from utils.logger import get_logger


class ChunkedCoordinator(WiloScraperCoordinator):
    """
    Enhanced coordinator with VARIANT-LEVEL chunking and MANUAL upload workflow.
    NON-BLOCKING: No GUI dialogs; does not call check_pause() after pausing.
    The outer loop will continue once .resume() is called externally (e.g., by GUI).
    """

    def __init__(self, settings: Any):
        super().__init__(settings)
        self.logger = get_logger(__name__)

        # Upload tracker (lifetime record of uploads)
        self.upload_tracker = UploadTracker(
            tracker_path=getattr(settings, "upload_tracker_path", "data/upload_tracker.json")
        )

        # Chunk settings
        self.chunk_size: int = int(getattr(settings, "chunk_size", 210))
        self.auto_upload: bool = False  # ALWAYS FALSE for manual workflow

        # Buffers
        self._variant_buffer: List[Dict[str, Any]] = []      # builds current chunk
        self._ready_for_upload: List[Dict[str, Any]] = []    # accumulated variants awaiting manual upload

        # Stats
        self.chunk_stats: Dict[str, int] = {
            "chunks_processed": 0,
            "products_scraped": 0,
            "variants_scraped": 0,
            "variants_uploaded": 0,
            "variants_skipped": 0,
            "upload_failures": 0,  # kept for symmetry with auto mode
        }

        self.logger.info(
            f"📦 Chunked coordinator initialized (chunk_size={self.chunk_size}, MANUAL upload mode, non-blocking)"
        )


        self.upload_tracker = UploadTracker()
    
        # ✅ ADD THIS: Log how many products are already uploaded
        uploaded_count = len(self.upload_tracker.uploaded_skus)
        if uploaded_count > 0:
            self.logger.info(f"📋 Found {uploaded_count} previously uploaded products - will skip these")




    # -------------------- internal helper --------------------

    def _safe_progress(self, msg: str) -> None:
        """Call progress callback safely with a single message argument."""
        if self.progress_callback:
            try:
                self.progress_callback(msg)
            except Exception:
                pass

    # -------------------- OVERRIDE: variants processing (manual, non-blocking) --------------------

    def _process_variants(  # type: ignore[override]
        self,
        rows: List[Any],
        card_data: Dict[str, Any],
        product_h1: str,
        base_url: str,
        media_items: Dict[str, Any],
        short_desc: str,
        advantages: List[str],
        long_desc: str,
    ) -> List[Dict[str, Any]]:
        """
        OVERRIDE: Process variants with CHUNKING and PAUSE for manual upload.
        NON-BLOCKING: When a chunk is ready, we call self.pause() and RETURN to the caller loop.
        The outer product loop will resume once .resume() is triggered externally.
        """
        assert self.variant_extractor and self.technical_extractor and self.tab_navigator

        self.logger.info("=" * 80)
        self.logger.info(f"📦 CHUNKED PROCESSING (MANUAL/NON-BLOCKING): {len(rows)} variants for: {product_h1}")
        self.logger.info(f"   Chunk size: {self.chunk_size}")
        self.logger.info("=" * 80)

        # STEP 1: Extract ALL variant data upfront (stable references)
        variant_data_list: List[Dict[str, Any]] = []
        for idx, row in enumerate(rows):
            try:
                version_title = self.variant_extractor.extract_version_title(row, idx)
                article_number = self.variant_extractor.extract_article_number(row)
                variant_href = self.variant_extractor.extract_variant_href(row)
                variant_data_list.append(
                    {
                        "idx": idx,
                        "version_title": version_title,
                        "article_number": article_number,
                        "variant_href": variant_href,
                    }
                )
            except Exception as e:
                self.logger.warning(f"Failed to extract data from row {idx + 1}: {e}")
                variant_data_list.append(
                    {
                        "idx": idx,
                        "version_title": f"Variant {idx + 1}",
                        "article_number": None,
                        "variant_href": None,
                    }
                )

        # STEP 2: Process with chunking + non-blocking pause
        all_variants: List[Dict[str, Any]] = []

        for vd in variant_data_list:
            # Respect external pause (this will block until resume)
            self.check_pause()
            if not self.is_running:
                break

            idx = vd["idx"]
            try:
                variant = self._extract_single_variant_with_data(
                    vd,
                    card_data,
                    product_h1,
                    base_url,
                    media_items,
                    short_desc,
                    advantages,
                    long_desc,
                )

                if not variant:
                    self.logger.warning(f"⚠️  Variant {idx + 1}/{len(rows)} skipped (no data)")
                    continue

                if self._should_skip_variant(variant):
                    self.logger.info(
                        f"⏭️  [{idx + 1}/{len(rows)}] SKIPPED (already uploaded): {variant.get('sku')}"
                    )
                    self.chunk_stats["variants_skipped"] += 1
                    continue

                # Buffer variant
                self._variant_buffer.append(variant)
                all_variants.append(variant)
                self.chunk_stats["variants_scraped"] += 1

                self.logger.info(
                    f"✅ Variant {idx + 1}/{len(rows)} extracted "
                    f"(buffer: {len(self._variant_buffer)}/{self.chunk_size})"
                )

                # If chunk is full → save → non-blocking pause
                if len(self._variant_buffer) >= self.chunk_size:
                    self._save_and_pause_for_upload()
                    # NON-BLOCKING: we just pause and return control back up the call stack.
                    # The product loop above will call check_pause() at the next iteration.

            except Exception as e:
                self.logger.error(f"❌ Variant {idx + 1}/{len(rows)} failed: {e}")
                continue

        # STEP 3: Handle remaining variants as a final chunk
        if self._variant_buffer:
            self._save_and_pause_for_upload()
            # Again, non-blocking pause has been initiated. The outer loops will honor it via check_pause().

        self.chunk_stats["products_scraped"] += 1

        self.logger.info("\n" + "=" * 80)
        self.logger.info(f"✅ Product complete: {len(all_variants)} variants extracted")
        self.logger.info("=" * 80 + "\n")

        return all_variants

    # -------------------- Manual upload workflow --------------------



    def _should_skip_variant(self, sku: str, article_number: str) -> bool:
        """
        Check if variant should be skipped (already uploaded).
        Returns True if should skip, False if should scrape.
        """
        try:
            # Check upload tracker first (most reliable)
            if sku and self.upload_tracker.is_uploaded(sku):
                return True
            
            if article_number and self.upload_tracker.is_uploaded(article_number):
                return True
            
            # Check database as backup
            if sku:
                conn = sqlite3.connect(self.db_manager.db_path)
                cur = conn.cursor()
                cur.execute(
                    "SELECT uploaded FROM scraped_variants WHERE sku = ? AND uploaded = 1",
                    (sku,)
                )
                result = cur.fetchone()
                conn.close()
                
                if result:
                    return True
            
            return False
            
        except Exception as e:
            self.logger.warning(f"Error checking skip status: {e}")
            return False






    def _save_and_pause_for_upload(self) -> None:
        """
        Save chunk and PAUSE for manual upload.
        NON-BLOCKING: No dialogs; does not call check_pause(); just pause() and return.
        """
        if not self._variant_buffer:
            return

        chunk_num = self.chunk_stats["chunks_processed"] + 1
        chunk_variants = self._variant_buffer.copy()

        self.logger.info("\n🎯 BUFFER FULL - PREPARING MANUAL UPLOAD\n")
        self.logger.info("=" * 80)
        self.logger.info(f"💾 CHUNK #{chunk_num} READY")
        self.logger.info(f"   Variants: {len(chunk_variants)}")
        self.logger.info("=" * 80)

        # Add to ready list, update stats, clear buffer
        self._ready_for_upload.extend(chunk_variants)
        self.chunk_stats["chunks_processed"] += 1
        self._variant_buffer.clear()

        self.logger.info("\n🛑 SCRAPING PAUSED")
        self.logger.info(f"   📋 {len(self._ready_for_upload)} total variants ready for manual upload")
        self.logger.info("   Next steps:")
        self.logger.info("   1) Upload the 'ready' variants in your GUI/tool")
        self.logger.info("   2) Call clear_uploaded([...skus...]) after successful upload")
        self.logger.info("   3) Call resume() to continue scraping\n")

        self._safe_progress(
            f"⏸️  PAUSED: Chunk #{chunk_num} ready "
            f"({len(self._ready_for_upload)} variants total pending). "
            f"Upload manually, then click Resume."
        )

        # PAUSE — NON-BLOCKING (outer loops will respect .check_pause() on their next iteration)
        self.pause()
        self.logger.info("⏸️  Waiting for resume...")

    # ---- Public hooks for the GUI/tooling ----

    def get_ready_for_upload(self) -> List[Dict[str, Any]]:
        """Return a COPY of variants waiting for manual upload."""
        return self._ready_for_upload.copy()

    def clear_uploaded(self, uploaded_skus: List[str]) -> None:
        """Clear uploaded variants from buffer and mark in tracker"""
        try:
            if not uploaded_skus:
                return
            
            # Mark as uploaded in tracker
            for sku in uploaded_skus:
                self.upload_tracker.mark_uploaded(sku)
            
            # Mark in database
            for sku in uploaded_skus:
                if sku:
                    self.db_manager.mark_uploaded(sku)
            
            # Remove from buffer
            self._buffer = [v for v in self._buffer if v.get('sku') not in uploaded_skus]
            
            self.logger.info(f"✅ Cleared {len(uploaded_skus)} uploaded variants from buffer")
            
        except Exception as e:
            self.logger.error(f"Error clearing uploaded: {e}")



    def mark_as_uploaded(self, uploaded_skus: List[str]) -> None:
        """Mark products as uploaded"""
        if not uploaded_skus:
            return

        try:
            # Remove from local list
            self.scraped_products = [
                p for p in self.scraped_products 
                if p.get("sku") not in uploaded_skus and p.get("article_number") not in uploaded_skus
            ]

            # Clear from coordinator (this updates upload_tracker.json)
            if self.catalog_scraper and hasattr(self.catalog_scraper, "clear_uploaded"):
                self.catalog_scraper.clear_uploaded(uploaded_skus)
                self.logger.info(f"✅ Marked {len(uploaded_skus)} as uploaded")
            
        except Exception as e:
            self.logger.warning(f"⚠️ mark_as_uploaded error: {e}")
        finally:
            # Refresh UI count
            self.product_count_var.set(str(self._get_ready_product_count()))


    # -------------------- Override start_scraping for stats --------------------

    def start_scraping(self, max_products: Optional[int] = None):  # type: ignore[override]
        """Override to reset stats and print a final report."""
        try:
            # Reset
            self.chunk_stats = {k: 0 for k in self.chunk_stats.keys()}
            self._variant_buffer.clear()
            self._ready_for_upload.clear()

            self.logger.info("🚀 Starting CHUNKED scraping session (MANUAL, non-blocking)")
            self.logger.info(f"   Chunk size: {self.chunk_size}")
            self.logger.info(f"   Max products: {max_products or 'unlimited'}")

            result = super().start_scraping(max_products)

            self._print_final_stats()
            return result

        except Exception as e:
            self.logger.error(f"Scraping failed: {e}")
            self._print_final_stats()
            raise

    def _print_final_stats(self) -> None:
        """Print final scraping statistics."""
        stats = self.chunk_stats
        try:
            upload_stats = self.upload_tracker.get_upload_stats()
        except Exception:
            upload_stats = {"total_uploaded": 0}

        self.logger.info("\n" + "=" * 80)
        self.logger.info("📊 FINAL STATISTICS")
        self.logger.info("=" * 80)
        self.logger.info(f"Products scraped:      {stats['products_scraped']}")
        self.logger.info(f"Variants scraped:      {stats['variants_scraped']}")
        self.logger.info(f"Variants uploaded:     {stats['variants_uploaded']}")
        self.logger.info(f"Variants skipped:      {stats['variants_skipped']}")
        self.logger.info(f"Chunks processed:      {stats['chunks_processed']}")
        self.logger.info(f"Pending upload:        {len(self._ready_for_upload)}")
        self.logger.info("")
        self.logger.info(f"Total lifetime uploads: {upload_stats.get('total_uploaded', 0)}")
        self.logger.info("=" * 80 + "\n")

        self._safe_progress(
            f"✅ Complete! Products: {stats['products_scraped']}, "
            f"Variants: {stats['variants_scraped']}, "
            f"Uploaded (manual): {stats['variants_uploaded']}, "
            f"Skipped: {stats['variants_skipped']}, "
            f"Pending: {len(self._ready_for_upload)}"
        )
