# shopify_config.py
"""
Complete Shopify configuration widget - ENGLISH VERSION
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
        if not html:
            return html
        html = re.sub(r"(?is)<h1[^>]*>.*?</h1>\s*", "", html)
        html = re.sub(
            r"(?is)<h[23][^>]*>\s*Wilo\s*(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*\([^)]*\)(?:&nbsp;|\s)*[–—-].*?</h[23]>\s*",
            "",
            html,
        )
        html = re.sub(
            r"(?i)Wilo(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*\(([^)]+)\)(?:&nbsp;|\s)*[–—-](?:&nbsp;|\s)*",
            r"Wilo \1 ",
            html,
        )
        html = re.sub(r"[ \t]{2,}", " ", html)
        return html

    def _parse_weight_kg(self, raw):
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
            print(f"Category suggestion query failed: {getattr(r, 'status_code', None)}")
            return False

        data = r.json()
        edges = (((data or {}).get("data") or {}).get("productTaxonomyNodes") or {}).get("edges") or []
        if not edges:
            r = self._graphql(q, {"q": "pump"})
            if not r or r.status_code != 200:
                return False
            data = r.json()
            edges = (((data or {}).get("data") or {}).get("productTaxonomyNodes") or {}).get("edges") or []
            if not edges:
                return False

        tax_id = edges[0]["node"]["id"]
        fullname = edges[0]["node"]["fullName"]
        print(f"Applying category: {fullname}")

        m = """
        mutation setCat($id: ID!, $tax: ID!) {
          productUpdate(input: {id: $id, productCategory: { productTaxonomyNodeId: $tax }}) {
            product { id }
            userErrors { field message }
          }
        }
        """
        rr = self._graphql(m, {"id": gid_product, "tax": tax_id})
        if not rr or rr.status_code != 200:
            return False

        payload = rr.json()
        errs = (((payload or {}).get("data") or {}).get("productUpdate") or {}).get("userErrors") or []
        if errs:
            print("Category update errors:", errs)
            return False

        return True

    def _ensure_collection(self, title: str, first_image_src: str = None):
        try:
            r = requests.get(
                f"{self.base_url}/custom_collections.json",
                headers=self.headers,
                params={"title": title, "limit": 1, "fields": "id,title,image"},
                timeout=15,
            )
            if r.status_code != 200:
                return None, False

            items = (r.json() or {}).get("custom_collections") or []
            if items:
                coll = items[0]
                coll_id = coll["id"]
                if not coll.get("image") and first_image_src:
                    up = requests.put(
                        f"{self.base_url}/custom_collections/{coll_id}.json",
                        headers=self.headers,
                        json={"custom_collection": {"id": coll_id, "image": {"src": first_image_src}}},
                        timeout=15,
                    )
                return coll_id, False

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
            return None, False
        except Exception as e:
            print("ensure_collection error:", e)
            return None, False

    def _add_product_to_collection(self, product_id: int, collection_id: int):
        try:
            payload = {"collect": {"product_id": product_id, "collection_id": collection_id}}
            r = requests.post(f"{self.base_url}/collects.json", headers=self.headers, json=payload, timeout=15)
            if r.status_code in (200, 201, 422):
                return True
            return False
        except Exception as e:
            print("add_product_to_collection error:", e)
            return False

    def _upsert_product_metafield(self, product_id: int, namespace: str, key: str, value: str, mtype: str):
        try:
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
                    return False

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
            return False
        except Exception as e:
            print("upsert metafield error:", e)
            return False

    def _set_product_metafields(self, product_id: int, pumpentyp: str, weight_kg):
        if pumpentyp:
            self._upsert_product_metafield(product_id, "custom", "pumpentyp", pumpentyp, "single_line_text_field")

        if weight_kg is not None:
            weight_str = f"{float(weight_kg):.3f}".rstrip("0").rstrip(".")
            ok = self._upsert_product_metafield(product_id, "custom", "gewicht", weight_str, "number_decimal")
            if not ok:
                self._upsert_product_metafield(product_id, "custom", "gewicht", f"{weight_str} kg", "single_line_text_field")

    def create_product(self, product_data, status='draft', default_inventory=1000):
        try:
            raw_name = (product_data.get('name') or 'Wilo Product').strip()
            short_description = product_data.get('short_description', '') or ''
            advantages = product_data.get('advantages', []) or []
            table_data = product_data.get('technical_specifications', []) or []
            long_description = product_data.get('long_description', '') or ''
            prebuilt_full = (product_data.get('full_description') or '').strip()

            weight_kg_raw = product_data.get('weight_kg', None)
            weight_kg = self._parse_weight_kg(weight_kg_raw)
            article_number = (product_data.get('article_number') or "").strip()

            cat_from_name, clean_name = self._parse_title_parts(raw_name)
            title = " ".join(x for x in ["Wilo", cat_from_name, clean_name] if x).strip()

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

            valid_images = []
            card_image = product_data.get('card_image_url', '')
            product_images = product_data.get('product_images', []) or []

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

            variant = {
                'title': 'Standard',
                'price': '0.01',
                'inventory_management': 'shopify',
                'inventory_policy': 'deny',
                'inventory_quantity': int(default_inventory),
                'requires_shipping': True,
                'taxable': True,
            }

            variant['sku'] = article_number if article_number else title

            if isinstance(weight_kg, (int, float)) and weight_kg is not None and weight_kg > 0:
                variant['weight'] = float(weight_kg)
                variant['weight_unit'] = 'kg'
                try:
                    variant['grams'] = int(round(float(weight_kg) * 1000))
                except Exception:
                    pass

            series_tag = self._extract_series_tag(clean_name)
            tag_items = [t for t in ["Wilo", cat_from_name, "German Quality", series_tag] if t]
            tags_str = ", ".join(dict.fromkeys(tag_items))

            shopify_product = {
                'title': title,
                'body_html': body_html,
                'vendor': 'Wilo',
                'product_type': cat_from_name or "Pumpen",
                'tags': tags_str,
                'status': status,
                'variants': [variant]
            }
            if valid_images:
                shopify_product['images'] = valid_images

            response = requests.post(
                f"{self.base_url}/products.json",
                headers=self.headers,
                json={'product': shopify_product},
                timeout=40
            )

            if response.status_code != 201:
                print(f"ERROR: {response.status_code} - {response.text}")
                return None

            product = response.json()['product']
            pid = product['id']

            self._set_product_metafields(pid, pumpentyp=cat_from_name, weight_kg=weight_kg)

            if not self._pick_first_category_and_apply(pid, cat_from_name):
                if not self._pick_first_category_and_apply(pid, series_tag or clean_name):
                    self._pick_first_category_and_apply(pid, "pump")

            if cat_from_name:
                coll_id, _created = self._ensure_collection(cat_from_name, first_image_src=first_image_src)
                if coll_id:
                    self._add_product_to_collection(pid, coll_id)

            return product

        except Exception as e:
            print(f"ERROR creating product: {e}")
            import traceback
            traceback.print_exc()
            return None


# ----------------------------- GUI -----------------------------

class ShopifyConfig(ttk.LabelFrame):
    def __init__(self, parent, settings, scraper_controller=None):
        super().__init__(parent, text="Shopify Integration", padding="10")
        self.settings = settings
        self.scraper_controller = scraper_controller
        self.is_connected = False
        self.shopify_client = None
        
        self._create_widgets()
        
        if getattr(settings, 'shopify_shop_url', None) and getattr(settings, 'shopify_access_token', None):
            try:
                self.shopify_client = ShopifyClient(
                    settings.shopify_shop_url,
                    settings.shopify_access_token
                )
                self.is_connected = True
                self.status_var.set(f"Connected to {settings.shopify_shop_url}")
            except Exception as e:
                print(f"⚠️ Shopify client init failed: {e}")
        
        self.after(1000, self._start_product_monitor)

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

        count_frame = ttk.Frame(upload_frame)
        count_frame.pack(fill='x', pady=5)
        self.product_count_label = ttk.Label(
            count_frame,
            text="Available products: 0",
            font=('Arial', 10, 'bold')
        )
        self.product_count_label.pack(pady=5)
        
        ttk.Button(
            count_frame,
            text="🔄 Refresh",
            command=self._manual_refresh,
            width=10
        ).pack(side='left', padx=5)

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

        self.upload_mode_var = tk.StringVar(value="all")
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

    def _manual_refresh(self):
        try:
            count = self._get_available_product_count()
            self._update_ui(count)
            messagebox.showinfo("Refreshed", f"Found {count} products ready for upload")
        except Exception as e:
            messagebox.showerror("Error", f"Refresh failed: {e}")

    def _start_product_monitor(self):
        def monitor():
            last_count = 0
            while True:
                try:
                    count = self._get_available_product_count()
                    
                    if count != last_count:
                        self.after(0, lambda c=count: self._update_ui(c))
                        last_count = count
                    
                    sleep_time = 0.5 if count > 0 else 2
                    time.sleep(sleep_time)
                except Exception as e:
                    time.sleep(2)
        
        threading.Thread(target=monitor, daemon=True).start()

    def _get_available_product_count(self):
        if not self.scraper_controller:
            return 0
        try:
            products = self.scraper_controller.get_all_products()
            return len(products)
        except Exception:
            return 0

    def _update_ui(self, product_count):
        try:
            if hasattr(self, 'product_count_label'):
                self.product_count_label.config(text=f"Available products: {product_count}")
            
            if product_count > 0 and self.is_connected and self.shopify_client:
                self.upload_button.config(state='normal')
            else:
                self.upload_button.config(state='disabled')
        except Exception as e:
            print(f"⚠️ UI update error: {e}")

    def _toggle_limit_state(self):
        if self.upload_mode_var.get() == "limit":
            self.limit_spin.config(state='normal')
        else:
            self.limit_spin.config(state='disabled')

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

    def upload_scraped_products(self):
        try:
            if not self.scraper_controller:
                messagebox.showerror("Error", "Scraper controller not available")
                return
            
            if not self.shopify_client:
                messagebox.showerror("Error", "Shopify client not configured")
                return
            
            products = self.scraper_controller.get_all_products()
            
            if not products:
                messagebox.showinfo("No Products", "No products to upload")
                return
            
            result = messagebox.askyesno(
                "Confirm Upload",
                f"Upload {len(products)} products to Shopify?\n\n"
                f"This may take several minutes."
            )
            
            if not result:
                return
            
            self.upload_button.config(state='disabled', text="⏳ Uploading...")
            


            def upload_worker():
                try:
                    uploaded_skus = []
                    success_count = 0
                    fail_count = 0
                    
                    for idx, product in enumerate(products, 1):
                        try:
                            self.after(0, lambda i=idx: self.progress_var.set(
                                f"Uploading {i}/{len(products)}..."
                            ))
                            
                            result = self.shopify_client.create_product(product)
                            
                            if result:
                                # ✅ Track by BOTH SKU and article_number
                                sku = product.get('sku') or product.get('article_number')
                                if sku:
                                    uploaded_skus.append(sku)
                                success_count += 1
                            else:
                                fail_count += 1
                            
                            time.sleep(0.5)
                            
                        except Exception as e:
                            print(f"❌ Upload error: {e}")
                            fail_count += 1
                    
                    # ✅ CRITICAL: Mark as uploaded AFTER all uploads complete
                    if uploaded_skus:
                        self.scraper_controller.mark_as_uploaded(uploaded_skus)
                        print(f"✅ Marked {len(uploaded_skus)} products as uploaded in tracker")
                    
                    self.after(0, lambda: self._show_upload_results(
                        success_count, fail_count, len(products)
                    ))
                    
                finally:
                    self.after(0, lambda: self.upload_button.config(
                        state='normal', text="Upload Scraped Products"
                    ))
            threading.Thread(target=upload_worker, daemon=True).start()
            
        except Exception as e:
            messagebox.showerror("Error", f"Upload failed: {e}")
            self.upload_button.config(state='normal', text="Upload Scraped Products")

    def _show_upload_results(self, success: int, failed: int, total: int):
        try:
            messagebox.showinfo(
                "Upload Complete",
                f"✅ Uploaded: {success}/{total}\n"
                f"❌ Failed: {failed}\n\n"
                f"{'Click Resume in Scraper tab to continue' if success > 0 else ''}"
            )
        finally:
            if hasattr(self, "progress_var") and self.progress_var:
                try:
                    self.progress_var.set(f"Uploaded: {success}, Failed: {failed}")
                except Exception:
                    pass

    def export_products(self):
        if not self.scraper_controller:
            messagebox.showwarning("No Products", "Scraper controller not available")
            return
            
        products = self.scraper_controller.get_all_products()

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