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

`python -m backend.app.seed` wipes the SQLite file and reloads `sample-data/products.csv` (25 products) plus a fixed set of fake sales. Stock on hand is opening quantity minus those sales. It also creates three demo users.

## Demo logins

| Username | Password | What they can do |
| --- | --- | --- |
| admin | admin123 | Everything, including create and delete |
| manager | manager123 | Edit inventory and record sales |
| analyst | analyst123 | Read only |

The page hides buttons the role should not use. The API checks the role on every request. Set `JWT_SECRET` in the environment to replace the local demo signing secret.

## Ask box

The admin page has an Ask box. It answers short questions about stock, revenue, and sales. A manager or admin can also change stock in the same box:

- `low stock`
- `white shirts`
- `sell 1 BB-FS-001 online`
- `set BB-FS-001 to 12`

An analyst who asks for a change gets an explanation and no stock update. The same questions are available to an external agent through `mcp-server/` (see that folder’s README). Run the API first, then start the MCP process with `BB_USERNAME` and `BB_PASSWORD`.

## Layout

- `backend/` — FastAPI app, SQLAlchemy models, seed script. Database file: `backend/inventory.db`.
- `frontend/` — single admin page served by the API.
- `sample-data/` — product CSV, plus `inventory.csv` and `sales.csv` for the upload buttons.
- `mcp-server/` — stdio MCP server that calls this API with a demo login.
- `docs/` — this note.

## Models

- **users** — username, password hash, role (admin, manager, analyst).
- **products** — SKU, name, category, size, color, price (INR).
- **inventory** — one row per product: quantity on hand, reorder level, warehouse.
- **sales** — quantity, unit price, store or online channel, sold-at time.

Inventory and sales can be downloaded or uploaded as CSV or Excel. An inventory upload sets quantities by SKU. A sales upload adds sales and reduces stock.
