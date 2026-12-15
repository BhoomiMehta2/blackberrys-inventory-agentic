# MCP server

Stdio MCP server for the inventory API. It is a single Python file (no extra package) and speaks Content-Length framing. Start the API first (`uvicorn backend.app.main:app --reload`), then:

```bash
BB_USERNAME=manager BB_PASSWORD=manager123 python mcp-server/server.py
```

`BB_API_URL` defaults to `http://127.0.0.1:8000`. The server logs in with those credentials and calls the HTTP API, so an analyst login stays read-only.

Tools: `inventory_summary`, `list_products`, `recent_sales`, `record_sale`, `update_stock`.

Example Cursor MCP config (use the project virtualenv’s Python):

```json
{
  "mcpServers": {
    "blackberrys-inventory": {
      "command": "venv/bin/python",
      "args": ["mcp-server/server.py"],
      "env": {
        "BB_USERNAME": "manager",
        "BB_PASSWORD": "manager123"
      }
    }
  }
}
```

The admin page also has an Ask box that answers the same kind of questions without MCP.
