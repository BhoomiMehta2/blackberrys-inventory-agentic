"""MCP tools for the Blackberrys inventory API.

Start the API first, then:

    BB_USERNAME=manager BB_PASSWORD=manager123 python mcp-server/server.py

The process speaks MCP over stdin/stdout (Content-Length framing). It logs in
and calls the HTTP API, so analyst, manager, and admin keep the same permissions
as the admin page. No extra MCP library: this file is the whole server.
"""

import json
import os
import sys
import urllib.error
import urllib.request

API = os.environ.get("BB_API_URL", "http://127.0.0.1:8000").rstrip("/")
USERNAME = os.environ.get("BB_USERNAME", "")
PASSWORD = os.environ.get("BB_PASSWORD", "")
_token = ""

TOOLS = [
    {
        "name": "inventory_summary",
        "description": "Stock totals, low-stock count, units sold, and revenue.",
        "inputSchema": {"type": "object", "properties": {}},
    },
    {
        "name": "list_products",
        "description": "List products. Filter by text (name, SKU, colour, category) and/or low stock.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "low_stock_only": {"type": "boolean"},
            },
        },
    },
    {
        "name": "recent_sales",
        "description": "Latest sales, newest first. Limit is capped at 30.",
        "inputSchema": {
            "type": "object",
            "properties": {"limit": {"type": "integer"}},
        },
    },
    {
        "name": "record_sale",
        "description": "Record a sale and reduce stock. Needs a manager or admin login.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sku": {"type": "string"},
                "quantity": {"type": "integer"},
                "channel": {"type": "string", "enum": ["store", "online"]},
            },
            "required": ["sku", "quantity"],
        },
    },
    {
        "name": "update_stock",
        "description": "Set on-hand quantity for a SKU. Pass reorder_level to change it too. Needs manager or admin.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "sku": {"type": "string"},
                "quantity_on_hand": {"type": "integer"},
                "reorder_level": {"type": "integer"},
            },
            "required": ["sku", "quantity_on_hand"],
        },
    },
]


def _login() -> str:
    """Fetch a JWT once and reuse it."""
    global _token
    if _token:
        return _token
    if not USERNAME or not PASSWORD:
        raise RuntimeError("Set BB_USERNAME and BB_PASSWORD before starting the MCP server.")
    request = urllib.request.Request(
        API + "/api/login",
        data=json.dumps({"username": USERNAME, "password": PASSWORD}).encode(),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            body = json.loads(response.read().decode())
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise RuntimeError("Login failed. Check BB_USERNAME and BB_PASSWORD.")
        raise RuntimeError("Login failed (%s)." % exc.code)
    except urllib.error.URLError:
        raise RuntimeError("Cannot reach the inventory API at %s. Start it with uvicorn first." % API)
    _token = body["access_token"]
    return _token


def _api(method: str, path: str, payload=None):
    """Call one API route and return the JSON body."""
    data = None if payload is None else json.dumps(payload).encode()
    request = urllib.request.Request(
        API + path,
        data=data,
        method=method,
        headers={
            "Authorization": "Bearer " + _login(),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            raw = response.read().decode()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode()
        try:
            detail = json.loads(detail).get("detail", detail)
        except json.JSONDecodeError:
            pass
        if exc.code == 401:
            global _token
            _token = ""
        raise RuntimeError(str(detail))
    except urllib.error.URLError:
        raise RuntimeError("Cannot reach the inventory API at %s." % API)


def _line(product: dict) -> str:
    flag = " — reorder" if product.get("low_stock") else ""
    return (
        "%s %s, %s, %s — ₹%s — %s on hand%s"
        % (
            product["sku"],
            product["name"],
            product["size"],
            product["color"],
            format(product["price"], ",.0f"),
            product["quantity_on_hand"],
            flag,
        )
    )


def _find_product(sku: str):
    products = _api("GET", "/api/products")
    return next((row for row in products if row["sku"].lower() == sku.strip().lower()), None)


def inventory_summary() -> str:
    body = _api("GET", "/api/summary")
    return (
        "%s products, %s units on hand, %s at reorder. %s units sold, ₹%s revenue."
        % (
            body["product_count"],
            body["units_on_hand"],
            body["low_stock_count"],
            body["units_sold"],
            format(body["revenue"], ",.0f"),
        )
    )


def list_products(query: str = "", low_stock_only: bool = False) -> str:
    products = _api("GET", "/api/products")
    words = [word.lower() for word in str(query).split() if word.strip()]
    rows = []
    for product in products:
        if low_stock_only and not product.get("low_stock"):
            continue
        blob = " ".join(
            [product["sku"], product["name"], product["category"], product["size"], product["color"]]
        ).lower()
        if words and not all(word in blob for word in words):
            continue
        rows.append(product)
    if not rows:
        return "No products matched."
    lines = ["%s products:" % len(rows)]
    lines.extend("- " + _line(product) for product in rows[:20])
    if len(rows) > 20:
        lines.append("- …and %s more" % (len(rows) - 20))
    return "\n".join(lines)


def recent_sales(limit: int = 8) -> str:
    cap = min(max(int(limit), 1), 30)
    sales = _api("GET", "/api/sales")[:cap]
    if not sales:
        return "No sales yet."
    lines = ["Latest sales:"]
    for sale in sales:
        amount = float(sale["unit_price"]) * int(sale["quantity"])
        lines.append(
            "- %s: %s × %s %s (%s, ₹%s)"
            % (
                sale["sold_at"],
                sale["quantity"],
                sale["sku"],
                sale["name"],
                sale["channel"],
                format(amount, ",.0f"),
            )
        )
    return "\n".join(lines)


def record_sale(sku: str, quantity: int, channel: str = "store") -> str:
    product = _find_product(sku)
    if product is None:
        return "Error: No product with SKU %s." % sku
    sale = _api(
        "POST",
        "/api/sales",
        {"product_id": product["id"], "quantity": int(quantity), "channel": channel},
    )
    return "Recorded %s × %s (%s) on %s." % (sale["quantity"], sale["sku"], sale["name"], sale["channel"])


def update_stock(sku: str, quantity_on_hand: int, reorder_level=None) -> str:
    product = _find_product(sku)
    if product is None:
        return "Error: No product with SKU %s." % sku
    if not product.get("inventory_id"):
        return "Error: No stock row for %s." % product["sku"]
    payload = {"quantity_on_hand": int(quantity_on_hand)}
    if reorder_level is not None:
        payload["reorder_level"] = int(reorder_level)
    stock = _api("PATCH", "/api/inventory/%s" % product["inventory_id"], payload)
    return "%s on hand is now %s. Reorder level is %s." % (
        stock["sku"],
        stock["quantity_on_hand"],
        stock["reorder_level"],
    )


DISPATCH = {
    "inventory_summary": lambda args: inventory_summary(),
    "list_products": lambda args: list_products(args.get("query", ""), bool(args.get("low_stock_only", False))),
    "recent_sales": lambda args: recent_sales(args.get("limit", 8)),
    "record_sale": lambda args: record_sale(args["sku"], args["quantity"], args.get("channel", "store")),
    "update_stock": lambda args: update_stock(
        args["sku"], args["quantity_on_hand"], args.get("reorder_level")
    ),
}


def call_tool(name: str, arguments: dict) -> str:
    """Run one tool. API failures become a sentence the agent can read."""
    try:
        return DISPATCH[name](arguments or {})
    except KeyError:
        return "Error: Unknown tool %s." % name
    except RuntimeError as exc:
        return "Error: %s" % exc
    except (TypeError, ValueError) as exc:
        return "Error: %s" % exc


def read_message():
    """Read one MCP message. Supports Content-Length frames and a single JSON line."""
    line = sys.stdin.buffer.readline()
    if not line:
        return None
    if line.lstrip().startswith(b"{"):
        return json.loads(line.decode())
    headers = {}
    while line and line not in (b"\r\n", b"\n"):
        key, _, value = line.decode().partition(":")
        headers[key.strip().lower()] = value.strip()
        line = sys.stdin.buffer.readline()
    length = int(headers.get("content-length", "0"))
    if length <= 0:
        return None
    return json.loads(sys.stdin.buffer.read(length).decode())


def send(message: dict) -> None:
    raw = json.dumps(message).encode()
    sys.stdout.buffer.write(b"Content-Length: %d\r\n\r\n" % len(raw))
    sys.stdout.buffer.write(raw)
    sys.stdout.buffer.flush()


def handle(message: dict) -> None:
    """Reply to one JSON-RPC request. Notifications get no reply."""
    method = message.get("method", "")
    if "id" not in message:
        return
    request_id = message["id"]
    if method == "initialize":
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "blackberrys-inventory", "version": "0.1.0"},
                    "instructions": (
                        "Blackberrys stock and sales. Read tools work for every role. "
                        "record_sale and update_stock need a manager or admin login."
                    ),
                },
            }
        )
        return
    if method == "ping":
        send({"jsonrpc": "2.0", "id": request_id, "result": {}})
        return
    if method == "tools/list":
        send({"jsonrpc": "2.0", "id": request_id, "result": {"tools": TOOLS}})
        return
    if method == "tools/call":
        params = message.get("params") or {}
        text = call_tool(params.get("name", ""), params.get("arguments") or {})
        send(
            {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": text}],
                    "isError": text.startswith("Error:"),
                },
            }
        )
        return
    send(
        {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": "Method not found: %s" % method},
        }
    )


def main() -> None:
    while True:
        message = read_message()
        if message is None:
            break
        handle(message)


if __name__ == "__main__":
    main()
