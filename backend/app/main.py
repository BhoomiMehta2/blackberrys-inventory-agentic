"""Admin API for Blackberrys inventory."""

from pathlib import Path

from fastapi import Depends, FastAPI, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from .agent import answer
from .auth import (
    ADMIN_ROLES,
    EDIT_ROLES,
    READ_ROLES,
    create_token,
    require_roles,
    verify_password,
)
from .database import Base, engine, get_db
from .files import as_datetime, as_float, as_int, read_upload, spreadsheet_response
from .models import Inventory, Product, Sale, User
from .schemas import (
    AskIn,
    AskOut,
    ImportResult,
    InventoryIn,
    InventoryOut,
    InventoryUpdate,
    LoginIn,
    LoginOut,
    ProductIn,
    ProductOut,
    ProductUpdate,
    SaleCreate,
    SaleOut,
    SaleUpdate,
    SummaryOut,
    UserOut,
)

# Create tables on startup so the API works after seeding or on a fresh file.
Base.metadata.create_all(bind=engine)

app = FastAPI(title="Blackberrys Inventory", docs_url="/api/docs")
FRONTEND = Path(__file__).resolve().parents[2] / "frontend"

# These dependencies are the real role checks. The page only hides buttons.
reader = require_roles(*READ_ROLES)
editor = require_roles(*EDIT_ROLES)
admin = require_roles(*ADMIN_ROLES)

INVENTORY_COLUMNS = ["sku", "name", "quantity_on_hand", "reorder_level", "location"]
SALES_COLUMNS = ["sku", "quantity", "unit_price", "channel", "sold_at"]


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
        inventory_id=stock.id if stock else None,
        quantity_on_hand=qty,
        reorder_level=reorder,
        location=stock.location if stock else "",
        low_stock=qty <= reorder,
    )


def to_inventory_out(stock: Inventory) -> InventoryOut:
    return InventoryOut(
        id=stock.id,
        product_id=stock.product_id,
        sku=stock.product.sku,
        name=stock.product.name,
        quantity_on_hand=stock.quantity_on_hand,
        reorder_level=stock.reorder_level,
        location=stock.location,
        updated_at=stock.updated_at,
    )


def to_sale_out(sale: Sale) -> SaleOut:
    return SaleOut(
        id=sale.id,
        product_id=sale.product_id,
        sku=sale.product.sku,
        name=sale.product.name,
        quantity=sale.quantity,
        unit_price=float(sale.unit_price),
        channel=sale.channel,
        sold_at=sale.sold_at,
    )


def check_channel(channel: str) -> None:
    if channel not in {"store", "online"}:
        raise HTTPException(status_code=400, detail="Channel must be store or online")


def load_product(db: Session, product_id: int) -> Product:
    product = db.query(Product).options(joinedload(Product.inventory)).filter(Product.id == product_id).first()
    if product is None:
        raise HTTPException(status_code=404, detail="Product not found")
    return product


def product_by_sku(db: Session, sku: str) -> Product:
    product = (
        db.query(Product)
        .options(joinedload(Product.inventory))
        .filter(Product.sku == str(sku).strip())
        .first()
    )
    if product is None:
        raise HTTPException(status_code=404, detail=f"Unknown SKU: {sku}")
    return product


def record_sale_row(db: Session, product: Product, quantity: int, channel: str, unit_price: float, sold_at=None) -> Sale:
    """Reduce stock and add one sale. Caller commits."""
    if product.inventory is None:
        raise HTTPException(status_code=400, detail=f"No stock row for {product.sku}")
    check_channel(channel)
    if quantity < 1:
        raise HTTPException(status_code=400, detail="Quantity must be at least 1")
    if product.inventory.quantity_on_hand < quantity:
        raise HTTPException(status_code=400, detail=f"Not enough stock for {product.sku}")
    product.inventory.quantity_on_hand -= quantity
    sale = Sale(
        product_id=product.id,
        quantity=quantity,
        unit_price=unit_price,
        channel=channel,
    )
    # Leave sold_at to the database default when the caller did not send one.
    if sold_at is not None:
        sale.sold_at = sold_at
    db.add(sale)
    return sale


@app.get("/")
def admin_page():
    """Serve the admin page. Login is still required for every API call."""
    return FileResponse(FRONTEND / "index.html")


@app.post("/api/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    user = db.query(User).filter(User.username == body.username).first()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="Wrong username or password")
    return LoginOut(access_token=create_token(user), username=user.username, role=user.role)


@app.get("/api/me", response_model=UserOut)
def me(user: User = Depends(reader)):
    return UserOut(username=user.username, role=user.role)


@app.post("/api/ask", response_model=AskOut)
def ask(body: AskIn, db: Session = Depends(get_db), user: User = Depends(reader)):
    """Answer one inventory question. Stock changes still follow the caller's role."""
    return AskOut(reply=answer(db, user, body.message))


@app.get("/api/summary", response_model=SummaryOut)
def summary(db: Session = Depends(get_db), _: User = Depends(reader)):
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
def list_products(db: Session = Depends(get_db), _: User = Depends(reader)):
    products = db.query(Product).options(joinedload(Product.inventory)).order_by(Product.sku).all()
    return [to_product_out(p) for p in products]


@app.get("/api/products/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(get_db), _: User = Depends(reader)):
    return to_product_out(load_product(db, product_id))


@app.post("/api/products", response_model=ProductOut, status_code=201)
def create_product(body: ProductIn, db: Session = Depends(get_db), _: User = Depends(admin)):
    product = Product(
        sku=body.sku.strip(),
        name=body.name,
        category=body.category,
        size=body.size,
        color=body.color,
        price=body.price,
    )
    product.inventory = Inventory(
        quantity_on_hand=body.quantity_on_hand,
        reorder_level=body.reorder_level,
        location=body.location,
    )
    db.add(product)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="SKU already exists")
    db.refresh(product)
    return to_product_out(product)


@app.patch("/api/products/{product_id}", response_model=ProductOut)
def update_product(product_id: int, body: ProductUpdate, db: Session = Depends(get_db), _: User = Depends(admin)):
    product = load_product(db, product_id)
    for field in ("sku", "name", "category", "size", "color", "price"):
        value = getattr(body, field)
        if value is not None:
            setattr(product, field, value.strip() if field == "sku" else value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=400, detail="SKU already exists")
    db.refresh(product)
    return to_product_out(product)


@app.delete("/api/products/{product_id}", status_code=204)
def delete_product(product_id: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    """Delete a product and its stock and sales rows."""
    product = load_product(db, product_id)
    db.delete(product)
    db.commit()
    return Response(status_code=204)


@app.get("/api/inventory/export")
def export_inventory(fmt: str = "csv", db: Session = Depends(get_db), _: User = Depends(reader)):
    rows = [
        {
            "sku": stock.product.sku,
            "name": stock.product.name,
            "quantity_on_hand": stock.quantity_on_hand,
            "reorder_level": stock.reorder_level,
            "location": stock.location,
        }
        for stock in db.query(Inventory).options(joinedload(Inventory.product)).order_by(Inventory.id).all()
    ]
    return spreadsheet_response(rows, INVENTORY_COLUMNS, "inventory", fmt)


@app.post("/api/inventory/import", response_model=ImportResult)
async def import_inventory(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(editor),
):
    """Set on-hand quantity from a CSV or Excel file. Rows are matched by SKU."""
    rows = read_upload(file.filename or "", await file.read())
    for row in rows:
        sku = row.get("sku")
        if not sku:
            raise HTTPException(status_code=400, detail="Each inventory row needs a sku")
        product = product_by_sku(db, sku)
        if product.inventory is None:
            raise HTTPException(status_code=400, detail=f"No stock row for {sku}")
        quantity = as_int(row.get("quantity_on_hand"), "quantity_on_hand")
        if quantity < 0:
            raise HTTPException(status_code=400, detail="quantity_on_hand cannot be negative")
        product.inventory.quantity_on_hand = quantity
        if str(row.get("reorder_level") or "").strip() != "":
            reorder = as_int(row.get("reorder_level"), "reorder_level")
            if reorder < 0:
                raise HTTPException(status_code=400, detail="reorder_level cannot be negative")
            product.inventory.reorder_level = reorder
        if str(row.get("location") or "").strip() != "":
            product.inventory.location = str(row.get("location")).strip()
    db.commit()
    return ImportResult(rows=len(rows))


@app.get("/api/inventory", response_model=list[InventoryOut])
def list_inventory(db: Session = Depends(get_db), _: User = Depends(reader)):
    rows = db.query(Inventory).options(joinedload(Inventory.product)).order_by(Inventory.id).all()
    return [to_inventory_out(row) for row in rows]


@app.get("/api/inventory/{inventory_id}", response_model=InventoryOut)
def get_inventory(inventory_id: int, db: Session = Depends(get_db), _: User = Depends(reader)):
    stock = db.query(Inventory).options(joinedload(Inventory.product)).filter(Inventory.id == inventory_id).first()
    if stock is None:
        raise HTTPException(status_code=404, detail="Inventory row not found")
    return to_inventory_out(stock)


@app.post("/api/inventory", response_model=InventoryOut, status_code=201)
def create_inventory(body: InventoryIn, db: Session = Depends(get_db), _: User = Depends(editor)):
    product = load_product(db, body.product_id)
    if product.inventory is not None:
        raise HTTPException(status_code=400, detail="This product already has a stock row")
    stock = Inventory(
        product_id=product.id,
        quantity_on_hand=body.quantity_on_hand,
        reorder_level=body.reorder_level,
        location=body.location,
    )
    db.add(stock)
    db.commit()
    db.refresh(stock)
    stock.product = product
    return to_inventory_out(stock)


@app.patch("/api/inventory/{inventory_id}", response_model=InventoryOut)
def update_inventory(
    inventory_id: int,
    body: InventoryUpdate,
    db: Session = Depends(get_db),
    _: User = Depends(editor),
):
    stock = db.query(Inventory).options(joinedload(Inventory.product)).filter(Inventory.id == inventory_id).first()
    if stock is None:
        raise HTTPException(status_code=404, detail="Inventory row not found")
    if body.quantity_on_hand is not None:
        stock.quantity_on_hand = body.quantity_on_hand
    if body.reorder_level is not None:
        stock.reorder_level = body.reorder_level
    if body.location is not None:
        stock.location = body.location
    db.commit()
    db.refresh(stock)
    return to_inventory_out(stock)


@app.delete("/api/inventory/{inventory_id}", status_code=204)
def delete_inventory(inventory_id: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    stock = db.get(Inventory, inventory_id)
    if stock is None:
        raise HTTPException(status_code=404, detail="Inventory row not found")
    db.delete(stock)
    db.commit()
    return Response(status_code=204)


@app.get("/api/sales/export")
def export_sales(fmt: str = "csv", db: Session = Depends(get_db), _: User = Depends(reader)):
    rows = [
        {
            "sku": sale.product.sku,
            "quantity": sale.quantity,
            "unit_price": float(sale.unit_price),
            "channel": sale.channel,
            "sold_at": sale.sold_at.isoformat(),
        }
        for sale in db.query(Sale).options(joinedload(Sale.product)).order_by(Sale.sold_at.desc()).all()
    ]
    return spreadsheet_response(rows, SALES_COLUMNS, "sales", fmt)


@app.post("/api/sales/import", response_model=ImportResult)
async def import_sales(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    _: User = Depends(editor),
):
    """Add sales from a CSV or Excel file and reduce stock for each row."""
    rows = read_upload(file.filename or "", await file.read())
    for row in rows:
        sku = row.get("sku")
        if not sku:
            raise HTTPException(status_code=400, detail="Each sales row needs a sku")
        product = product_by_sku(db, sku)
        quantity = as_int(row.get("quantity"), "quantity")
        price_cell = row.get("unit_price")
        unit_price = float(product.price) if price_cell in (None, "") else as_float(price_cell, "unit_price")
        channel = str(row.get("channel") or "store").strip() or "store"
        record_sale_row(db, product, quantity, channel, unit_price, as_datetime(row.get("sold_at")))
    db.commit()
    return ImportResult(rows=len(rows))


@app.get("/api/sales", response_model=list[SaleOut])
def list_sales(db: Session = Depends(get_db), _: User = Depends(reader)):
    sales = db.query(Sale).options(joinedload(Sale.product)).order_by(Sale.sold_at.desc()).all()
    return [to_sale_out(sale) for sale in sales]


@app.get("/api/sales/{sale_id}", response_model=SaleOut)
def get_sale(sale_id: int, db: Session = Depends(get_db), _: User = Depends(reader)):
    sale = db.query(Sale).options(joinedload(Sale.product)).filter(Sale.id == sale_id).first()
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    return to_sale_out(sale)


@app.post("/api/sales", response_model=SaleOut, status_code=201)
def create_sale(body: SaleCreate, db: Session = Depends(get_db), _: User = Depends(editor)):
    product = load_product(db, body.product_id)
    sale = record_sale_row(db, product, body.quantity, body.channel, float(product.price))
    db.commit()
    db.refresh(sale)
    sale.product = product
    return to_sale_out(sale)


@app.patch("/api/sales/{sale_id}", response_model=SaleOut)
def update_sale(sale_id: int, body: SaleUpdate, db: Session = Depends(get_db), _: User = Depends(admin)):
    """Change a sale. A quantity change puts the difference back into stock or takes it out."""
    sale = db.query(Sale).options(joinedload(Sale.product).joinedload(Product.inventory)).filter(Sale.id == sale_id).first()
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    if body.channel is not None:
        check_channel(body.channel)
        sale.channel = body.channel
    if body.unit_price is not None:
        sale.unit_price = body.unit_price
    if body.quantity is not None and body.quantity != sale.quantity:
        stock = sale.product.inventory
        if stock is None:
            raise HTTPException(status_code=400, detail="No stock row for this product")
        delta = body.quantity - sale.quantity
        if delta > stock.quantity_on_hand:
            raise HTTPException(status_code=400, detail="Not enough stock")
        stock.quantity_on_hand -= delta
        sale.quantity = body.quantity
    db.commit()
    db.refresh(sale)
    return to_sale_out(sale)


@app.delete("/api/sales/{sale_id}", status_code=204)
def delete_sale(sale_id: int, db: Session = Depends(get_db), _: User = Depends(admin)):
    """Remove a sale and return its quantity to stock."""
    sale = db.query(Sale).options(joinedload(Sale.product).joinedload(Product.inventory)).filter(Sale.id == sale_id).first()
    if sale is None:
        raise HTTPException(status_code=404, detail="Sale not found")
    if sale.product.inventory is not None:
        sale.product.inventory.quantity_on_hand += sale.quantity
    db.delete(sale)
    db.commit()
    return Response(status_code=204)
