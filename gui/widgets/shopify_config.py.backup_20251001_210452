# shopify_config.py
"""
Complete Shopify configuration widget - ENGLISH VERSION
(Title normalization, price 0.01, weight -> Shopify weight,
inventory 1000, SKU fallback to title when no artikelnummer,
series tag, image alt = title, how many to upload control,
Strip '(Wilo - (Category) - ...)' from body headings,
Set product metafields (custom.pumpentyp, custom.gewicht),
Auto-pick first suggested Shopify Category (GraphQL),
Create/maintain Collection named by filter and set thumbnail.)
"""

import os
import re
import time
import json
import threading
import tkinter as tk
from datetime import datetime
from tkinter import ttk, messagebox, filedialog
import requests
import sqlite3
from pathlib import Path

# ----------------------------- Shopify Client -----------------------------

class ShopifyClient:
    def __init__(self, shop_url, access_token):
        self.shop_url = shop_url.strip()
        self.access_token = access_token.strip()
        if not self.shop_url.startswith('http'):
            if not self.shop_url.endswith('.myshopify.com'):
                self.shop_url = f"{self.shop_url}.myshopify.com"
            self.shop_url = f"https://{self.shop_url}"
        # Use same version for REST and GraphQL
        self.api_version = "2024-10"
        self.base_url = f"{self.shop_url}/admin/api/{self.api_version}"
        self.headers = {
            "X-Shopify-Access-Token": self.access_token,
            "Content-Type": "application/json",
        }

    # ----------------------- helpers (local) -----------------------
    def _escape_html(self, s: str) -> str:
        if s is None:
            return ""
        return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def _strip_meta_lines(self, text: str) -> str:
        if not text:
            return text
        pattern = re.compile(r"(?im)^\s*(Application|Anwendung|Product\s*Type|Produkttyp)\s*:\s*.*\s*$")
        return re.sub(pattern, "", text)

    def _remove_about_wilo(self, block: str) -> str:
        if not block:
            return block
        block = re.sub(r"(?is)<h3[^>]*>\s*About\s+Wilo\s*</h3>.*?(?=(<h\d|$))", "", block)
        block = re.sub(r"(?is)<h2[^>]*>\s*About\s+Wilo\s*</h2>.*?(?=(<h\d|$))", "", block)
        block = re.sub(r"(?im)^\s*(Über\s+Wilo|About\s+Wilo)\b.*$", "", block)
        return block

    def _tables_to_html(self, tables):
        table_style = "width:100%;border-collapse:collapse;margin:8px 0;"
        td_key = "border:1px solid #e5e7eb;padding:8px;text-align:left;width:45%;vertical-align:top;"
        td_val = "border:1px solid #e5e7eb;padding:8px;text-align:left;width:55%;vertical-align:top;"

        parts = []
        for tbl in tables or []:
            title = (tbl.get("title") or "").strip()
            data = tbl.get("data", {}) or {}
            if title:
                parts.append(f"<h4>{self._escape_html(title)}</h4>")
            parts.append(f'<table style="{table_style}"><tbody>')
            for k, v in data.items():
                k_html = self._escape_html((k or "").strip())
                v_html = self._escape_html((v or "").strip())
                parts.append(
                    f'<tr>'
                    f'<td style="{td_key}"><strong>{k_html}</strong></td>'
                    f'<td style="{td_val}">{v_html}</td>'
                    f'</tr>'
                )
            parts.append("</tbody></table>")
        return "\n".join(parts)

    def _validate_image_url(self, url):
        try:
            if not url or not isinstance(url, str):
                return None
            url = url.strip()
            if not url.startswith(("http://", "https://")):
                return None
            valid_ext = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")
            if any(ext in url.lower() for ext in valid_ext) or "wilo.com" in url.lower():
                try:
                    response = requests.head(url, timeout=6, allow_redirects=True)
                    if response.status_code == 200:
                        return url
                except:
                    pass
            return None
        except:
            return None

    def _parse_title_parts(self, raw_name: str):
        """
        From 'Wilo - (Wasserversorgungspumpe) - Atmos TERA-SCH150/230-45/2'
        -> ('Wasserversorgungspumpe', 'Atmos TERA-SCH150/230-45/2')
        """
        if not raw_name:
            return "", ""
        raw = raw_name.strip()

        m = re.match(r"^\s*Wilo\s*-\s*\(([^)]+)\)\s*-\s*(.+)$", raw)
        if m:
            return m.group(1).strip(), m.group(2).strip()

        m = re.match(r"^\s*Wilo\s*-\s*(.+)$", raw)
        if m:
            return "", m.group(1).strip()

        return "", raw

    def _extract_series_tag(self, clean_name: str) -> str:
        """
        Get a short series tag like 'Atmos TERA' from
        'Atmos TERA-SCH150/230-45/2' (stop before numeric/spec), but still
        capture alpha prefix from the first numeric token (e.g., 'TERA').
        """
        if not clean_name:
            return ""
        tokens = clean_name.split()
        series = []
        took_from_numeric_token = False
        for tok in tokens:
            alpha_pref = tok.split('-', 1)[0]
            alpha_pref = re.sub(r'[^A-Za-zÄÖÜäöüß]', '', alpha_pref)
            has_num = bool(re.search(r"[0-9/]", tok))

            if has_num:
                if alpha_pref and not took_from_numeric_token and len(series) < 2:
                    series.append(alpha_pref)
                    took_from_numeric_token = True
                break
            else:
                if alpha_pref:
                    series.append(alpha_pref)
                else:
                    break
            if len(series) >= 2:
                break
        return " ".join(series).strip()

    def _strip_wilo_heading_block(self, html: str) -> str:
        """
        Normalize any 'Wilo - (Category) - ...' title inside the body:
          - Remove any <h1> entirely.
          - Remove H2/H3 blocks that contain that 'Wilo - (...) - ...' shape.
          - Normalize any plain-text occurrences to 'Wilo {Category} {Rest}'.
        """
        if not html:
            return html

        # remove H1 blocks entirely
        html = re.sub(r"(?is)<h1[^>]*>.*?</h1>\s*", "", html)

        # remove H2/H3 heading that matches the bad pattern
        html = re.sub(
            r"(?is)<h[23][^>]*>\s*Wilo\s*(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*\([^)]*\)(?:&nbsp;|\s)*[–—-].*?</h[23]>\s*",
            "",
            html,
        )

        # normalize any lingering plain-text pattern
        html = re.sub(
            r"(?i)Wilo(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*\(([^)]+)\)(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*",
            r"Wilo \1 ",
            html,
        )

        # collapse multiple spaces
        html = re.sub(r"[ \t]{2,}", " ", html)
        return html

    # ----------------------- Weight parsing -----------------------
    def _parse_weight_kg(self, raw):
        """
        Accepts '12.5', '12,5', '12 kg', '12500 g', etc. -> float kg
        Returns None if nothing usable.
        """
        if raw is None:
            return None
        if isinstance(raw, (int, float)):
            return float(raw)
        s = str(raw).strip().lower().replace(",", ".")
        m = re.search(r"([-+]?\d*\.?\d+)\s*(kg|g)?\b", s)
        if not m:
            return None
        val = float(m.group(1))
        unit = (m.group(2) or "kg").lower()
        if unit == "g":
            val = val / 1000.0
        return round(val, 6)

    # ----------------------- GraphQL helpers -----------------------
    def _graphql(self, query: str, variables: dict = None):
        try:
            resp = requests.post(
                f"{self.base_url}/graphql.json",
                headers=self.headers,
                json={"query": query, "variables": variables or {}},
                timeout=20,
            )
            return resp
        except Exception as e:
            print(f"GraphQL call failed: {e}")
            return None

    def _pick_first_category_and_apply(self, product_id: int, query_text: str):
        """
        Look up Shopify product taxonomy by a query (we use the filter/category
        or the clean series) and set the first suggestion on the product.
        """
        gid_product = f"gid://shopify/Product/{product_id}"
        q = """
        query($q:String!) {
          productTaxonomyNodes(first: 1, query: $q) {
            edges { node { id fullName } }
          }
        }
        """
        mv = {"q": (query_text or "").strip() or "pump"}
        r = self._graphql(q, mv)
        if not r or r.status_code != 200:
            print(f"Category suggestion query failed: {getattr(r, 'status_code', None)} {getattr(r, 'text', '')}")
            return False

        data = r.json()
        edges = (((data or {}).get("data") or {}).get("productTaxonomyNodes") or {}).get("edges") or []
        if not edges:
            # generic fallback so we always try to set something
            r = self._graphql(q, {"q": "pump"})
            if not r or r.status_code != 200:
                print("No category suggestions (and fallback failed).")
                return False
            data = r.json()
            edges = (((data or {}).get("data") or {}).get("productTaxonomyNodes") or {}).get("edges") or []
            if not edges:
                print("No category suggestions even for fallback.")
                return False

        tax_id = edges[0]["node"]["id"]
        fullname = edges[0]["node"]["fullName"]
        print(f"Applying first suggested category: {fullname} ({tax_id})")

        m = """
        mutation setCat($id: ID!, $tax: ID!) {
          productUpdate(input: {id: $id, productCategory: { productTaxonomyNodeId: $tax }}) {
            product { id productCategory { productTaxonomyNode { id fullName } } }
            userErrors { field message }
          }
        }
        """
        rr = self._graphql(m, {"id": gid_product, "tax": tax_id})
        if not rr or rr.status_code != 200:
            print(f"Category update failed: {getattr(rr, 'status_code', None)} {getattr(rr, 'text', '')}")
            return False

        payload = rr.json()
        errs = (((payload or {}).get("data") or {}).get("productUpdate") or {}).get("userErrors") or []
        if errs:
            print("Category update userErrors:", errs)
            return False

        return True



    # ----------------------- Collections helpers -----------------------
    def _ensure_collection(self, title: str, first_image_src: str = None):
        """
        Ensure a Custom Collection named `title` exists.
        If missing, create it. If it exists but has no image and we got one,
        set the collection thumbnail to the provided image src.
        Returns (collection_id, did_create)
        """
        try:
            # Look up by title
            r = requests.get(
                f"{self.base_url}/custom_collections.json",
                headers=self.headers,
                params={"title": title, "limit": 1, "fields": "id,title,image"},
                timeout=15,
            )
            if r.status_code != 200:
                print("Failed to fetch collections:", r.status_code, r.text)
                return None, False

            items = (r.json() or {}).get("custom_collections") or []
            if items:
                coll = items[0]
                coll_id = coll["id"]
                # set thumbnail if missing and we have an image
                if not coll.get("image") and first_image_src:
                    up = requests.put(
                        f"{self.base_url}/custom_collections/{coll_id}.json",
                        headers=self.headers,
                        json={"custom_collection": {"id": coll_id, "image": {"src": first_image_src}}},
                        timeout=15,
                    )
                    if up.status_code not in (200, 201):
                        print("Failed to set collection image:", up.status_code, up.text)
                return coll_id, False

            # Create new
            payload = {"custom_collection": {"title": title}}
            if first_image_src:
                payload["custom_collection"]["image"] = {"src": first_image_src}

            cr = requests.post(
                f"{self.base_url}/custom_collections.json",
                headers=self.headers,
                json=payload,
                timeout=20,
            )
            if cr.status_code in (200, 201):
                coll = cr.json()["custom_collection"]
                return coll["id"], True
            else:
                print("Failed to create collection:", cr.status_code, cr.text)
                return None, False
        except Exception as e:
            print("ensure_collection error:", e)
            return None, False

    def _add_product_to_collection(self, product_id: int, collection_id: int):
        try:
            payload = {"collect": {"product_id": product_id, "collection_id": collection_id}}
            r = requests.post(f"{self.base_url}/collects.json", headers=self.headers, json=payload, timeout=15)
            if r.status_code in (200, 201):
                return True
            # Ignore if duplicate (Shopify returns 422 for duplicate)
            if r.status_code == 422:
                return True
            print("add_product_to_collection failed:", r.status_code, r.text)
            return False
        except Exception as e:
            print("add_product_to_collection error:", e)
            return False

    # ----------------------- Metafields helpers -----------------------
    def _upsert_product_metafield(self, product_id: int, namespace: str, key: str, value: str, mtype: str):
        """
        Upsert a product metafield (tries to find and PUT, else POST).
        mtype examples: 'single_line_text_field', 'number_decimal'
        """
        try:
            # try to find existing metafield
            getr = requests.get(
                f"{self.base_url}/products/{product_id}/metafields.json",
                headers=self.headers,
                params={"namespace": namespace, "key": key, "limit": 250},
                timeout=15,
            )
            if getr.status_code == 200:
                items = (getr.json() or {}).get("metafields") or []
                if items:
                    mid = items[0]["id"]
                    putr = requests.put(
                        f"{self.base_url}/metafields/{mid}.json",
                        headers=self.headers,
                        json={"metafield": {"id": mid, "value": str(value), "type": mtype}},
                        timeout=15,
                    )
                    if putr.status_code in (200, 201):
                        return True
                    print("PUT metafield failed:", putr.status_code, putr.text)
                    return False

            # create new
            post_payload = {
                "metafield": {
                    "namespace": namespace,
                    "key": key,
                    "value": str(value),
                    "type": mtype,
                    "owner_resource": "product",
                    "owner_id": product_id,
                }
            }
            postr = requests.post(
                f"{self.base_url}/metafields.json",
                headers=self.headers,
                json=post_payload,
                timeout=15,
            )
            if postr.status_code in (200, 201):
                return True
            print("POST metafield failed:", postr.status_code, postr.text)
            return False
        except Exception as e:
            print("upsert metafield error:", e)
            return False

    def _set_product_metafields(self, product_id: int, pumpentyp: str, weight_kg):
        # Pumpentyp as text
        if pumpentyp:
            ok = self._upsert_product_metafield(product_id, "custom", "pumpentyp", pumpentyp, "single_line_text_field")
            if not ok:
                print("Warning: failed to set custom.pumpentyp")

        # Gewicht – number_decimal preferred; fallback to text if needed
        if weight_kg is not None:
            weight_str = f"{float(weight_kg):.3f}".rstrip("0").rstrip(".")
            ok = self._upsert_product_metafield(product_id, "custom", "gewicht", weight_str, "number_decimal")
            if not ok:
                ok2 = self._upsert_product_metafield(product_id, "custom", "gewicht", f"{weight_str} kg", "single_line_text_field")
                if not ok2:
                    print("Warning: failed to set custom.gewicht")

    # ----------------------- main create -----------------------
    def create_product(self, product_data, status='draft', default_inventory=1000):
        """
        Create product with:
        - Title formatted as "Wilo {category-from-name} {clean_name}" (no dashes/brackets before name)
        - Body cleaned and normalized
        - Images validated; alt set to final title
        - Variant weight from product_data['weight_kg'] (kg)
        - Price fixed at 0.01
        - SKU = article_number if present, else fall back to final title
        - Tags include short series (e.g., 'Atmos TERA')
        - Product metafields: custom.pumpentyp, custom.gewicht
        - Product category: first suggested Shopify taxonomy node
        - Ensure collection named by filter (pumpentyp), add product, set thumbnail if missing
        """
        try:
            print("=" * 80)
            print("SHOPIFY PRODUCT CREATION - CLEANED DESCRIPTION")

            raw_name = (product_data.get('name') or 'Wilo Product').strip()
            short_description = product_data.get('short_description', '') or ''
            advantages = product_data.get('advantages', []) or []
            table_data = product_data.get('technical_specifications', []) or []
            long_description = product_data.get('long_description', '') or ''
            prebuilt_full = (product_data.get('full_description') or '').strip()

            # robust weight parsing
            weight_kg_raw = product_data.get('weight_kg', None)
            weight_kg = self._parse_weight_kg(weight_kg_raw)

            article_number = (product_data.get('article_number') or "").strip()

            # Build Title exactly as requested (remove " - (Category) - ")
            cat_from_name, clean_name = self._parse_title_parts(raw_name)
            title = " ".join(x for x in ["Wilo", cat_from_name, clean_name] if x).strip()

            print(f"Title: {title}")
            print(f"Raw name: {raw_name}")
            print(f"Weight raw: {weight_kg_raw} -> parsed kg: {weight_kg}")
            print(f"Article number (-> SKU): '{article_number}'")

            # ---------------- build body_html ----------------
            def sanitize_block(t: str) -> str:
                t = self._strip_meta_lines(t or '')
                t = self._remove_about_wilo(t)
                return t.strip()

            if prebuilt_full:
                body_html = sanitize_block(prebuilt_full)
                body_html = self._strip_wilo_heading_block(body_html)
            else:
                html_parts = []
                intro = short_description.strip()

                # avoid echoing product name at the start
                if intro and clean_name and intro.lower().startswith(clean_name.lower()):
                    intro = intro[len(clean_name):].strip()
                first_word = clean_name.split()[0] if clean_name else ""
                if intro and first_word and intro.lower().startswith(first_word.lower()):
                    intro = intro[len(first_word):].strip()

                intro = sanitize_block(intro)
                if intro and len(intro) > 20:
                    html_parts.append(f"<div class='product-intro'>{self._escape_html(intro)}</div>")

                if advantages:
                    html_parts.append("<h3>Ihre Vorteile</h3>")
                    html_parts.append("<ul>")
                    for advantage in advantages:
                        adv = (advantage or "").strip()
                        if adv and len(adv) > 10:
                            html_parts.append(f"<li>{self._escape_html(adv)}</li>")
                    html_parts.append("</ul>")

                if table_data:
                    html_parts.append("<h3>Technische Spezifikationen</h3>")
                    html_parts.append(self._tables_to_html(table_data))

                if long_description:
                    for para in long_description.split("\n\n"):
                        p = sanitize_block(para)
                        if not p or len(p) <= 30:
                            continue
                        if clean_name and p.lower().startswith(clean_name.lower()):
                            p = p[len(clean_name):].strip()
                        if len(p) > 20:
                            html_parts.append(f"<p>{self._escape_html(p)}</p>")

                body_html = "\n".join(html_parts)
                body_html = self._strip_wilo_heading_block(body_html)

            # ---------------- images ----------------
            valid_images = []
            card_image = product_data.get('card_image_url', '')
            product_images = product_data.get('product_images', []) or []

            print(f"Processing images: card={bool(card_image)}, product={len(product_images)}")

            if card_image:
                validated = self._validate_image_url(card_image)
                if validated:
                    valid_images.append({'src': validated, 'alt': title})

            for img_url in product_images[:15]:
                if not img_url:
                    continue
                validated = self._validate_image_url(img_url)
                if validated and validated not in [img['src'] for img in valid_images]:
                    valid_images.append({'src': validated, 'alt': title})

            first_image_src = valid_images[0]['src'] if valid_images else None

            # ---------------- variant ----------------
            variant = {
                'title': 'Standard',
                'price': '0.01',
                'inventory_management': 'shopify',
                'inventory_policy': 'deny',
                'inventory_quantity': int(default_inventory),
                'requires_shipping': True,
                'taxable': True,
            }

            # SKU rule: article number or fall back to TITLE
            variant['sku'] = article_number if article_number else title

            # Weight in kg (also set grams so UI reflects correctly)
            if isinstance(weight_kg, (int, float)) and weight_kg is not None and weight_kg > 0:
                variant['weight'] = float(weight_kg)
                variant['weight_unit'] = 'kg'
                try:
                    variant['grams'] = int(round(float(weight_kg) * 1000))
                except Exception:
                    pass

            # ---------------- tags ----------------
            series_tag = self._extract_series_tag(clean_name)  # e.g., 'Atmos TERA'
            tag_items = [t for t in ["Wilo", cat_from_name, "German Quality", series_tag] if t]
            # dedupe while preserving order
            tags_str = ", ".join(dict.fromkeys(tag_items))

            # ---------------- payload ----------------
            shopify_product = {
                'title': title,
                'body_html': body_html,
                'vendor': 'Wilo',
                # Product type string: use the FILTER/CATEGORY part
                'product_type': cat_from_name or "Pumpen",
                'tags': tags_str,
                'status': status,
                'variants': [variant]
            }
            if valid_images:
                shopify_product['images'] = valid_images

            print(f"Creating product (status={status})...")
            response = requests.post(
                f"{self.base_url}/products.json",
                headers=self.headers,
                json={'product': shopify_product},
                timeout=40
            )

            if response.status_code != 201:
                print(f"ERROR: {response.status_code} - {response.text}")
                print("=" * 80)
                return None

            product = response.json()['product']
            pid = product['id']
            print(f"SUCCESS: Created product {pid}")

            # ---------------- set metafields ----------------
            self._set_product_metafields(pid, pumpentyp=cat_from_name, weight_kg=weight_kg)

            # ---------------- set (first) suggested category via GraphQL ----------------
            # Try with the filter first; if nothing returns, try with the short series or clean name, then generic.
            if not self._pick_first_category_and_apply(pid, cat_from_name):
                if not self._pick_first_category_and_apply(pid, series_tag or clean_name):
                    self._pick_first_category_and_apply(pid, "pump")

            # ---------------- ensure & update collection ----------------
            if cat_from_name:
                coll_id, _created = self._ensure_collection(cat_from_name, first_image_src=first_image_src)
                if coll_id:
                    self._add_product_to_collection(pid, coll_id)

            print("=" * 80)
            return product

        except Exception as e:
            print(f"ERROR creating product: {e}")
            import traceback
            traceback.print_exc()
            return None


# ----------------------------- GUI -----------------------------

class ShopifyConfig(ttk.LabelFrame):
    def __init__(self, parent, settings):
        super().__init__(parent, text="Shopify Integration", padding="10")
        self.settings = settings
        self.is_connected = False
        self._create_widgets()

    def _create_widgets(self):
        # Connection Section
        connection_frame = ttk.LabelFrame(self, text="Connection Settings", padding="5")
        connection_frame.pack(fill='x', pady=5)

        ttk.Label(connection_frame, text="Shop URL:").grid(row=0, column=0, sticky='w', pady=2)
        self.shop_url_var = tk.StringVar(value=getattr(self.settings, 'shopify_shop_url', ''))
        shop_entry = ttk.Entry(connection_frame, textvariable=self.shop_url_var, width=40)
        shop_entry.grid(row=0, column=1, sticky='w', padx=5)
        ttk.Label(connection_frame, text="(e.g., myshop.myshopify.com)", font=('Arial', 8)).grid(row=0, column=2, sticky='w', padx=5)

        ttk.Label(connection_frame, text="Access Token:").grid(row=1, column=0, sticky='w', pady=2)
        self.access_token_var = tk.StringVar(value=getattr(self.settings, 'shopify_access_token', ''))
        token_entry = ttk.Entry(connection_frame, textvariable=self.access_token_var, width=40, show="*")
        token_entry.grid(row=1, column=1, sticky='w', padx=5)

        self.show_token_var = tk.BooleanVar()
        show_cb = ttk.Checkbutton(
            connection_frame,
            text="Show",
            variable=self.show_token_var,
            command=lambda: token_entry.config(show="" if self.show_token_var.get() else "*")
        )
        show_cb.grid(row=1, column=2, sticky='w', padx=5)

        button_frame = ttk.Frame(connection_frame)
        button_frame.grid(row=2, column=0, columnspan=3, pady=10, sticky='w')

        self.test_button = ttk.Button(button_frame, text="Test Connection", command=self.test_connection)
        self.test_button.pack(side='left', padx=5)

        self.save_button = ttk.Button(button_frame, text="Save Settings", command=self.save_settings)
        self.save_button.pack(side='left', padx=5)

        self.status_var = tk.StringVar(value="Not connected")
        status_label = ttk.Label(connection_frame, textvariable=self.status_var)
        status_label.grid(row=3, column=0, columnspan=3, pady=5, sticky='w')

        # Upload Section
        upload_frame = ttk.LabelFrame(self, text="Product Upload", padding="5")
        upload_frame.pack(fill='x', pady=5)

        upload_controls = ttk.Frame(upload_frame)
        upload_controls.pack(fill='x', pady=5)

        self.upload_button = ttk.Button(
            upload_controls,
            text="Upload Scraped Products",
            command=self.upload_scraped_products,
            state='disabled'
        )
        self.upload_button.pack(side='left', padx=5)

        self.export_button = ttk.Button(upload_controls, text="Export Products", command=self.export_products)
        self.export_button.pack(side='left', padx=5)

        self.progress_var = tk.StringVar(value="Ready for upload")
        ttk.Label(upload_frame, textvariable=self.progress_var).pack(pady=5)

        self.progress_bar = ttk.Progressbar(upload_frame, mode='determinate')
        self.progress_bar.pack(fill='x', pady=5)

        # Upload options
        options_frame = ttk.LabelFrame(upload_frame, text="Upload Options", padding="5")
        options_frame.pack(fill='x', pady=5)

        self.draft_mode_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(
            options_frame,
            text="Create products as drafts (recommended)",
            variable=self.draft_mode_var
        ).grid(row=0, column=0, columnspan=3, sticky='w', pady=(0, 6))

        ttk.Label(options_frame, text="How many products to upload:").grid(row=1, column=0, sticky='w')

        self.upload_mode_var = tk.StringVar(value="all")  # 'all' or 'limit'
        self.upload_limit_var = tk.IntVar(value=10)

        all_rb = ttk.Radiobutton(options_frame, text="All", value="all", variable=self.upload_mode_var, command=self._toggle_limit_state)
        limit_rb = ttk.Radiobutton(options_frame, text="Limit to:", value="limit", variable=self.upload_mode_var, command=self._toggle_limit_state)
        all_rb.grid(row=1, column=1, sticky='w', padx=(10, 0))
        limit_rb.grid(row=1, column=2, sticky='w', padx=(10, 2))

        self.limit_spin = ttk.Spinbox(options_frame, from_=1, to=100000, textvariable=self.upload_limit_var, width=8, state='disabled')
        self.limit_spin.grid(row=1, column=3, sticky='w')

        # Results section
        results_frame = ttk.LabelFrame(self, text="Upload Results", padding="5")
        results_frame.pack(fill='both', expand=True, pady=5)

        self.results_text = tk.Text(results_frame, height=8, state='disabled')
        scrollbar = ttk.Scrollbar(results_frame, orient='vertical', command=self.results_text.yview)
        self.results_text.configure(yscrollcommand=scrollbar.set)
        self.results_text.pack(side='left', fill='both', expand=True)
        scrollbar.pack(side='right', fill='y')

    def _toggle_limit_state(self):
        if self.upload_mode_var.get() == "limit":
            self.limit_spin.config(state='normal')
        else:
            self.limit_spin.config(state='disabled')

    # ----------------------------- Connection -----------------------------

    def test_connection(self):
        shop_url = self.shop_url_var.get().strip()
        access_token = self.access_token_var.get().strip()

        if not shop_url or not access_token:
            messagebox.showwarning("Missing Information", "Please enter Shop URL and Access Token")
            return

        self.status_var.set("Testing connection...")
        self.test_button.config(state='disabled')

        thread = threading.Thread(target=self._test_connection_worker)
        thread.daemon = True
        thread.start()

    def _test_connection_worker(self):
        try:
            shop_url = self.shop_url_var.get().strip()
            access_token = self.access_token_var.get().strip()

            if not shop_url.startswith('http'):
                if not shop_url.endswith('.myshopify.com'):
                    shop_url = f"{shop_url}.myshopify.com"
                shop_url = f"https://{shop_url}"

            headers = {'X-Shopify-Access-Token': access_token, 'Content-Type': 'application/json'}
            # Just hit /shop.json to verify token
            response = requests.get(f"{shop_url}/admin/api/2024-10/shop.json", headers=headers, timeout=12)

            if response.status_code == 200:
                shop_data = response.json().get('shop', {})
                shop_name = shop_data.get('name', 'Unknown')
                self.after(0, self._update_connection_status, True, shop_name)
            else:
                self.after(0, self._update_connection_status, False, f"HTTP {response.status_code}")
        except Exception as e:
            self.after(0, self._update_connection_status, False, str(e))

    def _update_connection_status(self, success, info=None):
        try:
            if success:
                self.is_connected = True
                self.status_var.set(f"Connected to {info}")
                self.upload_button.config(state='normal')
                messagebox.showinfo("Success", f"Successfully connected to {info}!")
            else:
                self.is_connected = False
                self.status_var.set(f"Connection failed: {info}")
                messagebox.showerror("Error", f"Connection failed: {info}")
        finally:
            self.test_button.config(state='normal')

    def save_settings(self):
        try:
            if hasattr(self.settings, 'shopify_shop_url'):
                self.settings.shopify_shop_url = self.shop_url_var.get().strip()
            if hasattr(self.settings, 'shopify_access_token'):
                self.settings.shopify_access_token = self.access_token_var.get().strip()
            if hasattr(self.settings, 'save'):
                self.settings.save()
            messagebox.showinfo("Success", "Settings saved successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Save failed: {e}")

    # ----------------------------- Upload -----------------------------

    def upload_scraped_products(self):
        if not self.is_connected:
            messagebox.showwarning("Not Connected", "Please test connection first")
            return

        products = self.get_scraped_products()
        if not products:
            messagebox.showwarning("No Products", "No products to upload found")
            return

        if self.upload_mode_var.get() == "limit":
            n = max(1, int(self.upload_limit_var.get() or 1))
            products_to_upload = products[:n]
        else:
            products_to_upload = products

        count = len(products_to_upload)
        result = messagebox.askyesno("Confirm Upload", f"Upload {count} products to Shopify?")
        if not result:
            return

        self.upload_button.config(state='disabled')
        thread = threading.Thread(target=self._upload_worker, args=(products_to_upload,))
        thread.daemon = True
        thread.start()

    def _upload_worker(self, products):
        try:
            client = ShopifyClient(self.shop_url_var.get(), self.access_token_var.get())
            successful = []
            failed = []

            self.after(0, lambda: self.progress_bar.config(maximum=len(products), value=0))

            for i, product in enumerate(products):
                self.after(0, lambda i=i, p=product: self.progress_var.set(f"Uploading {i+1}/{len(products)}: {p.get('name', 'Unknown')}"))

                status = 'draft' if self.draft_mode_var.get() else 'active'
                result = client.create_product(product, status=status, default_inventory=1000)

                if result:
                    shopify_id = result['id']
                    successful.append({'product': product, 'shopify_id': shopify_id})
                    print(f"SUCCESS: {product.get('name')} (ID: {shopify_id})")
                    
                    # 🆕 Mark as uploaded in database
                    self._mark_uploaded_in_db(product, shopify_id)

                    
                    sku = product.get('sku')
                    if sku:
                        try:
                            import sqlite3
                            db_path = self.settings.scraper_db_path
                            conn = sqlite3.connect(db_path)
                            cur = conn.cursor()
                            cur.execute(
                                "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE sku=?",
                                (str(result['id']), sku)
                            )
                            conn.commit()
                            conn.close()
                        except Exception as e:
                            self.logger.warning(f"Could not mark SKU as uploaded: {e}")
                    
                    print(f"SUCCESS: {product.get('name')} (ID: {result['id']})")














                    print(f"SUCCESS: {product.get('name')} (ID: {result['id']})")
                else:
                    failed.append({'product': product, 'error': 'Creation failed'})
                    print(f"FAILED: {product.get('name')}")

                self.after(0, lambda i=i: self.progress_bar.config(value=i+1))
                time.sleep(0.4)

            self.after(0, lambda: self._display_results(successful, failed))
        except Exception as e:
            self.after(0, lambda: messagebox.showerror("Error", f"Upload failed: {e}"))
        finally:
            self.after(0, lambda: self.upload_button.config(state='normal'))
            self.after(0, lambda: self.progress_var.set("Upload completed"))

    def _display_results(self, successful, failed):
        self.results_text.config(state='normal')
        self.results_text.delete(1.0, tk.END)

        timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        self.results_text.insert(tk.END, f"=== UPLOAD RESULTS - {timestamp} ===\n\n")

        self.results_text.insert(tk.END, f"Total: {len(successful) + len(failed)}\n")
        self.results_text.insert(tk.END, f"Successful: {len(successful)}\n")
        self.results_text.insert(tk.END, f"Failed: {len(failed)}\n\n")

        if successful:
            self.results_text.insert(tk.END, "=== SUCCESSFUL ===\n")
            for item in successful:
                product = item['product']
                shopify_id = item['shopify_id']
                self.results_text.insert(tk.END, f"✅ {product.get('name', 'Unknown')} (ID: {shopify_id})\n")
            self.results_text.insert(tk.END, "\n")

        if failed:
            self.results_text.insert(tk.END, "=== FAILED ===\n")
            for item in failed:
                product = item['product']
                error = item.get('error', 'Unknown error')
                self.results_text.insert(tk.END, f"❌ {product.get('name', 'Unknown')} - {error}\n")

        self.results_text.config(state='disabled')

        if len(failed) == 0:
            messagebox.showinfo("Completed", f"All {len(successful)} products uploaded successfully!")
        else:
            messagebox.showwarning("Completed with Errors", f"Successful: {len(successful)}, Failed: {len(failed)}")

    # ----------------------------- Misc -----------------------------

    def export_products(self):
        products = self.get_scraped_products()
        if not products:
            messagebox.showwarning("No Products", "No products to export")
            return

        file_path = filedialog.asksaveasfilename(
            title="Save Products",
            defaultextension=".json",
            filetypes=[("JSON Files", "*.json"), ("All Files", "*.*")]
        )

        if not file_path:
            return

        try:
            with open(file_path, 'w', encoding='utf-8') as f:
                json.dump(products, f, indent=2, ensure_ascii=False)
            messagebox.showinfo("Exported", f"{len(products)} products exported successfully!")
        except Exception as e:
            messagebox.showerror("Error", f"Export failed: {e}")

    def get_scraped_products(self):
        return []

    def set_scraped_products_getter(self, getter_func):
        self.get_scraped_products = getter_func

    def get_settings(self):
        return {
            'shop_url': self.shop_url_var.get(),
            'access_token': self.access_token_var.get()
        }



    def _mark_uploaded_in_db(self, product, shopify_product_id):
        """Mark product as uploaded in the scraper database"""
        try:
            sku = product.get('sku')
            article_number = product.get('article_number')
            product_url = product.get('product_url', '')
            
            if not (sku or article_number or product_url):
                return
            
            # Get database path from settings
            db_path = getattr(self.settings, 'scraper_db_path', 'data/wilo_scraper.db')
            
            if not Path(db_path).exists():
                print(f"⚠️ Database not found at {db_path}")
                return
            
            conn = sqlite3.connect(db_path)
            cur = conn.cursor()
            
            # Try to update by SKU first
            if sku:
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE sku=?",
                    (str(shopify_product_id), sku)
                )
                rows_updated = cur.rowcount
                
                if rows_updated > 0:
                    print(f"✅ Marked SKU '{sku}' as uploaded (Shopify ID: {shopify_product_id})")
            
            # Fallback: try by article number
            if article_number and (not sku or cur.rowcount == 0):
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE article_number=?",
                    (str(shopify_product_id), article_number)
                )
                if cur.rowcount > 0:
                    print(f"✅ Marked article '{article_number}' as uploaded")
            
            # Last resort: try by product URL
            if product_url and cur.rowcount == 0:
                # Canonicalize URL (remove query params)
                clean_url = product_url.split('?')[0]
                cur.execute(
                    "UPDATE scraped_variants SET uploaded=1, shopify_product_id=? WHERE variant_url=?",
                    (str(shopify_product_id), clean_url)
                )
                if cur.rowcount > 0:
                    print(f"✅ Marked URL as uploaded")
            
            conn.commit()
            conn.close()
            
        except Exception as e:
            print(f"⚠️ Could not mark product as uploaded in DB: {e}")
            # Don't fail the upload if DB update fails
