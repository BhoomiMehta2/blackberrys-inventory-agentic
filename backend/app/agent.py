"""Turn a short question into an inventory read or a stock change.

Writes go through the same sale and stock checks as the REST API.
A role that cannot edit gets a sentence back instead of a change.
"""

import re
from typing import Optional

from fastapi import HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .auth import EDIT_ROLES
from .models import Product, Sale, User

HELP = (
    "Try: low stock, revenue, white shirts, or BB-FS-001. "
    "A manager can say: sell 1 BB-FS-001 online, or set BB-FS-001 to 12."
)

# SKUs look like BB-FS-001.
SKU = r"[A-Za-z]{2}-[A-Za-z0-9-]+"
SALE_QTY_FIRST = re.compile(rf"\b(?:sell|record)\b(?:\s+sale)?\s+(\d+)\s+(?:of\s+)?({SKU})", re.I)
SALE_SKU_FIRST = re.compile(rf"\b(?:sell|record)\b(?:\s+sale)?\s+({SKU})\s+(\d+)", re.I)
SET_REORDER = re.compile(rf"\bset\s+reorder(?:\s+level)?\s+({SKU})\s+(?:to\s+)?(\d+)", re.I)
SET_STOCK = re.compile(
    rf"\b(?:set|update)\b(?:\s+stock)?\s+({SKU})\s+(?:on hand\s+)?(?:to\s+)?(\d+)",
    re.I,
)
STOP_WORDS = {
    "the", "and", "for", "stock", "how", "many", "what", "which", "show", "me",
    "left", "are", "is", "of", "on", "hand", "product", "products", "with",
    "any", "about", "tell", "please", "much", "from", "this", "that", "have",
    "has", "low", "all", "our", "can", "you",
}


def answer(db: Session, user: User, message: str) -> str:
    """Reply to one question. The caller commits nothing; this function does."""
    text = message.strip()
    if not text or re.fullmatch(r"(help|what can you do)\??", text, re.I):
        return HELP

    sale = _sale_request(text)
    if sale:
        sku, quantity = sale
        channel = "online" if re.search(r"\bonline\b", text, re.I) else "store"
        return _record_sale(db, user, sku, quantity, channel)
    if re.search(r"\b(sell|record)\b", text, re.I):
        return "Name the SKU and quantity, for example: sell 1 BB-FS-001 store."

    reorder = SET_REORDER.search(text)
    if reorder:
        return _set_reorder(db, user, reorder.group(1), int(reorder.group(2)))
    stock = SET_STOCK.search(text)
    if stock:
        return _set_stock(db, user, stock.group(1), int(stock.group(2)))
    if re.search(r"\b(set|update)\b", text, re.I):
        return "Name the SKU and a quantity, for example: set BB-FS-001 to 12."

    sku_hit = re.search(rf"\b({SKU})\b", text)
    if sku_hit and not re.search(r"\b(sales|sold)\b", text, re.I):
        return _product_line(db, sku_hit.group(1))

    if re.search(r"\b(low|reorder|running out)\b", text, re.I):
        return _low_stock(db, _words(text))
    if re.search(r"\b(revenue|summary|overview|dashboard)\b", text, re.I) or "units on hand" in text.lower():
        return _summary(db)
    if re.search(r"\b(sales|sold)\b", text, re.I):
        return _recent_sales(db)
    return _search(db, _words(text))


def _sale_request(text: str) -> Optional[tuple]:
    """Return (sku, quantity) when the message records a sale."""
    qty_first = SALE_QTY_FIRST.search(text)
    if qty_first:
        return qty_first.group(2), int(qty_first.group(1))
    sku_first = SALE_SKU_FIRST.search(text)
    if sku_first:
        return sku_first.group(1), int(sku_first.group(2))
    return None


def _words(text: str) -> list[str]:
    words = []
    for word in re.findall(r"[a-z0-9]+", text.lower()):
        if word in STOP_WORDS or len(word) < 3:
            continue
        if word.endswith("s") and len(word) > 3:
            word = word[:-1]
        words.append(word)
    return words


def _load(db: Session) -> list[Product]:
    return db.query(Product).options(joinedload(Product.inventory)).order_by(Product.sku).all()


def _find(db: Session, sku: str) -> Optional[Product]:
    return (
        db.query(Product)
        .options(joinedload(Product.inventory))
        .filter(func.lower(Product.sku) == sku.strip().lower())
        .first()
    )


def _rupees(amount: float) -> str:
    return f"₹{amount:,.0f}"


def _describe(product: Product) -> str:
    stock = product.inventory
    qty = stock.quantity_on_hand if stock else 0
    reorder = stock.reorder_level if stock else 0
    flag = " — reorder" if stock and qty <= reorder else ""
    return (
        f"{product.sku} {product.name}, {product.size}, {product.color} — "
        f"{_rupees(float(product.price))} — {qty} on hand{flag}"
    )


def _matches(product: Product, words: list[str]) -> bool:
    blob = " ".join(
        [product.sku, product.name, product.category, product.size, product.color]
    ).lower()
    return all(word in blob for word in words)


def _edit_denied(user: User) -> Optional[str]:
    if user.role not in EDIT_ROLES:
        return "That change needs a manager or admin login. You can still ask about stock and sales."
    return None


def _record_sale(db: Session, user: User, sku: str, quantity: int, channel: str) -> str:
    denied = _edit_denied(user)
    if denied:
        return denied
    # Import here so this module can load before the API module finishes.
    from .main import record_sale_row

    product = _find(db, sku)
    if product is None:
        return f"No product with SKU {sku.upper()}."
    try:
        record_sale_row(db, product, quantity, channel, float(product.price))
        db.commit()
    except HTTPException as exc:
        db.rollback()
        return exc.detail if isinstance(exc.detail, str) else "Could not record that sale."
    left = product.inventory.quantity_on_hand if product.inventory else 0
    return f"Recorded {quantity} × {product.sku} ({product.name}) on {channel}. {left} left."


def _set_stock(db: Session, user: User, sku: str, quantity: int) -> str:
    denied = _edit_denied(user)
    if denied:
        return denied
    product = _find(db, sku)
    if product is None:
        return f"No product with SKU {sku.upper()}."
    if product.inventory is None:
        return f"No stock row for {product.sku}."
    product.inventory.quantity_on_hand = quantity
    db.commit()
    return f"{product.sku} on hand is now {quantity}."


def _set_reorder(db: Session, user: User, sku: str, reorder: int) -> str:
    denied = _edit_denied(user)
    if denied:
        return denied
    product = _find(db, sku)
    if product is None:
        return f"No product with SKU {sku.upper()}."
    if product.inventory is None:
        return f"No stock row for {product.sku}."
    product.inventory.reorder_level = reorder
    db.commit()
    return f"{product.sku} reorder level is now {reorder}."


def _product_line(db: Session, sku: str) -> str:
    product = _find(db, sku)
    if product is None:
        return f"No product with SKU {sku.upper()}."
    return _describe(product)


def _low_stock(db: Session, words: list[str]) -> str:
    rows = [
        product
        for product in _load(db)
        if product.inventory
        and product.inventory.quantity_on_hand <= product.inventory.reorder_level
        and (not words or _matches(product, words))
    ]
    if not rows:
        return "Nothing is at or below its reorder level."
    lines = [f"{len(rows)} at or below reorder:"]
    lines.extend(f"- {_describe(product)}" for product in rows)
    return "\n".join(lines)


def _summary(db: Session) -> str:
    products = _load(db)
    units = sum(p.inventory.quantity_on_hand for p in products if p.inventory)
    low = sum(
        1
        for p in products
        if p.inventory and p.inventory.quantity_on_hand <= p.inventory.reorder_level
    )
    sold, revenue = db.query(
        func.coalesce(func.sum(Sale.quantity), 0),
        func.coalesce(func.sum(Sale.quantity * Sale.unit_price), 0),
    ).one()
    return (
        f"{len(products)} products, {units} units on hand, {low} at reorder. "
        f"{int(sold)} units sold, {_rupees(float(revenue))} revenue."
    )


def _recent_sales(db: Session) -> str:
    sales = db.query(Sale).options(joinedload(Sale.product)).order_by(Sale.sold_at.desc()).limit(6).all()
    if not sales:
        return "No sales yet."
    lines = ["Latest sales:"]
    for sale in sales:
        when = sale.sold_at.strftime("%d %b %Y")
        lines.append(
            f"- {when}: {sale.quantity} × {sale.product.sku} {sale.product.name} "
            f"({sale.channel}, {_rupees(float(sale.unit_price) * sale.quantity)})"
        )
    return "\n".join(lines)


def _search(db: Session, words: list[str]) -> str:
    if not words:
        return HELP
    rows = [product for product in _load(db) if _matches(product, words)]
    if not rows:
        return f"No product matched. {HELP}"
    lines = [f"{len(rows)} matched:"]
    lines.extend(f"- {_describe(product)}" for product in rows[:8])
    if len(rows) > 8:
        lines.append(f"- …and {len(rows) - 8} more")
    return "\n".join(lines)
