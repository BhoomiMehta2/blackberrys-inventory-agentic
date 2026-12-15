"""Admin API for Blackberrys inventory."""

from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.responses import FileResponse
from sqlalchemy import func
from sqlalchemy.orm import Session, joinedload

from .database import Base, engine, get_db
from .models import Inventory, Product, Sale
from .schemas import ProductOut, SaleCreate, SaleOut, StockAdjust, SummaryOut

# Create tables on startup so the API works after seeding or on a fresh file.
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Blackberrys Inventory", docs_url="/api/docs")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"


def to_product_out(product: Product) -> ProductOut:
    stock = product.inventory
    qty = stock.quantity_on_hand if stock else 0
    reorder = stock.reorder_level if stock else 0
    return ProductOut(
        id=product.id,
        sku=product.sku,
        name=product.name,
        category=product.category,
        size=product.size,
        color=product.color,
        price=float(product.price),
        quantity_on_hand=qty,
        reorder_level=reorder,
        location=stock.location if stock else "",
        low_stock=qty <= reorder,
    )


@app.get("/")
def admin_page():
    """Serve the admin page."""
    return FileResponse(FRONTEND / "index.html")


@app.get("/api/summary", response_model=SummaryOut)
def summary(db: Session = Depends(get_db)):
    products = db.query(Product).options(joinedload(Product.inventory)).all()
    units_on_hand = sum(p.inventory.quantity_on_hand for p in products if p.inventory)
    low_stock = sum(
        1 for p in products if p.inventory and p.inventory.quantity_on_hand <= p.inventory.reorder_level
    )
    units_sold, revenue = db.query(
        func.coalesce(func.sum(Sale.quantity), 0),
        func.coalesce(func.sum(Sale.quantity * Sale.unit_price), 0),
    ).one()
    return SummaryOut(
        product_count=len(products),
        units_on_hand=units_on_hand,
        low_stock_count=low_stock,
        units_sold=int(units_sold),
        revenue=float(revenue),
    )


@app.get("/api/products", response_model=list[ProductOut])
def list_products(db: Session = Depends(get_db)):
    products = db.query(Product).options(joinedload(Product.inventory)).order_by(Product.sku).all()
    return [to_product_out(p) for p in products]


@app.patch("/api/inventory/{product_id}", response_model=ProductOut)
def set_stock(product_id: int, body: StockAdjust, db: Session = Depends(get_db)):
    """Set the on-hand quantity for one product."""
    product = db.query(Product).options(joinedload(Product.inventory)).filter(Product.id == product_id).first()
    if product is None or product.inventory is None:
        raise HTTPException(status_code=404, detail="Product not found")
    product.inventory.quantity_on_hand = body.quantity_on_hand
    db.commit()
    db.refresh(product)
    return to_product_out(product)


@app.get("/api/sales", response_model=list[SaleOut])
def list_sales(db: Session = Depends(get_db)):
    sales = db.query(Sale).options(joinedload(Sale.product)).order_by(Sale.sold_at.desc()).limit(100).all()
    return [
        SaleOut(
            id=sale.id,
            product_id=sale.product_id,
            sku=sale.product.sku,
            name=sale.product.name,
            quantity=sale.quantity,
            unit_price=float(sale.unit_price),
            channel=sale.channel,
            sold_at=sale.sold_at,
        )
        for sale in sales
    ]


@app.post("/api/sales", response_model=SaleOut, status_code=201)
def record_sale(body: SaleCreate, db: Session = Depends(get_db)):
    """Record a sale and reduce stock. Rejects the sale if stock is too low."""
    product = db.query(Product).options(joinedload(Product.inventory)).filter(Product.id == body.product_id).first()
    if product is None or product.inventory is None:
        raise HTTPException(status_code=404, detail="Product not found")
    if body.channel not in {"store", "online"}:
        raise HTTPException(status_code=400, detail="Channel must be store or online")
    if product.inventory.quantity_on_hand < body.quantity:
        raise HTTPException(status_code=400, detail="Not enough stock")

    product.inventory.quantity_on_hand -= body.quantity
    sale = Sale(
        product_id=product.id,
        quantity=body.quantity,
        unit_price=product.price,
        channel=body.channel,
    )
    db.add(sale)
    db.commit()
    db.refresh(sale)
    return SaleOut(
        id=sale.id,
        product_id=product.id,
        sku=product.sku,
        name=product.name,
        quantity=sale.quantity,
        unit_price=float(sale.unit_price),
        channel=sale.channel,
        sold_at=sale.sold_at,
    )
