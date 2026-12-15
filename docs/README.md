

# Blackberrys Inventory (Admin-only)

Admin inventory system for the D2C brand Blackberrys. No storefront.
Stack: FastAPI, SQLite (SQLAlchemy), one HTML admin page, JWT auth, stdio MCP server.

## Live links
- Admin app: https://blackberrys-inventory-agentic-1.onrender.com
- API docs: https://blackberrys-inventory-agentic-1.onrender.com/api/docs
- MCP server: runs locally (see below)
- Note: free Render plan sleeps when idle, first load can take ~50s.

## Test credentials
| Role | Username | Password | Access |
|---|---|---|---|
| Admin | admin | admin123 | everything |
| Inventory Manager | manager | manager123 | edit stock, record sales |
| Analyst | analyst | analyst123 | read-only |

## Run locally
python3 -m venv venv && source venv/bin/activate
pip install -r requirements.txt
python -m backend.app.seed
uvicorn backend.app.main:app --reload
Open http://127.0.0.1:8000

## Excel / CSV
Use the upload and download buttons on the admin page.
Sample files are in sample-data/.

## Ask box (prompt layer)
Try: `low stock`, `white shirts`, `sell 1 BB-FS-001 online`, `set BB-FS-001 to 12`.
Role checks are the same as the forms (analyst cannot change stock).
Currently keyword-based, not an LLM.

## MCP server
BB_API_URL=https://blackberrys-inventory-agentic-1.onrender.com \
BB_USERNAME=manager BB_PASSWORD=manager123 python mcp-server/server.py
Tools: inventory_summary, list_products, recent_sales, record_sale, update_stock.

## Not built yet
Agent API keys and /agent/v1 JSON endpoints, LLM tool-calling prompts,
prompt dashboards, Shopify, automated setup workflow.



## Sample curl requests
# 1. Login (check exact path at /api/docs)
curl -X POST https://blackberrys-inventory-agentic-1.onrender.com/api/login \
  -H "Content-Type: application/json" \
  -d '{"username":"manager","password":"manager123"}'

# 2. Use the returned token
curl https://blackberrys-inventory-agentic-1.onrender.com/api/products \
  -H "Authorization: Bearer <TOKEN>"s
