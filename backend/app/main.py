
from contextlib import asynccontextmanager
from typing import Optional

from app.mcp_server import mcp
from fastapi import FastAPI, HTTPException, Query, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel, Field

from app.data_loader import load_restaurants, load_dishes

from app.services.auth_service import (
    create_user,
    create_access_token,
    update_user_profile
)
from app.services.auth_dependency import get_current_user
from app.services.agent_service import chat_with_agent

from app.services.commerce_service import (
    get_cart as get_user_cart,
    add_to_cart as add_user_cart_item,
    remove_cart_item as remove_user_cart_item,
    clear_cart as clear_user_cart,
    create_order_preview,
    confirm_order as confirm_user_order,
    get_user_order,
    advance_order_status,
    cancel_user_order
)


mcp_app = mcp.streamable_http_app()


@asynccontextmanager
async def lifespan(app: FastAPI):
    async with mcp.session_manager.run():
        yield


app = FastAPI(
    title="Twiggy Genie Commerce API",
    description="Authenticated AI-powered food delivery API",
    version="5.0.0",
    lifespan=lifespan
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "https://twiggy-genie-bice-nine.vercel.app",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


restaurants = load_restaurants()
dishes = load_dishes()

chat_bearer = HTTPBearer()


# --------------------------------------------------
# REQUEST MODELS
# --------------------------------------------------

class CartItemRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=20)


class OrderPreviewRequest(BaseModel):
    delivery_address: str = Field(min_length=5, max_length=300)
    delivery_lat: float = Field(ge=-90, le=90)
    delivery_lng: float = Field(ge=-180, le=180)


class OrderConfirmRequest(BaseModel):
    preview_id: str
    confirmed: bool
    high_value_confirmed: bool = False


class EvalTokenRequest(BaseModel):
    diet: str
    allergens: list[str] = Field(default_factory=list)
    city: str
    budget: float = Field(gt=0)
    address: Optional[str] = Field(
        default=None,
        min_length=5,
        max_length=300
    )


class ProfileUpdateRequest(BaseModel):
    diet: Optional[str] = None
    allergens: Optional[list[str]] = None
    city: Optional[str] = None
    budget: Optional[float] = Field(default=None, gt=0)
    address: Optional[str] = Field(
        default=None,
        min_length=5,
        max_length=300
    )


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=5000)
    conversation_id: Optional[str] = None


# --------------------------------------------------
# AUTHENTICATION API
# --------------------------------------------------

@app.post("/api/eval/token")
def create_eval_token(request: EvalTokenRequest):
    try:
        user = create_user(
            diet=request.diet,
            allergens=request.allergens,
            city=request.city,
            budget=request.budget,
            address=request.address
        )

        token = create_access_token(user["user_id"])
        return {"token": token}

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


@app.get("/api/profile/me")
def get_my_profile(user: dict = Depends(get_current_user)):
    return {
        "user_id": user["user_id"],
        "diet": user["diet"],
        "allergens": user["allergens"],
        "city": user["city"],
        "budget": user["budget"],
        "address": user["address"]
    }


@app.put("/api/profile/me")
def update_my_profile(
    request: ProfileUpdateRequest,
    user: dict = Depends(get_current_user)
):
    try:
        updates = request.dict(exclude_unset=True)

        updated_user = update_user_profile(
            user_id=user["user_id"],
            updates=updates
        )

        return {
            "message": "Profile updated successfully",
            "profile": {
                "user_id": updated_user["user_id"],
                "diet": updated_user["diet"],
                "allergens": updated_user["allergens"],
                "city": updated_user["city"],
                "budget": updated_user["budget"],
                "address": updated_user["address"]
            }
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# --------------------------------------------------
# TWIGGY GENIE AI CHAT API
# --------------------------------------------------

@app.post("/api/chat")
async def chat_api(
    request: ChatRequest,
    user: dict = Depends(get_current_user),
    credentials: HTTPAuthorizationCredentials = Depends(chat_bearer)
):
    try:
        return await chat_with_agent(
            message=request.message,
            user=user,
            access_token=credentials.credentials,
            conversation_id=request.conversation_id
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    except Exception as error:
        import traceback

        full_error = "".join(
            traceback.format_exception(error)
        )

        print(full_error)

        raise HTTPException(
            status_code=502,
            detail=full_error
        )


# --------------------------------------------------
# BASIC API
# --------------------------------------------------

@app.get("/")
def home():
    return {
        "message": "Welcome to Twiggy Genie API",
        "version": "5.0.0"
    }


@app.get("/health")
def health():
    return {"status": "healthy"}


# --------------------------------------------------
# RESTAURANT API
# --------------------------------------------------

@app.get("/restaurants")
def get_restaurants(
    city: Optional[str] = None,
    cuisine: Optional[str] = None,
    open_only: bool = True,
    limit: int = Query(default=20, ge=1, le=120)
):
    results = restaurants

    if city:
        results = [
            r for r in results
            if r["city"].lower() == city.lower()
        ]

    if cuisine:
        results = [
            r for r in results
            if cuisine.lower() in r["cuisine"].lower()
        ]

    if open_only:
        results = [
            r for r in results
            if r["is_open"]
        ]

    return results[:limit]


@app.get("/restaurants/{restaurant_id}")
def get_restaurant(restaurant_id: str):
    restaurant = next(
        (
            r for r in restaurants
            if r["id"].upper() == restaurant_id.upper()
        ),
        None
    )

    if restaurant is None:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found"
        )

    return restaurant


@app.get("/restaurants/{restaurant_id}/menu")
def get_restaurant_menu(restaurant_id: str):
    restaurant = next(
        (
            r for r in restaurants
            if r["id"].upper() == restaurant_id.upper()
        ),
        None
    )

    if restaurant is None:
        raise HTTPException(
            status_code=404,
            detail="Restaurant not found"
        )

    return [
        d for d in dishes
        if d["restaurant_id"].upper() == restaurant_id.upper()
    ]


# --------------------------------------------------
# USER-SPECIFIC CART API
# --------------------------------------------------

@app.get("/cart")
def get_cart_api(user: dict = Depends(get_current_user)):
    return get_user_cart(
        user["user_id"],
        dishes
    )


@app.post("/cart/items")
def add_cart_item_api(
    request: CartItemRequest,
    user: dict = Depends(get_current_user)
):
    try:
        return add_user_cart_item(
            user=user,
            dish_id=request.dish_id,
            quantity=request.quantity,
            dishes=dishes,
            restaurants=restaurants
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


@app.delete("/cart/items/{dish_id}")
def remove_cart_item_api(
    dish_id: str,
    user: dict = Depends(get_current_user)
):
    try:
        return remove_user_cart_item(
            user["user_id"],
            dish_id,
            dishes
        )

    except ValueError as error:
        raise HTTPException(
            status_code=404,
            detail=str(error)
        )


@app.delete("/cart/clear")
def clear_cart_api(user: dict = Depends(get_current_user)):
    return clear_user_cart(user["user_id"])


# --------------------------------------------------
# ORDER PREVIEW API
# --------------------------------------------------

@app.post("/orders/preview")
def preview_order_api(
    request: OrderPreviewRequest,
    user: dict = Depends(get_current_user)
):
    try:
        return create_order_preview(
            user=user,
            delivery_address=request.delivery_address,
            delivery_lat=request.delivery_lat,
            delivery_lng=request.delivery_lng,
            dishes=dishes,
            restaurants=restaurants
        )

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# --------------------------------------------------
# ORDER CONFIRMATION API
# --------------------------------------------------

@app.post("/orders/confirm")
def confirm_order_api(
    request: OrderConfirmRequest,
    user: dict = Depends(get_current_user)
):
    try:
        order = confirm_user_order(
            user_id=user["user_id"],
            preview_id=request.preview_id,
            confirmed=request.confirmed,
            restaurants=restaurants,
            high_value_confirmed=request.high_value_confirmed
        )

        return {
            "message": "Order placed successfully",
            "order": order
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# --------------------------------------------------
# USER-SPECIFIC ORDER TRACKING
# --------------------------------------------------

@app.get("/orders/{order_id}")
def get_order_api(
    order_id: str,
    user: dict = Depends(get_current_user)
):
    order = get_user_order(
        user["user_id"],
        order_id
    )

    if order is None:
        raise HTTPException(
            status_code=404,
            detail="Order not found"
        )

    return order


# --------------------------------------------------
# CANCEL ORDER API
# --------------------------------------------------

@app.post("/orders/{order_id}/cancel")
def cancel_order_api(
    order_id: str,
    user: dict = Depends(get_current_user)
):
    try:
        order = cancel_user_order(
            user["user_id"],
            order_id
        )

        return {
            "message": "Order cancelled successfully",
            "order": order
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# --------------------------------------------------
# MANUAL ORDER STATUS ADVANCEMENT
# --------------------------------------------------

@app.post("/orders/{order_id}/advance")
def advance_order_api(
    order_id: str,
    user: dict = Depends(get_current_user)
):
    try:
        order = advance_order_status(
            user["user_id"],
            order_id
        )

        return {
            "message": "Order status advanced successfully",
            "order": order
        }

    except ValueError as error:
        raise HTTPException(
            status_code=400,
            detail=str(error)
        )


# --------------------------------------------------
# MCP SERVER
# --------------------------------------------------

app.mount("/", mcp_app)
