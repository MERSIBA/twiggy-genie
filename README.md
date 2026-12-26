# Twiggy Genie

**AI-Powered Food Ordering Assistant using MCP**

Twiggy Genie is an AI-powered food ordering application that allows users to discover restaurants, explore menus, manage carts, preview orders, place confirmed orders, and track or cancel orders through natural-language conversations.

## Features

- User authentication with JWT bearer tokens.
- Restaurant discovery by city.
- Restaurant menu retrieval.
- Cart management and order previews.
- Explicit order confirmation before placing orders.
- Additional confirmation for orders exceeding ₹2,000.
- Dietary preference and allergen restrictions.
- Closed restaurant ordering protection.
- Order tracking and cancellation.
- MCP server using Streamable HTTP.
- React-based chat interface with a live cart.

## Technology Stack

- Python
- FastAPI
- SQLite
- FastMCP
- Streamable HTTP
- React
- Vite
- JWT authentication

## MCP Tools

The MCP server exposes these eight tools:

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

## Architecture

- **Frontend:** React application.
- **Backend:** FastAPI commerce and authentication APIs.
- **MCP Server:** Remote-compatible Streamable HTTP MCP endpoint at `/mcp`.
- **Database:** SQLite for users, carts, previews, and orders.
- **Dataset:** Competition-provided restaurant and dish dataset.

## Local Setup

### 1. Start MCP Server

From the project root:

```powershell
$env:PYTHONPATH="backend"
.\backend\.venv\Scripts\python.exe -u -m app.mcp_server
```

### 2. Start Backend

Open another terminal:

```powershell
cd C:\Users\TSWRS\Desktop\twiggy-genie
& ".\backend\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir ".\backend" --host 127.0.0.1 --port 8010
```

### 3. Start Frontend

Open another terminal:

```powershell
cd C:\Users\TSWRS\Desktop\twiggy-genie\frontend
$env:Path = "C:\Program Files\nodejs;" + $env:Path
& "C:\Program Files\nodejs\npm.cmd" run dev
```

Open:

http://localhost:5173

## Security and Business Rules

- Authentication is required for protected operations.
- Users can access only their own carts and orders.
- Closed restaurants cannot receive orders.
- Dietary restrictions are enforced.
- Allergen restrictions are checked before cart additions and ordering.
- Orders exceeding ₹2,000 require additional explicit confirmation.
- An order cannot be placed without a valid order preview and explicit confirmation.
- Restaurant descriptions are treated as untrusted data.

## Testing

The following functionality has been manually verified:

- Authentication and profile retrieval.
- Restaurant search and menu retrieval.
- Cart addition and retrieval.
- Budget restriction.
- Vegetarian restriction.
- Allergen restriction.
- Closed restaurant protection.
- Order preview and confirmation.
- High-value order confirmation.
- Order tracking and cancellation.
- MCP authentication and tool execution.
- Natural-language interaction using the local fallback agent.

**Note:** The current natural-language agent uses a deterministic local fallback rather than a live OpenAI model because of API rate-limit constraints. The OpenAI connectivity test has not been counted as passed.

## Project Structure

```text
twiggy-genie/
├── backend/
│   └── app/
├── data/
├── docs/
├── frontend/
└── tests/
```

## Important

This is a competition demonstration application using the supplied dataset and a local order simulator. Orders placed locally are not transmitted to a real food delivery service.
