"""Fixture site generator.

One baseline catalog page (the layout the scraper was written for) plus 12
"breakage" scenarios that mimic real front-end changes: renamed classes,
hashed CSS-module classes, cards turned into a table, prices split across
spans, decoy elements, a full redesign, and so on.

Every scenario renders the *same* products, so the expected records are known
exactly. That ground truth is used only by the benchmark to grade results;
the healing loop never sees it (it only sees the data contract).

Run `python -m bench.sites` to regenerate fixtures/*.html.
"""
from __future__ import annotations

import html as h
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

PRODUCTS = [
    {"name": "Café Tarrazú 500 g", "price": 4250.0, "rating": 4.8, "url": "/p/cafe-tarrazu-500", "in_stock": True},
    {"name": "Salsa Lizano 700 ml", "price": 2190.0, "rating": 4.9, "url": "/p/salsa-lizano-700", "in_stock": True},
    {"name": "Natilla Dos Pinos 400 g", "price": 1350.0, "rating": 4.3, "url": "/p/natilla-400", "in_stock": False},
    {"name": "Tortillas de maíz (10 u)", "price": 990.0, "rating": 4.1, "url": "/p/tortillas-maiz-10", "in_stock": True},
    {"name": "Arroz Tío Pelón 2 kg", "price": 2875.0, "rating": 4.6, "url": "/p/arroz-2kg", "in_stock": True},
    {"name": "Frijoles negros 800 g", "price": 1640.0, "rating": 4.2, "url": "/p/frijoles-negros-800", "in_stock": False},
    {"name": "Chocolate Gallito 100 g", "price": 1150.0, "rating": 4.7, "url": "/p/chocolate-gallito", "in_stock": True},
    {"name": "Agua de coco 1 L", "price": 1990.0, "rating": 3.9, "url": "/p/agua-coco-1l", "in_stock": True},
]


def colones(value: float) -> str:
    """₡4250.0 -> '₡4 250' (thin-space thousands, as many CR stores print it)."""
    return "₡" + f"{int(value):,}".replace(",", " ")


def e(text: str) -> str:
    return h.escape(text, quote=True)


def page(body: str, title: str = "Pulpería Online · Catálogo") -> str:
    """Wrap a product listing in realistic page chrome (nav, scripts, banners, footer)."""
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>{e(title)}</title>
  <link rel="stylesheet" href="/static/app.css">
  <script>window.__STATE__ = {{"session": "anon", "ab": ["grid-v2"]}};</script>
  <script src="/static/analytics.js" async></script>
</head>
<body>
  <header class="site-header">
    <a class="logo" href="/">Pulpería Online</a>
    <nav><a href="/ofertas">Ofertas</a><a href="/despensa">Despensa</a><a href="/bebidas">Bebidas</a></nav>
    <form class="search"><input name="q" placeholder="Buscar productos"></form>
  </header>
  <div class="promo-banner">Envío gratis en compras mayores a ₡15 000</div>
  <main>
{body}
  </main>
  <footer><p>© 2026 Pulpería Online · Alajuela, Costa Rica</p></footer>
  <script>document.querySelectorAll('img').forEach(i => i.loading = 'lazy');</script>
</body>
</html>
"""


def stock_label(p: dict) -> str:
    return "En stock" if p["in_stock"] else "Agotado"


# ---------------------------------------------------------------- baseline

def v1() -> str:
    cards = []
    for p in PRODUCTS:
        stock_cls = "in" if p["in_stock"] else "out"
        cards.append(f"""    <div class="product-card">
      <img src="/img{e(p['url'])}.jpg" alt="">
      <h2 class="product-title"><a href="{e(p['url'])}">{e(p['name'])}</a></h2>
      <span class="price">{colones(p['price'])}</span>
      <span class="rating">{p['rating']}</span>
      <span class="stock {stock_cls}">{stock_label(p)}</span>
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


# ---------------------------------------------------------------- scenarios

def class_rename() -> str:
    """Design-system migration renamed every class."""
    return (v1().replace("product-card", "item-tile").replace("product-title", "item-name")
            .replace('class="price"', 'class="item-price"').replace('class="rating"', 'class="item-score"')
            .replace('class="stock in"', 'class="availability available"')
            .replace('class="stock out"', 'class="availability sold-out"'))


def wrapper_added() -> str:
    """Fields moved into a new body wrapper and the title tag changed h2 -> h3."""
    cards = []
    for p in PRODUCTS:
        stock_cls = "in" if p["in_stock"] else "out"
        cards.append(f"""    <div class="product-card">
      <figure><img src="/img{e(p['url'])}.jpg" alt=""></figure>
      <div class="card-body">
        <h3 class="product-title"><a href="{e(p['url'])}">{e(p['name'])}</a></h3>
        <div class="meta"><span class="price">{colones(p['price'])}</span><span class="rating">{p['rating']}</span></div>
        <span class="stock {stock_cls}">{stock_label(p)}</span>
      </div>
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


def hashed_classes() -> str:
    """CSS modules: every class becomes a build hash; only structure is stable."""
    cards = []
    for p in PRODUCTS:
        stock = '<span class="Badge_ok__x81Qz">En stock</span>' if p["in_stock"] else '<span class="Badge_warn__p0Lr2">Agotado</span>'
        cards.append(f"""    <article class="Card_root__3kXa9">
      <img class="Card_img__Zq1" src="/img{e(p['url'])}.jpg" alt="">
      <a class="Card_link__aP9e2" href="{e(p['url'])}"><h2 class="Card_title__f7Hk2">{e(p['name'])}</h2></a>
      <p class="Card_price__9dLm1">{colones(p['price'])}</p>
      <div class="Stars_root__T4c" aria-label="{p['rating']} de 5 estrellas"><i></i><i></i><i></i><i></i><i></i></div>
      {stock}
    </article>""")
    return page('    <div class="Grid_root__k2LmQ">\n' + "\n".join(cards) + "\n    </div>")


def cards_to_table() -> str:
    """Listing rebuilt as a comparison table."""
    rows = []
    for p in PRODUCTS:
        rows.append(f"""        <tr class="row">
          <td class="c-name"><a href="{e(p['url'])}">{e(p['name'])}</a></td>
          <td class="c-price">{colones(p['price'])}</td>
          <td class="c-rating">{p['rating']}</td>
          <td class="c-stock">{"✔ disponible" if p["in_stock"] else "✖ agotado"}{'<b class="ok"></b>' if p["in_stock"] else ""}</td>
        </tr>""")
    return page("""    <table class="catalog">
      <thead><tr><th>Producto</th><th>Precio</th><th>Calificación</th><th>Stock</th></tr></thead>
      <tbody>
""" + "\n".join(rows) + """
      </tbody>
    </table>""")


def price_split() -> str:
    """Price split into currency, amount and a decoy struck-through 'before' price."""
    cards = []
    for p in PRODUCTS:
        stock_cls = "in" if p["in_stock"] else "out"
        before = colones(p["price"] * 1.15)
        cards.append(f"""    <div class="product-card">
      <h2 class="product-title"><a href="{e(p['url'])}">{e(p['name'])}</a></h2>
      <div class="pricing">
        <span class="price old"><s>{before}</s></span>
        <span class="price now"><span class="currency">₡</span><span class="amount">{colones(p['price'])[1:]}</span></span>
      </div>
      <span class="rating">{p['rating']}</span>
      <span class="stock {stock_cls}">{stock_label(p)}</span>
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


def link_to_data_attr() -> str:
    """Title is no longer a link; the URL lives in a data attribute on the card."""
    cards = []
    for p in PRODUCTS:
        stock_cls = "in" if p["in_stock"] else "out"
        cards.append(f"""    <div class="product-card" data-href="{e(p['url'])}" role="link" tabindex="0">
      <h2 class="product-title">{e(p['name'])}</h2>
      <span class="price">{colones(p['price'])}</span>
      <span class="rating">{p['rating']}</span>
      <span class="stock {stock_cls}">{stock_label(p)}</span>
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


def test_ids_only() -> str:
    """Utility-CSS rewrite: semantic classes gone, only data-testid attributes remain."""
    cards = []
    for p in PRODUCTS:
        stock = "in-stock" if p["in_stock"] else "out-of-stock"
        cards.append(f"""    <div class="flex flex-col gap-2 rounded-xl p-4 shadow" data-testid="product">
      <a class="text-lg font-semibold hover:underline" data-testid="product-link" href="{e(p['url'])}">{e(p['name'])}</a>
      <div class="flex items-center justify-between">
        <span class="text-xl font-bold" data-testid="product-price">{colones(p['price'])}</span>
        <span class="text-sm text-amber-500" data-testid="product-rating">★ {p['rating']}</span>
      </div>
      <span class="text-xs" data-testid="{stock}">{stock_label(p)}</span>
    </div>""")
    return page('    <div class="grid grid-cols-4 gap-6">\n' + "\n".join(cards) + "\n    </div>")


def rating_to_aria() -> str:
    """Numeric rating replaced by star icons; the value only survives in aria-label."""
    out = v1()
    for p in PRODUCTS:
        out = out.replace(f'<span class="rating">{p["rating"]}</span>',
                          f'<span class="rating" aria-label="Calificación: {p["rating"]} de 5"><i class="star"></i><i class="star"></i><i class="star"></i><i class="star"></i><i class="star half"></i></span>')
    return out


def sponsored_decoys() -> str:
    """Sponsored ad cards with the same class are injected between real products."""
    cards = []
    for i, p in enumerate(PRODUCTS):
        stock_cls = "in" if p["in_stock"] else "out"
        cards.append(f"""    <div class="product-card">
      <h2 class="product-title"><a href="{e(p['url'])}">{e(p['name'])}</a></h2>
      <span class="price">{colones(p['price'])}</span>
      <span class="rating">{p['rating']}</span>
      <span class="stock {stock_cls}">{stock_label(p)}</span>
    </div>""")
        if i in (1, 4, 6):
            cards.append("""    <div class="product-card sponsored">
      <span class="ad-label">Patrocinado</span>
      <h2 class="product-title"><a href="/ads/click?id=77">¡Recargá tu celular y ganá!</a></h2>
      <span class="cta">Ver promoción</span>
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


def stock_as_button() -> str:
    """Stock badge removed; availability is now expressed by an enabled/disabled button."""
    cards = []
    for p in PRODUCTS:
        btn = ('<button class="add-to-cart">Agregar al carrito</button>' if p["in_stock"]
               else '<button class="add-to-cart" disabled>Agotado</button>')
        cards.append(f"""    <div class="product-card">
      <h2 class="product-title"><a href="{e(p['url'])}">{e(p['name'])}</a></h2>
      <span class="price">{colones(p['price'])}</span>
      <span class="rating">{p['rating']}</span>
      {btn}
    </div>""")
    return page('    <section class="product-grid">\n' + "\n".join(cards) + "\n    </section>")


def list_markup() -> str:
    """Grid of divs replaced by a semantic <ul>/<li> list with definition-list fields."""
    items = []
    for p in PRODUCTS:
        items.append(f"""      <li class="catalog-item">
        <a class="catalog-item__link" href="{e(p['url'])}">{e(p['name'])}</a>
        <dl>
          <dt>Precio</dt><dd class="catalog-item__price">{colones(p['price'])}</dd>
          <dt>Calificación</dt><dd class="catalog-item__rating">{p['rating']} / 5</dd>
          <dt>Disponibilidad</dt><dd class="catalog-item__stock" data-available="{str(p['in_stock']).lower()}">{stock_label(p)}</dd>
        </dl>
      </li>""")
    return page('    <ul class="catalog-list">\n' + "\n".join(items) + "\n    </ul>")


def full_redesign() -> str:
    """Complete redesign: new nesting, new names, JSON-LD block, rating as percent bar."""
    items = []
    for p in PRODUCTS:
        width = round(p["rating"] / 5 * 100)
        items.append(f"""      <div class="shelf__slot">
        <div class="tile">
          <div class="tile__media"><img src="/img{e(p['url'])}.jpg" alt="{e(p['name'])}"></div>
          <div class="tile__info">
            <p class="tile__brandline"><a class="tile__anchor" href="{e(p['url'])}"><span class="tile__label">{e(p['name'])}</span></a></p>
            <div class="tile__score"><div class="bar" style="width:{width}%"></div><small class="tile__score-num">{p['rating']}</small></div>
            <div class="tile__cost"><ins class="tile__amount">{colones(p['price'])}</ins><span class="tile__tax">IVA incluido</span></div>
            <div class="tile__flags">{'<em class="flag flag--avail">Disponible</em>' if p['in_stock'] else '<em class="flag flag--none">Sin existencias</em>'}</div>
          </div>
        </div>
      </div>""")
    return page('    <div class="shelf">\n' + "\n".join(items) + "\n    </div>")


@dataclass(frozen=True)
class Scenario:
    key: str
    render: Callable[[], str]
    difficulty: str  # easy | medium | hard
    summary: str


SCENARIOS = [
    Scenario("class_rename", class_rename, "easy", "Every class renamed by a design-system migration"),
    Scenario("wrapper_added", wrapper_added, "easy", "New wrapper divs and title tag changed h2 → h3"),
    Scenario("rating_to_aria", rating_to_aria, "medium", "Rating number replaced by stars; value only in aria-label"),
    Scenario("link_to_data_attr", link_to_data_attr, "medium", "Title link removed; URL moved to a data-href on the card"),
    Scenario("price_split", price_split, "medium", "Price split into spans plus a decoy struck-through old price"),
    Scenario("stock_as_button", stock_as_button, "medium", "Stock badge replaced by an enabled/disabled cart button"),
    Scenario("sponsored_decoys", sponsored_decoys, "medium", "Sponsored ad cards with the same class injected in the list"),
    Scenario("test_ids_only", test_ids_only, "medium", "Utility-CSS rewrite; only data-testid attributes are stable"),
    Scenario("cards_to_table", cards_to_table, "hard", "Card grid rebuilt as a table"),
    Scenario("list_markup", list_markup, "hard", "Semantic <ul>/<dl> markup with new BEM names"),
    Scenario("hashed_classes", hashed_classes, "hard", "CSS-module hashed classes; rating only in aria-label"),
    Scenario("full_redesign", full_redesign, "hard", "Full redesign: new nesting, names and rating widget"),
]


_UTILITY_DRIFT = {
    "text-xl": "text-2xl", "text-lg": "text-base", "font-bold": "font-extrabold",
    "font-semibold": "font-medium", "rounded-xl": "rounded-2xl", "p-4": "p-5", "text-sm": "text-xs",
    "text-amber-500": "text-yellow-500", "gap-2": "gap-3",
}


def next_deploy(html: str) -> str:
    """The same page one deploy later: same content and structure, but build
    hashes are regenerated and utility classes drift, as happens on every
    release. A good repair keeps working; a brittle one breaks again."""
    import hashlib
    import re

    def rehash(m: "re.Match[str]") -> str:
        return "__" + hashlib.sha1(m.group(1).encode()).hexdigest()[:5]

    # Build hashes mix letters and digits (Card_title__f7Hk2); BEM names (tile__amount) do not.
    out = re.sub(r"__(?=[A-Za-z]*\d)(?=\d*[A-Za-z])([A-Za-z0-9]{3,6})\b", rehash, html)

    def drift(m: "re.Match[str]") -> str:
        return 'class="' + " ".join(_UTILITY_DRIFT.get(c, c) for c in m.group(1).split()) + '"'

    return re.sub(r'class="([^"]*)"', drift, out)


def write_fixtures(root: Path) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / "v1_baseline.html").write_text(v1(), encoding="utf-8")
    for s in SCENARIOS:
        (root / f"{s.key}.html").write_text(s.render(), encoding="utf-8")


if __name__ == "__main__":
    out = Path(__file__).resolve().parent.parent / "fixtures"
    write_fixtures(out)
    print(f"wrote {len(SCENARIOS) + 1} fixtures to {out}")
