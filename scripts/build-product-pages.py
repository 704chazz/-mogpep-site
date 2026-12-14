"""Generate a static page per product (e.g. /ghk-cu/index.html), plus /faq/ and /legal/, from index.html.

Each page reuses the homepage's styles, cart, checkout and age gate, but gets its
own title, description, canonical URL and Product structured data, and ships the
product detail already rendered in the HTML so search engines can read it.

Run from the repo root after changing products, prices or the homepage:
    python scripts/build-product-pages.py
Requires Node.js (used to render the product template exactly as the site does).
"""
import json
import os
import re
import subprocess
import tempfile
from html import escape

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE = "https://mogpep.com/"
# Flat $15 express (free on 2+ vials), dispatched within a business day, 1-3 days transit, Australia only.
SHIPPING = {"@type": "OfferShippingDetails", "shippingRate": {"@type": "MonetaryAmount", "value": 15, "currency": "AUD"}, "shippingDestination": {"@type": "DefinedRegion", "addressCountry": "AU"}, "deliveryTime": {"@type": "ShippingDeliveryTime", "handlingTime": {"@type": "QuantitativeValue", "minValue": 0, "maxValue": 1, "unitCode": "DAY"}, "transitTime": {"@type": "QuantitativeValue", "minValue": 1, "maxValue": 3, "unitCode": "DAY"}}}
# No change-of-mind returns; damaged/wrong items replaced or refunded (see FAQ).
RETURNS = {"@type": "MerchantReturnPolicy", "applicableCountry": "AU", "returnPolicyCategory": "https://schema.org/MerchantReturnNotPermitted"}
src = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()


def grab(pattern, flags=re.S):
    m = re.search(pattern, src, flags)
    if not m:
        raise SystemExit(f"Could not find {pattern!r} in index.html")
    return m.group(0)


# --- Render every product with the site's own template (via Node) -------------
js_parts = [
    grab(r"function fmtPrice\(n\)\{.*?\}\n"),
    grab(r"const PRODUCTS = \[.*?\n\];"),
    grab(r"const STOCK = \{.*?\n\};"),
    grab(r"function getStockHTML\(id\) \{.*?\n\}\n"),
    grab(r"const PRODUCT_IMGS = \{.*?\n  \};"),
    grab(r"const PRODUCT_SLUGS = \{.*?\};"),
    grab(r"function productUrl\(id\) \{.*?\}"),
    grab(r"function openProduct\(id\) \{.*?\n\}\n"),
]
harness = """
const window = { MOGPEP_PAGE: 'x' };
const overlay = { innerHTML: '', classList: { add() {} }, scrollTop: 0 };
const document = { getElementById: () => overlay, body: { style: {} } };
const history = { pushState() {} };
const PDP_H = 'h1';
function routeOpen() {}
let pdpQty = 1;
%s
const out = {};
for (const p of PRODUCTS) { openProduct(p.id); out[p.id] = { html: overlay.innerHTML, product: p, slug: PRODUCT_SLUGS[p.id], img: PRODUCT_IMGS[p.id], stock: (STOCK[p.id] || {}).status || 'in' }; }
process.stdout.write(JSON.stringify(out));
""" % "\n".join(js_parts)
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as tmp:
    tmp.write(harness)
try:
    proc = subprocess.run(["node", tmp.name], capture_output=True, text=True, encoding="utf-8")
finally:
    os.unlink(tmp.name)
if proc.returncode != 0:
    raise SystemExit("Node render failed:\n" + proc.stderr)
rendered = json.loads(proc.stdout)

# --- Strip the homepage-only sections; product pages show the product -----------
start, end = src.index("<!-- HERO -->"), src.index('<div class="disclaimer">')
shell = src[:start] + src[end:]


def cut(html, start_marker, end_marker, placeholder):
    a, b = html.index(start_marker), html.index(end_marker)
    return html[:a] + placeholder + "\n\n" + html[b:]


FAQ_EMPTY = '<div class="faq-overlay" id="faqOverlay"></div>'
LEGAL_EMPTY = '<div class="legal-overlay" id="legalOverlay"></div>'
LEGAL_END = "<script>\n/* Keyboard Enter/Space"
no_faq = lambda h: cut(h, "<!-- FAQ PAGE -->", "<!-- AGE GATE -->", FAQ_EMPTY)
no_legal = lambda h: cut(h, "<!-- LEGAL DISCLAIMER PAGE -->", LEGAL_END, LEGAL_EMPTY)
product_shell = no_legal(no_faq(shell))


def set_meta(html, pattern, value):
    new, n = re.subn(pattern, lambda m: m.group(1) + escape(value, quote=True) + m.group(2), html, count=1)
    if n != 1:
        raise SystemExit(f"meta not found: {pattern}")
    return new


sitemap_urls = [SITE]
for pid, r in rendered.items():
    p, slug = r["product"], r["slug"]
    url = f"{SITE}{slug}/"
    seo = p.get("seoName") or p["name"]
    out = r.get("stock") == "out"
    title = f"Buy {seo} {p['dose']} Australia | Mogpep"
    if p["sub"].lower() not in seo.lower() and len(f"Buy {seo} {p['dose']} Australia | {p['sub']} | Mogpep") <= 60:
        title = f"Buy {seo} {p['dose']} Australia | {p['sub']} | Mogpep"
    desc = (f"{seo} {p['dose']} research peptide, ${p['price']:g} AUD. ≥99% purity, CoA included, "
            + ("currently out of stock. " if out else "express post Australia-wide. ") + "Research use only.")
    img = SITE + (r["img"] or "images/logo.png").lstrip("/")

    page = product_shell
    page = page.replace("<head>", f'<head>\n<base href="/">\n<script>window.MOGPEP_PAGE = {json.dumps(pid)};</script>\n<style>.pdp-overlay.open{{animation:none}}</style>', 1)
    page = re.sub(r"<title>[^<]*</title>", f"<title>{escape(title)}</title>", page, count=1)
    page = set_meta(page, r'(<meta name="description" content=")[^"]*(">)', desc)
    page = set_meta(page, r'(<link rel="canonical" href=")[^"]*(">)', url)
    page = set_meta(page, r'(<meta property="og:url" content=")[^"]*(">)', url)
    page = set_meta(page, r'(<meta property="og:title" content=")[^"]*(">)', title)
    page = set_meta(page, r'(<meta property="og:description" content=")[^"]*(">)', desc)
    page = set_meta(page, r'(<meta property="og:image" content=")[^"]*(">)', img)
    page = set_meta(page, r'(<meta name="twitter:title" content=")[^"]*(">)', title)
    page = set_meta(page, r'(<meta name="twitter:image" content=")[^"]*(">)', img)
    page = set_meta(page, r'(<meta name="twitter:description" content=")[^"]*(">)', desc)
    page = re.sub(r'<meta property="og:type" content="[^"]*">', f'<meta property="og:type" content="product">\n  <meta property="product:price:amount" content="{p["price"]:g}">\n  <meta property="product:price:currency" content="AUD">', page, count=1)

    ld = {"@context": "https://schema.org", "@graph": [
        {"@type": "Product", "@id": url + "#product", "name": f"{seo} {p['dose']}", "sku": pid,
         "description": p["description"], "image": img, "brand": {"@type": "Brand", "name": "Mogpep"},
         "offers": {"@type": "Offer", "url": url, "priceCurrency": "AUD", "price": p["price"],
                    "availability": "https://schema.org/" + ("OutOfStock" if r.get("stock") == "out" else "InStock"),
                    "seller": {"@type": "Organization", "name": "Mogpep Research Solutions", "url": SITE},
                    "shippingDetails": SHIPPING, "hasMerchantReturnPolicy": RETURNS}},
        {"@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Home", "item": SITE},
            {"@type": "ListItem", "position": 2, "name": seo, "item": url}]}]}
    page, n = re.subn(r'<script type="application/ld\+json">.*?</script>',
                      lambda m: '<script type="application/ld+json">\n' + json.dumps(ld, indent=2, ensure_ascii=False) + "\n</script>",
                      page, count=1, flags=re.S)
    if n != 1:
        raise SystemExit("structured data block not found")

    page = page.replace('<div class="pdp-overlay" id="pdpOverlay"></div>',
                        f'<div class="pdp-overlay open" id="pdpOverlay">{r["html"]}</div>', 1)
    page = page.replace("</body>", "<script>document.addEventListener('DOMContentLoaded', function () { document.body.style.overflow = 'hidden'; });</script>\n</body>", 1)

    os.makedirs(os.path.join(ROOT, slug), exist_ok=True)
    with open(os.path.join(ROOT, slug, "index.html"), "w", encoding="utf-8", newline="") as f:
        f.write(page)
    sitemap_urls.append(url)
    print(f"built /{slug}/")

# --- Standalone FAQ and Legal pages (the homepage shows them as overlays) --------
import datetime
import html as _html


def _text(fragment):
    return re.sub(r"\s+", " ", _html.unescape(re.sub(r"<[^>]+>", " ", fragment))).strip()


faq_block = src[src.index("<!-- FAQ PAGE -->"):src.index("<!-- AGE GATE -->")]
faq_items = re.findall(r'<p class="faq-q">(.*?)</p>.*?<div class="faq-a">(.*?)</div>\s*</div>', faq_block, re.S)
if len(faq_items) < 5:
    raise SystemExit("FAQ questions not found")
faq_ld = {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
    {"@type": "Question", "name": _text(q), "acceptedAnswer": {"@type": "Answer", "text": _text(a_)}} for q, a_ in faq_items]}

STATIC_PAGES = [
    {"key": "faq", "overlay": "faq-overlay", "heading": "faq-hero-title",
     "title": "Shipping, Payment & Product FAQ | Mogpep Research Peptides Australia",
     "desc": "Answers on delivery times by state, shipping costs, payment, returns, storage and testing for Mogpep research peptides. Australia-wide express post.",
     "ld": faq_ld},
    {"key": "legal", "overlay": "legal-overlay", "heading": "legal-hero-title",
     "title": "Legal Disclaimer | Mogpep Research Solutions",
     "desc": "Mogpep legal disclaimer: research use only, TGA and regulatory position, purchaser eligibility, liability and Australian jurisdiction.",
     "ld": {"@context": "https://schema.org", "@type": "WebPage", "name": "Legal Disclaimer", "url": SITE + "legal/"}},
]
for sp in STATIC_PAGES:
    url = f"{SITE}{sp['key']}/"
    page = (no_legal(shell) if sp["key"] == "faq" else no_faq(shell))
    page = page.replace("<head>", f'<head>\n<base href="/">\n<script>window.MOGPEP_PAGE = {json.dumps(sp["key"])};</script>', 1)
    page = set_meta(page, r'(<meta name="twitter:description" content=")[^"]*(">)', sp["desc"])
    page = re.sub(r"<title>[^<]*</title>", f"<title>{escape(sp['title'])}</title>", page, count=1)
    page = set_meta(page, r'(<meta name="description" content=")[^"]*(">)', sp["desc"])
    page = set_meta(page, r'(<link rel="canonical" href=")[^"]*(">)', url)
    page = set_meta(page, r'(<meta property="og:url" content=")[^"]*(">)', url)
    page = set_meta(page, r'(<meta property="og:title" content=")[^"]*(">)', sp["title"])
    page = set_meta(page, r'(<meta property="og:description" content=")[^"]*(">)', sp["desc"])
    page = set_meta(page, r'(<meta name="twitter:title" content=")[^"]*(">)', sp["title"])
    page, n = re.subn(r'<script type="application/ld\+json">.*?</script>',
                      lambda m: '<script type="application/ld+json">\n' + json.dumps(sp["ld"], indent=2, ensure_ascii=False) + "\n</script>",
                      page, count=1, flags=re.S)
    cls = f'class="{sp["overlay"]}"'
    if n != 1 or page.count(cls) != 1:
        raise SystemExit(f"could not build /{sp['key']}/")
    page = page.replace(cls, f'class="{sp["overlay"]} open"', 1)
    page, n = re.subn(rf'<h2 class="{sp["heading"]}"(.*?)</h2>', rf'<h1 class="{sp["heading"]}"\1</h1>', page, count=1, flags=re.S)
    if n != 1:
        raise SystemExit(f"heading not found for /{sp['key']}/")
    page = page.replace("</body>", "<script>document.addEventListener('DOMContentLoaded', function () { document.body.style.overflow = 'hidden'; });</script>\n</body>", 1)
    os.makedirs(os.path.join(ROOT, sp["key"]), exist_ok=True)
    with open(os.path.join(ROOT, sp["key"], "index.html"), "w", encoding="utf-8", newline="") as f:
        f.write(page)
    sitemap_urls.append(url)
    print(f"built /{sp['key']}/")

TODAY = datetime.date.today().isoformat()
with open(os.path.join(ROOT, "sitemap.xml"), "w", encoding="utf-8", newline="\n") as f:
    f.write('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n')
    for u in sitemap_urls:
        f.write(f"  <url>\n    <loc>{u}</loc>\n    <lastmod>{TODAY}</lastmod>\n    <changefreq>weekly</changefreq>\n    <priority>{'1.0' if u == SITE else '0.8'}</priority>\n  </url>\n")
    f.write("</urlset>\n")
print(f"sitemap.xml: {len(sitemap_urls)} URLs")
