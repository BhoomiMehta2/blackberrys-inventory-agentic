"""Load sample products and invent a short sales history.

Run from the repo root:

    python -m backend.app.seed
"""

import csv
import random
from datetime import timedelta
from pathlib import Path

from .auth import hash_password
from .database import Base, SessionLocal, engine
from .models import Inventory, Product, Sale, User, utcnow

# Demo accounts. Passwords are also listed in docs/README.md.
DEMO_USERS = (
    ("admin", "admin123", "admin"),
    ("manager", "manager123", "manager"),
    ("analyst", "analyst123", "analyst"),
)

CSV_PATH = Path(__file__).resolve().parents[2] / "sample-data" / "products.csv"


def load_products(db):
    with CSV_PATH.open(newline="") as handle:
        rows = list(csv.DictReader(handle))

    products = []
    for row in rows:
        product = Product(
            sku=row["sku"],
            name=row["name"],
            category=row["category"],
            size=row["size"],
            color=row["color"],
            price=row["price"],
        )
        opening = int(row["quantity_on_hand"])
        product.inventory = Inventory(
            quantity_on_hand=opening,
            reorder_level=int(row["reorder_level"]),
        )
        db.add(product)
        products.append((product, opening))
    db.flush()
    return products


def add_fake_sales(db, products):
    """Sell some of the opening stock so inventory and sales stay in sync."""
    rng = random.Random(42)
    now = utcnow()
    for product, opening in products:
        sold = 0
        for _ in range(rng.randint(2, 6)):
            remaining = opening - sold
            if remaining < 1:
                break
            quantity = rng.randint(1, min(3, remaining))
            sold += quantity
            db.add(
                Sale(
                    product_id=product.id,
                    quantity=quantity,
                    unit_price=product.price,
                    channel=rng.choice(["store", "online"]),
                    sold_at=now - timedelta(days=rng.randint(0, 45), hours=rng.randint(0, 10)),
                )
            )
        product.inventory.quantity_on_hand = opening - sold


def main():
    if not CSV_PATH.exists():
        raise SystemExit(f"Missing sample file: {CSV_PATH}")

    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)

    db = SessionLocal()
    try:
        for username, password, role in DEMO_USERS:
            db.add(User(username=username, password_hash=hash_password(password), role=role))
        products = load_products(db)
        add_fake_sales(db, products)
        db.commit()
        print(f"Seeded {len(products)} products with fake sales.")
        print("Users: admin/admin123, manager/manager123, analyst/analyst123")
    finally:
        db.close()


if __name__ == "__main__":
    main()
