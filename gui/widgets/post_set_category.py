# gui/widgets/post_set_category.py
import argparse
import time
import requests
from typing import Iterable, Dict, Any, Optional

API_VERSION = "2024-10"

class AdminAPI:
    def __init__(self, shop: str, token: str):
        if not shop.startswith("http"):
            shop = f"https://{shop}"
        self.base_rest = f"{shop}/admin/api/{API_VERSION}"
        self.base_graph = f"{shop}/admin/api/{API_VERSION}/graphql.json"
        self.headers = {
            "X-Shopify-Access-Token": token,
            "Content-Type": "application/json",
        }

    # ---------- REST product iterator (by product_type) ----------
    def iter_products_by_product_type(self, product_type: str, limit: int = 500) -> Iterable[Dict[str, Any]]:
        """
        Uses REST because it's simple and robust:
        GET /products.json?product_type=...&limit=250&since_id=...
        """
        fetched = 0
        since_id = 0
        while fetched < limit:
            params = {
                "limit": 250,
                "since_id": since_id,
                "product_type": product_type,
                "fields": "id,title,product_type,handle"
            }
            r = requests.get(f"{self.base_rest}/products.json", headers=self.headers, params=params, timeout=30)
            if r.status_code != 200:
                print("REST /products.json error:", r.status_code, r.text)
                return
            items = (r.json() or {}).get("products") or []
            if not items:
                return
            for p in items:
                yield p
                fetched += 1
                since_id = p["id"]
                if fetched >= limit:
                    return

    # ---------- GraphQL helpers ----------
    def _graphql(self, query: str, variables: Optional[Dict[str, Any]] = None) -> Optional[requests.Response]:
        try:
            resp = requests.post(self.base_graph, headers=self.headers, json={"query": query, "variables": variables or {}}, timeout=30)
            return resp
        except Exception as e:
            print("GraphQL request failed:", e)
            return None

    def get_first_taxonomy_id(self, search: str) -> Optional[Dict[str, str]]:
        q = """
        query($q:String!){
          productTaxonomyNodes(first: 1, query: $q) {
            edges { node { id fullName } }
          }
        }
        """
        resp = self._graphql(q, {"q": (search or "").strip() or "pump"})
        if not resp:
            return None
        if resp.status_code != 200:
            print("Taxonomy search HTTP error:", resp.status_code, resp.text)
            return None
        payload = resp.json()
        if "errors" in payload:
            print("Taxonomy search GraphQL errors:", payload["errors"])
            return None
        edges = (((payload.get("data") or {}).get("productTaxonomyNodes") or {}).get("edges")) or []
        if not edges:
            return None
        node = edges[0]["node"]
        return {"id": node["id"], "fullName": node["fullName"]}

    def apply_category(self, product_id: int, tax_id: str) -> bool:
        gid = f"gid://shopify/Product/{product_id}"
        m = """
        mutation setCat($id: ID!, $tax: ID!) {
          productUpdate(input: {
            id: $id,
            productCategory: { productTaxonomyNodeId: $tax },
            standardProductType: { productTaxonomyNodeId: $tax }
          }) {
            product {
              id
              productCategory { productTaxonomyNode { id fullName } }
              standardProductType { productTaxonomyNode { id fullName } }
            }
            userErrors { field message }
          }
        }
        """
        resp = self._graphql(m, {"id": gid, "tax": tax_id})
        if resp and resp.status_code == 200:
            payload = resp.json()
            if "errors" in payload:
                print("productUpdate GraphQL errors:", payload["errors"])
            errs = (((payload.get("data") or {}).get("productUpdate") or {}).get("userErrors")) or []
            if not errs:
                return True
            print("productUpdate userErrors:", errs)
        else:
            print("productUpdate HTTP error:", getattr(resp, "status_code", None), getattr(resp, "text", ""))

        # REST fallback (best-effort; some versions ignore this field name)
        try:
            r2 = requests.put(
                f"{self.base_rest}/products/{product_id}.json",
                headers=self.headers,
                json={
                    "product": {
                        "id": product_id,
                        "standard_product_type": {"product_taxonomy_node_id": tax_id}
                    }
                },
                timeout=30
            )
            if r2.status_code in (200, 201):
                print("Category set via REST fallback.")
                return True
            print("REST fallback failed:", r2.status_code, r2.text)
        except Exception as e:
            print("REST fallback error:", e)
        return False


def main():
    ap = argparse.ArgumentParser(description="Apply first suggested product category to products with a given product_type.")
    ap.add_argument("--shop", required=True, help="yourshop.myshopify.com")
    ap.add_argument("--token", required=True, help="Admin API access token")
    ap.add_argument("--pumpentyp", required=True, help="Product type to filter, e.g. 'Wasserversorgungspumpe'")
    ap.add_argument("--limit", type=int, default=2000)
    ap.add_argument("--sleep", type=float, default=0.4, help="Sleep between updates (seconds)")
    ap.add_argument("--product-id", type=int, default=None, help="If provided, only update this product id")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    api = AdminAPI(args.shop, args.token)

    if args.product_id:
        products = [{"id": args.product_id, "title": f"Product {args.product_id}", "product_type": args.pumpentyp}]
        print(f"Updating single product_id={args.product_id}")
    else:
        print(f"Scanning products with product_type='{args.pumpentyp}' ...")
        products = api.iter_products_by_product_type(args.pumpentyp, limit=args.limit)

    updated = 0
    for p in products:
        pid = p["id"]
        title = p.get("title", "")
        # Use the product_type first; if not found we’ll try a generic “pump”
        search = p.get("product_type") or args.pumpentyp or "pump"
        tax = api.get_first_taxonomy_id(search) or api.get_first_taxonomy_id("pump")
        if not tax:
            print(f"- {pid}: no taxonomy suggestion for '{search}'")
            continue

        print(f"- {pid} '{title}': applying '{tax['fullName']}' ({tax['id']})")
        if args.dry_run:
            updated += 1
            continue

        if api.apply_category(pid, tax["id"]):
            updated += 1
        time.sleep(args.sleep)

    print(f"Done. Updated {updated} product(s).")


if __name__ == "__main__":
    main()
