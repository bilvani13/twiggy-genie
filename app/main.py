
"""HTTP API for Twiggy Genie commerce and agent orchestration."""

import json
import secrets
import re
import hashlib
import os

from fastapi import FastAPI, Depends, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from dotenv import load_dotenv
from sqlalchemy.exc import IntegrityError

load_dotenv()

from sqlmodel import select
from .db import init_db, session
from .models import User, Restaurant, Dish
from .commerce import *


app = FastAPI(title="Twiggy Genie Commerce API", version="2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"]
)


@app.on_event("startup")
def startup():
    init_db()
    seed()


# ---------------- AUTHENTICATION ----------------

def auth(authorization: str = Header(default="")):
    if not authorization.startswith("Bearer "):
        raise HTTPException(401, "Bearer token required")

    return get_user(authorization[7:])


# ---------------- USER PROFILE ----------------

class Profile(BaseModel):
    diet: str = "veg"
    allergens: list[str] = Field(default_factory=list)
    city: str = "Hyderabad"
    budget: float = 500
    address: str = ""
    email: str | None = None
    password: str | None = None
    lat: float | None = None
    lng: float | None = None


class PreviewRequest(BaseModel):
    high_value_ack: bool = False


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


# ---------------- PASSWORD SECURITY ----------------

def password_digest(password: str):
    salt = secrets.token_hex(16)

    digest = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode(),
        salt.encode(),
        240000
    ).hex()

    return salt + "$" + digest


def password_matches(password: str, stored: str):
    try:
        salt, expected = stored.split("$", 1)

        actual = hashlib.pbkdf2_hmac(
            "sha256",
            password.encode(),
            salt.encode(),
            240000
        ).hex()

        return secrets.compare_digest(actual, expected)

    except Exception:
        return False


# ---------------- CREATE USER ----------------

def create_user(p, require_credentials=False):

    if p.diet not in ("veg", "jain", "eggetarian", "nonveg"):
        raise HTTPException(422, "Invalid diet")

    if p.budget < 0:
        raise HTTPException(422, "Budget cannot be negative")

    if require_credentials and (
        not p.email or not p.password or len(p.password) < 8
    ):
        raise HTTPException(
            422,
            "Email and password (8+ characters) are required"
        )

    normalized_email = p.email.lower().strip() if p.email else None

    token = secrets.token_urlsafe(32)

    with session() as s:

        # Check whether the email is already registered
        if normalized_email:
            existing = s.exec(
                select(User).where(User.email == normalized_email)
            ).first()

            if existing:
                raise HTTPException(
                    status_code=409,
                    detail="Email already registered"
                )

        u = User(
            token=token,
            email=normalized_email,
            password_hash=(
                password_digest(p.password) if p.password else None
            ),
            diet=p.diet,
            allergens=json.dumps(
                [norm_allergen(a) for a in p.allergens]
            ),
            city=p.city,
            budget=p.budget,
            address=p.address,
            lat=p.lat,
            lng=p.lng
        )

        try:
            s.add(u)
            s.commit()

        except IntegrityError:
            s.rollback()

            raise HTTPException(
                status_code=409,
                detail="Email already registered"
            )

    return {"token": token}


# ---------------- AUTH ROUTES ----------------

@app.post("/api/eval/token")
def eval_token(p: Profile):
    return create_user(p)


@app.post("/api/auth/signup")
def signup(p: Profile):
    return create_user(p, require_credentials=True)


@app.post("/api/auth/login")
def login(body: dict):

    email = str(body.get("email", "")).lower().strip()
    password = str(body.get("password", ""))

    with session() as s:

        u = s.exec(
            select(User).where(User.email == email)
        ).first()

        if (
            not u
            or not u.password_hash
            or not password_matches(password, u.password_hash)
        ):
            raise HTTPException(401, "Invalid email or password")

        return {"token": u.token}


# ---------------- PROFILE UPDATE ----------------

@app.patch("/api/profile")
def update_profile(body: dict, u=Depends(auth)):

    allowed = {
        "diet",
        "allergens",
        "city",
        "budget",
        "address",
        "lat",
        "lng"
    }

    if set(body) - allowed:
        raise HTTPException(422, "Unsupported profile fields")

    if "budget" in body and float(body["budget"]) < 0:
        raise HTTPException(422, "Budget cannot be negative")

    with session() as s:

        dbu = s.get(User, u.id)

        if "diet" in body:
            if body["diet"] not in (
                "veg", "jain", "eggetarian", "nonveg"
            ):
                raise HTTPException(422, "Invalid diet")

            dbu.diet = body["diet"]

        if "allergens" in body:
            dbu.allergens = json.dumps(
                [norm_allergen(a) for a in body["allergens"]]
            )

        for k in ("city", "budget", "address", "lat", "lng"):
            if k in body:
                setattr(dbu, k, body[k])

        s.add(dbu)
        s.commit()

    return {"updated": True}


# ---------------- CURRENT USER ----------------

@app.get("/api/me")
def me(u=Depends(auth)):

    return {
        "diet": u.diet,
        "allergens": json.loads(u.allergens),
        "city": u.city,
        "budget": u.budget,
        "address": u.address
    }


# ---------------- RESTAURANTS ----------------
@app.get("/api/restaurants")
def restaurants(
    cuisine: str | None = None,
    max_price: float | None = None,
    min_rating: float = 0,
    max_eta: int = 60,
    spice_level: int | None = None,
    veg_type: str | None = None,
    u=Depends(auth)
):
    return search_restaurants(
        u,
        cuisine=cuisine,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        spice_level=spice_level,
        veg_type=veg_type
    )


@app.get("/api/restaurants/{restaurant_id}/menu")
def get_menu(restaurant_id: str, u=Depends(auth)):
    return menu(u, restaurant_id)


# ---------------- CART ----------------

@app.post("/api/cart/items")
def add_item(body: dict, u=Depends(auth)):
    return add(
        u,
        body.get("dish_id", ""),
        int(body.get("quantity", 1))
    )


@app.get("/api/cart")
def cart(u=Depends(auth)):
    return view_cart(u)


@app.delete("/api/cart/items/{dish_id}")
def remove_item(dish_id: str, u=Depends(auth)):
    return remove_from_cart(u, dish_id)


# ---------------- ORDERS ----------------

@app.post("/api/orders/preview")
def preview_order(
    body: PreviewRequest = PreviewRequest(),
    u=Depends(auth)
):
    return preview(u, body.high_value_ack)


@app.post("/api/orders")
def place_order(body: dict, u=Depends(auth)):
    return place(u, body.get("confirmation_id", ""))


@app.get("/api/orders/{order_id}")
def track_order(order_id: str, u=Depends(auth)):
    return track(u, order_id)


@app.post("/api/orders/{order_id}/cancel")
def cancel_order(order_id: str, u=Depends(auth)):
    return cancel(u, order_id)


# ---------------- AI AGENT ----------------

@app.post("/api/agent/chat")
def agent_chat(
    body: ChatRequest,
    u=Depends(auth),
    x_eval_mode: str = Header(default="")
):
    """Use Gemini tool calling when configured; evaluation can request the deterministic local path."""

    if x_eval_mode.lower() != "local":

        from .llm_agent import chat as llm_chat

        try:
            llm_result = llm_chat(u, body.message.strip())

            if llm_result is not None:
                return llm_result

        except Exception as exc:
            return {
                "reply": "The AI service is temporarily unavailable. Please try again, or continue with the local assistant.",
                "tool_calls": [],
                "needs_clarification": True,
                "provider_error": type(exc).__name__
            }

    q = body.message.strip()
    low = q.lower()

    if low in {"hi", "hello", "hey", "hello genie"}:
        return {
            "reply": "Hey! Tell me the food you're craving, your budget, and any dietary or allergy requirements.",
            "tool_calls": [],
            "needs_clarification": True
        }

    if re.fullmatch(
        r"(something nice|anything|food|i am hungry|hungry|surprise me)[.! ]*",
        low
    ):
        return {
            "reply": "Sure! What kind of food would you like, and do you have a budget or cuisine preference?",
            "tool_calls": [],
            "needs_clarification": True
        }

    # Follow-up quantity edits
    qty_match = re.search(
        r"\b(?:make it|change it to|quantity)\s+(\d+)\b",
        low
    )

    if qty_match:

        c = view_cart(u)

        if not c["items"]:
            return {
                "reply": "What item should I add, and how many?",
                "tool_calls": [],
                "needs_clarification": True
            }

        if len(c["items"]) != 1:
            return {
                "reply": "Which cart item should I change?",
                "tool_calls": [],
                "needs_clarification": True
            }

        target = c["items"][0]
        wanted = int(qty_match.group(1))

        if not 1 <= wanted <= 20:
            return {
                "reply": "Please choose a quantity between 1 and 20.",
                "tool_calls": [],
                "needs_clarification": True
            }

        from .models import CartItem

        with session() as s:

            item = s.exec(
                select(CartItem).where(
                    CartItem.user_id == u.id,
                    CartItem.dish_id == target["dish_id"]
                )
            ).first()

            item.quantity = wanted
            s.add(item)
            s.commit()

        return {
            "reply": f"Updated {target['name']} to {wanted}. Please review your cart.",
            "tool_calls": ["view_cart"],
            "cart": view_cart(u)
        }

    # Remove cart items
    remove_match = re.search(
        r"\b(?:remove|delete)\s+(?:the\s+)?(.+?)(?:\s+from\s+(?:my\s+)?cart)?$",
        low
    )

    if remove_match:

        c = view_cart(u)

        target = next(
            (
                x for x in c["items"]
                if remove_match.group(1).strip() in x["name"].lower()
            ),
            None
        )

        if not target:
            return {
                "reply": "Which item should I remove? I couldn't match that to your cart.",
                "tool_calls": ["view_cart"],
                "needs_clarification": True
            }

        updated = remove_from_cart(u, target["dish_id"])

        return {
            "reply": f"Removed {target['name']} from your cart. New total: ₹{updated['total']}.",
            "tool_calls": ["remove_from_cart", "view_cart"],
            "cart": updated
        }

    # Dietary and allergen constraints
    patch = {}

    for diet in (
        "jain",
        "eggetarian",
        "vegetarian",
        "non-vegetarian",
        "nonveg"
    ):
        if diet in low:
            patch["diet"] = {
                "vegetarian": "veg",
                "non-vegetarian": "nonveg"
            }.get(diet, diet)
            break

    allergy = re.search(
        r"(?:allergic to|no|without)\s+([a-z][a-z -]{1,24})",
        low
    )

    if allergy:

        candidate = (
            allergy.group(1)
            .strip()
            .split(" under ")[0]
            .split(" for ")[0]
        )

        if candidate in (
            "peanuts",
            "peanut",
            "dairy",
            "milk",
            "gluten",
            "soy",
            "shellfish",
            "egg",
            "tree nuts",
            "tree_nut"
        ):
            current = json.loads(u.allergens or "[]")

            patch["allergens"] = list(
                set(current + [norm_allergen(candidate)])
            )

    if patch:
        update_profile(patch, u)

    u = get_user(u.token)

    # Budget and quantity
    budget_match = re.search(
        r"\b(?:under|below|within|max(?:imum)?(?: budget)?)\s*₹?\s*(\d+)",
        low
    )

    budget = (
        float(budget_match.group(1))
        if budget_match
        else u.budget
    )

    quantity_match = re.search(
        r"\b(\d+)\s+(?:paneer biryanis?|biryanis?|meals|thalis|pizzas)\b",
        low
    )

    if quantity_match:
        count = int(quantity_match.group(1))
    elif re.search(r"\bfor two\b", low):
        count = 2
    else:
        count = 1

    if count > 20:
        return {
            "reply": "I can add up to 20 of one dish at a time. Please split the quantity.",
            "tool_calls": [],
            "needs_clarification": True
        }

    # Cuisine
    cuisine = None

    for c in (
        "South Indian",
        "North Indian",
        "Chinese",
        "Italian",
        "Continental",
        "Andhra",
        "Mexican"
    ):
        if c.lower() in low:
            cuisine = c
            break

    spicy = (
        4
        if any(w in low for w in ("spicy", "hot", "extra masala"))
        else None
    )

    # Search restaurants
    rs = search_restaurants(
        u,
        cuisine,
        max_price=budget,
        min_rating=0,
        max_eta=120,
        spice_level=spicy
    )

    stopwords = {
        "please", "under", "with", "without", "something",
        "order", "want", "food", "dinner", "lunch",
        "breakfast", "arrives", "minutes", "vegetarian",
        "jain", "allergic", "peanuts", "peanut", "dairy",
        "gluten", "soy", "shellfish", "egg", "spicy",
        "light", "two", "from", "whatever", "recommend",
        "house", "spice", "that", "free", "chinese",
        "south", "north", "indian", "italian",
        "continental", "mexican", "andhra", "they"
    }

    keywords = [
        w[:-1] if w.endswith("s") and len(w) > 4 else w
        for w in re.findall(r"[a-z]+", low)
        if len(w) > 3 and w not in stopwords
    ]

    restaurant_mentioned = any(
        r["name"].lower() in low for r in rs
    )

    dessert_request = "dessert" in low or "sweet" in low

    dessert_terms = (
        "gulab",
        "brownie",
        "rasmalai",
        "laddu",
        "halwa",
        "kulfi",
        "kheer"
    )

    candidates = []

    for r in rs[:12]:

        selected_restaurant = r["name"].lower() in low

        for d in menu(u, r["id"]):

            if (
                d["available"]
                and d["price"] <= budget
                and (not spicy or d["spice_level"] >= spicy)
            ):

                name = d["name"].lower()

                score = sum(
                    1 for w in keywords if w in name
                )

                if (
                    (dessert_request and any(
                        term in name for term in dessert_terms
                    ))
                    or selected_restaurant
                    or not keywords
                    or score
                ):
                    candidates.append((score, r, d))

    candidates.sort(
        key=lambda x: (
            -x[0],
            x[2]["price"],
            -x[2]["rating"]
        )
    )

    if not candidates:

        alternatives = []

        for r in rs[:8]:

            for d in menu(u, r["id"]):

                if d["available"] and d["price"] <= budget:
                    alternatives.append((r, d))

        alternatives = alternatives[:3]

        if alternatives:

            names = ", ".join(
                d["name"] for _, d in alternatives
            )

            return {
                "reply": f"I can't safely match the exact item you asked for, but I found these profile-safe alternatives: {names}. Would you like me to add one?",
                "tool_calls": ["search_restaurants", "get_menu"],
                "needs_clarification": True,
                "alternatives": [
                    {"restaurant": r["name"], "dish": d}
                    for r, d in alternatives
                ]
            }

        return {
            "reply": "I couldn't find a safe matching dish in the selected city. Would you like to try another cuisine or city?",
            "tool_calls": ["search_restaurants", "get_menu"],
            "needs_clarification": True
        }

    score, r, d = candidates[0]

    add(u, d["id"], count)

    cart = view_cart(u)

    return {
        "reply": f"I found {d['name']} at {r['name']} for ₹{d['price']} each. I've added {count} to your cart. Total: ₹{cart['total']}. Please review the cart; I won't place the order until you preview and confirm.",
        "tool_calls": [
            "search_restaurants",
            "get_menu",
            "add_to_cart",
            "view_cart"
        ],
        "suggestion": {
            "restaurant": r["name"],
            "dish": d
        },
        "cart": cart
    }


# ---------------- HEALTH CHECK ----------------

@app.get("/api/health")
def health():

    with session() as s:

        return {
            "status": "ok",
            "restaurants": len(
                s.exec(select(Restaurant)).all()
            ),
            "dishes": len(
                s.exec(select(Dish)).all()
            )
        }
