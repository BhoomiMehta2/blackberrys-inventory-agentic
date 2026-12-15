# Blackberrys inventory

Local admin tool for product stock and sales. There is no shopper-facing storefront.

## Run

From the repo root:

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
python -m backend.app.seed
uvicorn backend.app.main:app --reload
```

Open http://127.0.0.1:8000 for the admin page. API docs are at http://127.0.0.1:8000/api/docs.

`python -m backend.app.seed` wipes the SQLite file and reloads `sample-data/products.csv` (25 products) plus a fixed set of fake sales. Stock on hand is opening quantity minus those sales.

## Layout

- `backend/` — FastAPI app, SQLAlchemy models, seed script. Database file: `backend/inventory.db`.
- `frontend/` — single admin page served by the API.
- `sample-data/` — product CSV.
- `mcp-server/` — reserved for a later agent interface.
- `docs/` — this note.

## Models

- **products** — SKU, name, category, size, color, price (INR).
- **inventory** — one row per product: quantity on hand, reorder level, warehouse.
- **sales** — quantity, unit price, store or online channel, sold-at time.
