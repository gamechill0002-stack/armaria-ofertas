"""Robot de ofertas ARMARIA.

Recorre las tiendas de moda de Perú, guarda las prendas de mujer con descuento real
(precio antes > precio ahora) y publica ofertas.json. Lo ejecuta GitHub Actions cada 2 días.
Solo lee páginas públicas de catálogo, a ritmo pausado.
"""
import json, re, time, unicodedata, datetime, sys
import requests

UA = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36',
      'Accept-Language': 'es-PE,es;q=0.9'}
S = requests.Session(); S.headers.update(UA)
MIN_OFF = 30
PAUSE = 1.2
NEXT = re.compile(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', re.S)

STORES = [
    {'id': 'falabella', 'name': 'Saga Falabella', 'mono': 'F'},
    {'id': 'ripley', 'name': 'Ripley', 'mono': 'R'},
    {'id': 'oechsle', 'name': 'Oechsle', 'mono': 'O'},
    {'id': 'hm', 'name': 'H&M', 'mono': 'H'},
    {'id': 'zara', 'name': 'Zara', 'mono': 'Z'},
]


def get(url, **kw):
    time.sleep(PAUSE)
    r = S.get(url, timeout=40, **kw)
    r.raise_for_status()
    return r


def item(store, iid, brand, name, price, before, img, url):
    try:
        price, before = float(price), float(before)
    except (TypeError, ValueError):
        return None
    if not (price > 0 and before > price) or not img or not url:
        return None
    off = round((1 - price / before) * 100)
    if off < MIN_OFF:
        return None
    return {'id': iid, 'store': store, 'brand': (brand or '').strip().title() if brand and brand.isupper() else (brand or '').strip(),
            'name': name.strip(), 'price': round(price, 2), 'before': round(before, 2), 'off': off, 'img': img, 'url': url}


# ── Saga Falabella (incluye Sybilla, Mango, Basement, Doo Australia, University Club, etc.) ──
FALA_BRANDS = ['sybilla', 'mango', 'basement', 'university club', 'mossimo', 'denimlab', 'stefano cocci',
               'doo australia', 'american abbey', 'newport', 'elle']
FALA_CATS = [('cat4100462', 'Moda-Mujer')]


def falabella():
    out = []
    num = lambda x: str(x).replace(',', '')
    for cid, cname in FALA_CATS:
        for b in FALA_BRANDS:
            for pg in range(1, 5):
                url = f'https://www.falabella.com.pe/falabella-pe/category/{cid}/{cname}'
                m = NEXT.search(get(url, params={'f.product.brandName': b, 'page': pg}).text)
                rs = json.loads(m.group(1))['props']['pageProps'].get('results') or [] if m else []
                for r in rs:
                    pr = r.get('prices') or []
                    now = next((x for x in pr if not x.get('crossed')), None)
                    was = next((x for x in pr if x.get('crossed')), None)
                    if now and was:
                        it = item('falabella', 'fa' + str(r.get('skuId')), r.get('brand'), r.get('displayName', ''),
                                  num(now['price'][0]), num(was['price'][0]), (r.get('mediaUrls') or [None])[0], r.get('url'))
                        if it: out.append(it)
                if len(rs) < 40: break
    return out


# ── Tiendas VTEX (API pública de catálogo) ──
def vtex(store, base, cats, pages=20):
    out = []
    for cat in cats:
        for f in range(0, pages * 50, 50):
            j = get(f'{base}/api/catalog_system/pub/products/search',
                    params={'fq': cat, 'O': 'OrderByBestDiscountDESC', '_from': f, '_to': f + 49}).json()
            if not j: break
            got = 0
            for p in j:
                it0 = (p.get('items') or [{}])[0]
                of = ((it0.get('sellers') or [{}])[0]).get('commertialOffer') or {}
                if not of.get('AvailableQuantity'): continue
                it = item(store, store[:2] + str(p['productId']), p.get('brand'), p.get('productName', ''), of.get('Price'), of.get('ListPrice'),
                          ((it0.get('images') or [{}])[0]).get('imageUrl'), f"{base}/{p.get('linkText')}/p")
                if it: out.append(it); got += 1
            if not got: break
    return out


def oechsle():
    return vtex('oechsle', 'https://www.oechsle.pe', ['C:/504/505/', 'C:/374/377/', 'C:/301/302/'])


def hm():
    return vtex('hm', 'https://pe.hm.com', ['C:/551401/'])


# ── Zara (precios especiales mujer) ──
def zara():
    out = []
    tree = get('https://www.zara.com/pe/es/categories', params={'ajax': 'true'}).json()
    ids = []
    def walk(c, path):
        p = path + '/' + (c.get('name') or '')
        if p.startswith('/MUJER') and re.search(r'SPECIAL PRICES|REBAJAS', c.get('name') or '', re.I): ids.append(c['id'])
        for x in c.get('subcategories') or []: walk(x, p)
    for c in tree.get('categories') or []: walk(c, '')
    seen = set()
    for cid in ids:
        j = get(f'https://www.zara.com/pe/es/category/{cid}/products', params={'ajax': 'true'}).json()
        for g in j.get('productGroups') or []:
            for e in g.get('elements') or []:
                for c in e.get('commercialComponents') or []:
                    col = ((c.get('detail') or {}).get('colors') or [None])[0]
                    if not col or not col.get('oldPrice') or c['id'] in seen: continue
                    seen.add(c['id'])
                    img = next((m['url'].split('?')[0] + '?w=600' for m in col.get('xmedia') or [] if m.get('type') == 'image'), None)
                    seo = c.get('seo') or {}
                    it = item('zara', 'za' + str(c['id']), 'Zara', c['name'].capitalize(), col['price'] / 100, col['oldPrice'] / 100, img,
                              f"https://www.zara.com/pe/es/{seo.get('keyword')}-p{seo.get('seoProductId')}.html")
                    if it: out.append(it)
    return out


# ── Ripley ──
def ripley():
    out = []
    slug = lambda s: re.sub(r'[^a-z0-9]+', '-', unicodedata.normalize('NFD', s.lower()).encode('ascii', 'ignore').decode()).strip('-')
    def find(o, d=0):
        if d > 7 or not isinstance(o, (dict, list)): return None
        if isinstance(o, list) and len(o) > 5 and isinstance(o[0], dict) and 'sku' in o[0] and 'brand' in o[0]: return o
        for v in (o.values() if isinstance(o, dict) else o):
            r = find(v, d + 1)
            if r: return r
    for path, maxp in [('/mujer/ropa-mujer/ver-todo', 10), ('/calzado/zapatos-mujer/ver-todo', 4), ('/mujer/carteras-y-accesorios/carteras', 3)]:
        for pg in range(1, maxp + 1):
            m = NEXT.search(get('https://simple.ripley.com.pe' + path, params={'page': pg}).text)
            arr = find(json.loads(m.group(1))['props']['pageProps']) if m else None
            if not arr: break
            for a in arr:
                if a.get('inStock') is False: continue
                pr = a.get('price') or {}
                it = item('ripley', 'ri' + str(a.get('parentProductID')), a.get('brand'), a.get('name', ''), (pr.get('sale') or {}).get('value_number'),
                          (pr.get('master') or {}).get('value_number'), a.get('primaryImage'), f"https://simple.ripley.com.pe/{slug(a.get('name', ''))}-{a.get('parentProductID')}")
                if it: out.append(it)
    return out


# ── Categoría de la prenda (para los filtros de la app) ──
CATS = [
    ('bag', r'cartera|bolso|mochila|bandolera|clutch|billetera'),
    ('shoes', r'zapat|sandalia|bot[ií]n|bota|mocas|ballerina|baler|tac[oó]n|stiletto|loafer|mule|sneaker|chancla|alpargata'),
    ('onepiece', r'vestido|enterizo|mono |jumpsuit|jardinero'),
    ('outer', r'casaca|abrigo|blazer|chaqueta|cazadora|parka|saco|chaleco|trench|kimono|cardig|sobrecamisa|gabardina'),
    ('bottom', r'pantal|jean|falda|short|bermuda|legging|jogger|culotte|palazzo|capri|skort'),
    ('top', r'blusa|polo|top|camis|polera|chompa|su[eé]ter|sweater|body|crop|bividi|jersey|sudadera|cardigan|tank'),
]
SKIP = r'lactancia|maternidad|\bmama\b|ni[ñn]a|ni[ñn]o|beb[eé]|hombre|var[oó]n|caballero|kids|brasier|sost[eé]n|calz[oó]n|panty|tanga|pijama|media|bikini|ba[ñn]o|lencer'


def categorize(it):
    n = it['name'].lower()
    if re.search(SKIP, n): return None
    for c, rx in CATS:
        if re.search(rx, n): return c
    return None


def balance(items, n):
    """Toma las de mayor descuento pero alternando marcas, para que no domine una sola."""
    by = {}
    for i in sorted(items, key=lambda i: (-i['off'], i['price'])):
        by.setdefault(i['brand'].lower(), []).append(i)
    out, lists = [], list(by.values())
    while len(out) < n and any(lists):
        for l in lists:
            if l and len(out) < n: out.append(l.pop(0))
    return out


def main():
    allit, report = [], {}
    for fn in (falabella, ripley, oechsle, hm, zara):
        try:
            got = fn()
            report[fn.__name__] = len(got)
            allit += got
        except Exception as e:  # una tienda caída no detiene a las demás
            report[fn.__name__] = f'error: {e.__class__.__name__}: {str(e)[:120]}'
    # Si una tienda falla hoy, conservamos sus ofertas de la última vez (máx. 6 días).
    try:
        prev = json.load(open('ofertas.json'))
        age = (datetime.datetime.now(datetime.timezone.utc) - datetime.datetime.fromisoformat(prev['updated'])).days
        if age <= 6:
            for name in report:
                if not isinstance(report[name], int) or report[name] == 0:
                    old = [i for i in prev['items'] if i['store'] == name]
                    allit += old
                    report[name] = f"{report[name]} (se mantienen {len(old)} anteriores)"
    except Exception:
        pass
    seen, items = set(), []
    for it in allit:
        c = it.get('cat') or categorize(it)
        if not c or it['id'] in seen: continue
        seen.add(it['id']); it['cat'] = c; items.append(it)
    # Equilibrio: como máximo 150 por tienda, las de mayor descuento.
    final = []
    for st in STORES:
        final += balance([i for i in items if i['store'] == st['id']], 150)
    stores = [s for s in STORES if any(i['store'] == s['id'] for i in final)]
    now = datetime.datetime.now(datetime.timezone.utc)
    data = {'updated': now.isoformat(timespec='seconds'), 'stores': stores, 'items': final, 'report': report}
    if len(final) < 30:
        print('Muy pocas ofertas, no se publica:', report); sys.exit(1)
    json.dump(data, open('ofertas.json', 'w'), ensure_ascii=False, separators=(',', ':'))
    print(json.dumps(report), len(final))


if __name__ == '__main__':
    main()
