# Twiggy Genie — Architecture

## 1. Overview

Twiggy Genie is a food-ordering application that allows users to discover restaurants, browse menus, manage carts, preview orders, place orders, track orders, and cancel orders through a natural-language chat interface.

The application consists of:
- React frontend built with Vite.
- FastAPI backend for authentication and application APIs.
- MCP server exposing commerce operations over Streamable HTTP.
- SQLite database for user, cart, preview, and order data.
- Restaurant and dish datasets stored in CSV and JSON files.

## 2. Architecture Diagram

```mermaid
flowchart TD
    U[User] --> FE[React + Vite Frontend]
    FE --> API[FastAPI Backend]
    FE --> AG[Agent Service]
    AG --> MCP[MCP Server - Streamable HTTP]
    MCP --> CS[Commerce Service]
    API --> AUTH[Authentication Service]
    CS --> DB[(SQLite Database)]
    AUTH --> DB
    CS --> DATA[Restaurant and Dish Datasets]
    MCP --> TOOLS[MCP Commerce Tools]
    TOOLS --> CS
```

## 3. Main Components

### Frontend
- React application developed using Vite.
- Provides chat-based interaction and a visible cart experience.
- Communicates with backend APIs.
- Displays restaurant, menu, cart, and order information.

### FastAPI Backend
- Handles user authentication and profile management.
- Provides application API endpoints.
- Coordinates application services.
- Uses SQLite for persistent application data.

### MCP Server
- Exposes commerce functionality through Streamable HTTP at `/mcp`.
- Supports authenticated user-specific operations.
- Provides the following tools:
  - `search_restaurants`
  - `get_menu`
  - `add_to_cart`
  - `view_cart`
  - `clear_cart`
  - `preview_order`
  - `place_order`
  - `track_order`
  - `cancel_order`

### Agent Service
- Processes natural-language food requests.
- Connects to MCP tools to retrieve restaurant and dish information and manage orders.
- Applies dietary, allergen, and budget constraints.
- Uses order previews and explicit confirmation before order placement.
- The current implementation uses deterministic local fallback logic rather than a live OpenAI model for chat requests.

## 4. Data Model

The application uses SQLite, with five application tables.

| Table | Important columns | Purpose |
|---|---|---|
| `users` | user_id, diet, allergens, city, budget, address, created_at | User profiles and preferences |
| `carts` | user_id, restaurant_id | Active cart for each user |
| `cart_items` | user_id, dish_id, quantity | Dishes and quantities in a cart |
| `order_previews` | preview_id, user_id, preview_data, status, expires_at | Temporary order previews awaiting confirmation |
| `orders` | order_id, user_id, order_data, status, created_at | Placed orders and their status |

### Logical relationships

- A user has a profile identified by `user_id`.
- A cart is associated with a user through `user_id`.
- Cart items are associated with a user and dish.
- Order previews belong to a user and contain serialized preview data.
- Orders belong to a user and contain serialized order data.

The schema uses application-level relationships through identifiers. The table definitions do not declare SQL foreign-key constraints.

Restaurant and dish information is loaded from the supplied project datasets rather than maintained as separate SQLite tables.

## 5. Order Lifecycle and Safety

The order workflow is designed to prevent accidental purchases.

1. The user searches for restaurants and dishes.
2. The user adds selected dishes to the cart.
3. The system generates an order preview.
4. The user explicitly confirms the preview.
5. The system validates the confirmation and places the order.
6. The user can track or cancel an eligible order.

Additional safeguards:
- Restaurant availability is checked before ordering.
- Dietary preferences are applied when matching dishes.
- Allergen checks fail closed when allergen information is unverified.
- Orders require a valid preview confirmation.
- Cart quantities are restricted to the supported range.
- Order status is maintained by the commerce service.

## 6. Technical Trade-offs

### SQLite
SQLite was selected because it is lightweight, simple to deploy, and sufficient for a demonstration application. A production system with substantial concurrent traffic could migrate to PostgreSQL.

### Dataset-based restaurant information
The supplied CSV and JSON datasets simplify restaurant and menu discovery. A production implementation could use a dedicated database and continuously updated restaurant inventory.

### MCP integration
MCP provides a standardized interface for exposing commerce operations to AI assistants. Streamable HTTP allows remote clients to connect without running a local MCP process.

### Deterministic agent logic
The current agent uses deterministic local fallback logic. This provides predictable behavior without depending on an external model API for chat requests. A live LLM integration could improve natural-language flexibility in a future version.

### Explicit order confirmation
Order previews and explicit confirmation add an extra interaction step, but reduce the risk of unintended purchases.

## 7. Deployment

- Frontend: Vercel
- Backend and MCP server: Render
- Database: SQLite
- MCP transport: Streamable HTTP

The frontend communicates with the deployed backend, while the backend and MCP server provide the application's API and commerce functionality.

## 8. Limitations

- Orders are simulated and do not represent real restaurant transactions.
- Restaurant and menu information comes from the supplied datasets.
- The current chat agent uses deterministic fallback logic rather than a live LLM.
- The application is a demonstration of an MCP-enabled food-ordering workflow, not a production payment or delivery platform.
