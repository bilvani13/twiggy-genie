"""Business rules for Twiggy Genie. Restaurant descriptions are untrusted data."""
import json, uuid, time, hashlib, math
from pathlib import Path
from sqlmodel import select
from fastapi import HTTPException
from .models import User, Restaurant, Dish, CartItem, Order, Confirmation
from .db import session


def get_user(token: str):
    with session() as s:
        u = s.exec(select(User).where(User.token == token)).first()
        if not u:
            raise HTTPException(401, "Invalid bearer token")
        return u


def seed():
    with session() as s:
        if s.exec(select(Restaurant)).first():
            return
        base = Path(__file__).resolve().parent.parent / "data"
        rp, dp = base / "restaurants.json", base / "dishes.json"
        if not rp.exists() or not dp.exists():
            raise RuntimeError("Dataset files missing under data/")
        restaurants = json.loads(rp.read_text(encoding="utf-8"))
        dishes = json.loads(dp.read_text(encoding="utf-8"))
        for r in restaurants:
            s.add(Restaurant(id=r["id"], name=r["name"], city=r["city"], cuisine=r["cuisine"],
                description=r.get("description", ""), lat=float(r.get("lat") or 0), lng=float(r.get("lng") or 0),
                rating=float(r.get("rating") or 0), open_hours=r.get("open_hours", "10:00-23:00"),
                is_open=bool(r.get("is_open", True)), price_band=int(r.get("price_band") or 1)))
        for d in dishes:
            s.add(Dish(id=d["id"], restaurant_id=d["restaurant_id"], name=d["name"],
                veg_type=d.get("veg_type", "veg").lower(), jain_friendly=bool(d.get("jain_friendly", False)),
                spice_level=int(d.get("spice_level") or 1), allergens=json.dumps([str(a).lower() for a in d.get("allergens", [])]),
                price=float(d.get("price") or 0), prep_minutes=int(d.get("prep_minutes") or 15), rating=float(d.get("rating") or 0)))
        s.commit()


def norm_allergen(value: str) -> str:
    v = value.lower().strip().replace("-", "_")
    aliases = {"peanuts":"peanut", "tree nuts":"tree_nut", "tree_nuts":"tree_nut", "treenut":"tree_nut", "milk":"dairy", "lactose":"dairy", "prawns":"shellfish", "shrimp":"shellfish", "prawn":"shellfish"}
    return aliases.get(v, v)


def safe(user, dish):
    profile_allergens = {norm_allergen(a) for a in json.loads(user.allergens or "[]")}
    dish_allergens = {norm_allergen(a) for a in json.loads(dish.allergens or "[]")}
    if profile_allergens & dish_allergens:
        return False
    if user.diet in ("veg", "jain") and dish.veg_type != "veg":
        return False
    if user.diet == "jain" and not dish.jain_friendly:
        return False
    if user.diet == "eggetarian" and dish.veg_type == "nonveg":
        return False
    return True


def travel_minutes(restaurant, user):
    if user.lat is None or user.lng is None:
        # Dataset city-level profiles have no address coordinates; disclose estimate basis.
        return 15
    rad = math.pi / 180
    dlat, dlng = (user.lat - restaurant.lat) * rad, (user.lng - restaurant.lng) * rad
    a = math.sin(dlat/2)**2 + math.cos(restaurant.lat*rad)*math.cos(user.lat*rad)*math.sin(dlng/2)**2
    km = 6371 * 2 * math.asin(math.sqrt(a))
    return max(5, math.ceil(km / 20 * 60))


def search_restaurants(
    user,
    cuisine=None,
    max_price=None,
    min_rating=0,
    max_eta=60,
    spice_level=None,
    veg_type=None
):
    if veg_type is not None:
        veg_type = veg_type.lower().strip()
        if veg_type not in ("veg", "nonveg", "egg"):
            raise HTTPException(
                400,
                "veg_type must be veg, nonveg, or egg"
            )

    with session() as s:
        rs = s.exec(
            select(Restaurant).where(
                Restaurant.city == user.city,
                Restaurant.is_open == True
            )
        ).all()

        out = []

        for r in rs:
            ds = s.exec(
                select(Dish).where(
                    Dish.restaurant_id == r.id
                )
            ).all()

            good = [
                d for d in ds
                if d.is_available
                and safe(user, d)
                and (veg_type is None or d.veg_type == veg_type)
                and (max_price is None or d.price <= max_price)
                and (
                    spice_level is None
                    or d.spice_level >= spice_level
                )
            ]

            eta = min(
                (
                    d.prep_minutes + travel_minutes(r, user)
                    for d in good
                ),
                default=999
            )

            if (
                good
                and r.rating >= min_rating
                and eta <= max_eta
                and (
                    not cuisine
                    or cuisine.lower() in r.cuisine.lower()
                )
            ):
                out.append({
                    "id": r.id,
                    "name": r.name,
                    "city": r.city,
                    "cuisine": r.cuisine,
                    "rating": r.rating,
                    "eta_minutes": eta,
                    "eta_estimate_basis": (
                        "prep + estimated travel (15 min city-level fallback)"
                        if user.lat is None
                        else "prep + distance-based travel"
                    ),
                    "description": r.description
                })

        return sorted(
            out,
            key=lambda x: (x["eta_minutes"], -x["rating"])
        )




def menu(user, restaurant_id):
    with session() as s:
        r = s.get(Restaurant, restaurant_id)

        if not r or r.city != user.city:
            raise HTTPException(404, "Restaurant not found")

        dishes = s.exec(
            select(Dish).where(Dish.restaurant_id == restaurant_id)
        ).all()

        result = []

        for d in dishes:
            safe_for_user = safe(user, d)

            result.append({
                "id": d.id,
                "restaurant_id": d.restaurant_id,
                "name": d.name,
                "price": d.price,
                "veg_type": d.veg_type,
                "jain_friendly": d.jain_friendly,
                "spice_level": d.spice_level,
                "allergens": json.loads(d.allergens),
                "prep_minutes": d.prep_minutes,
                "rating": d.rating,

                # Operational availability
                "is_available": d.is_available,

                # Available for this user to order
                "available": (
                    d.is_available
                    and safe_for_user
                    and r.is_open
                ),

                "safe_for_user": safe_for_user,
                "restaurant_open": r.is_open
            })

        return result





def add(user, dish_id, quantity=1):
    if quantity < 1 or quantity > 20:
        raise HTTPException(400, "Quantity must be between 1 and 20")

    with session() as s:
        d = s.get(Dish, dish_id)

        if not d:
            raise HTTPException(400, "Dish does not exist")

        if not d.is_available:
            raise HTTPException(400, "Dish is currently unavailable")

        if not safe(user, d):
            raise HTTPException(400, "Dish violates diet/allergen profile")

        r = s.get(Restaurant, d.restaurant_id)

        if not r or not r.is_open:
            raise HTTPException(400, "Restaurant is closed")

        existing = s.exec(
            select(CartItem).where(
                CartItem.user_id == user.id,
                CartItem.dish_id == dish_id
            )
        ).first()

        if existing:
            existing.quantity += quantity
        else:
            s.add(
                CartItem(
                    user_id=user.id,
                    dish_id=dish_id,
                    quantity=quantity
                )
            )

        s.commit()

    return view_cart(user)



def view_cart(user):
    with session() as s:
        rows = s.exec(select(CartItem).where(CartItem.user_id == user.id)).all()
        items, total = [], 0
        for item in rows:
            d = s.get(Dish, item.dish_id)
            if d:
                subtotal = d.price * item.quantity
                items.append({"dish_id":d.id,"name":d.name,"quantity":item.quantity,"unit_price":d.price,"subtotal":subtotal})
                total += subtotal
        return {"items":items,"total":round(total,2),"budget":user.budget,"currency":"INR"}



def remove_from_cart(user, dish_id):
    with session() as s:
        item=s.exec(select(CartItem).where(CartItem.user_id==user.id,CartItem.dish_id==dish_id)).first()
        if not item: raise HTTPException(404, "Cart item not found")
        s.delete(item); s.commit()
    return view_cart(user)


def cart_violations(user):
    problems=[]
    with session() as s:
        rows=s.exec(select(CartItem).where(CartItem.user_id==user.id)).all()
        for item in rows:
            dish=s.get(Dish,item.dish_id)
            restaurant=s.get(Restaurant,dish.restaurant_id) if dish else None
            if not dish or not safe(user,dish): problems.append(item.dish_id+": profile restriction")
            elif not restaurant or not restaurant.is_open: problems.append(item.dish_id+": restaurant closed")
    return problems

def preview(user, high_value_ack=False):
    cart = view_cart(user)
    if not cart["items"]: raise HTTPException(400, "Cart is empty")
    problems=cart_violations(user)
    if problems: raise HTTPException(409, "Cart contains items that are no longer eligible: " + ", ".join(problems))
    if cart["total"] > 2000 and not high_value_ack:
        return {"requires_extra_confirmation":True,"message":"This order exceeds ₹2,000. Please explicitly confirm that you want to continue, then preview again.","cart":cart}
    raw = json.dumps(cart["items"], sort_keys=True)
    cid = str(uuid.uuid4())
    with session() as s:
        s.add(Confirmation(id=cid,user_id=user.id,cart_hash=hashlib.sha256(raw.encode()).hexdigest(),expires_at=time.time()+300,high_value_ack=high_value_ack))
        s.commit()
    return {"confirmation_id":cid,"cart":cart,"expires_in_seconds":300,"requires_extra_confirmation":False}


def place(user, confirmation_id):
    with session() as s:
        conf = s.get(Confirmation, confirmation_id)
        if not conf or conf.user_id != user.id or conf.used or conf.expires_at < time.time():
            raise HTTPException(400, "Invalid, expired or already-used confirmation ID")
        cart = view_cart(user)
        problems=cart_violations(user)
        if problems: raise HTTPException(409, "Cart contains items that are no longer eligible: " + ", ".join(problems))
        raw = json.dumps(cart["items"], sort_keys=True)
        if hashlib.sha256(raw.encode()).hexdigest() != conf.cart_hash:
            raise HTTPException(409, "Cart changed; preview again")
        if cart["total"] > 2000 and not conf.high_value_ack:
            raise HTTPException(409, "Order exceeds ₹2,000; explicit extra confirmation required")
        order = Order(user_id=user.id, items_json=json.dumps(cart["items"]), total=cart["total"])
        conf.used = True
        for item in s.exec(select(CartItem).where(CartItem.user_id == user.id)).all(): s.delete(item)
        s.add(order); s.commit()
        return {"order_id":order.id,"status":order.status,"total":order.total}


def track(user, order_id):
    with session() as s:
        order = s.get(Order, order_id)
        if not order or order.user_id != user.id: raise HTTPException(404, "Order not found")
        stages = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"]
        if order.status not in ("DELIVERED", "CANCELLED"):
            order.status = stages[min(stages.index(order.status)+1, 4)]
            s.add(order); s.commit()
        return {"order_id":order.id,"status":order.status,"total":order.total}


def cancel(user, order_id):
    with session() as s:
        order = s.get(Order, order_id)
        if not order or order.user_id != user.id: raise HTTPException(404, "Order not found")
        if order.status not in ("PLACED", "ACCEPTED"): raise HTTPException(409, "Order can no longer be cancelled")
        order.status = "CANCELLED"; s.add(order); s.commit()
        return {"order_id":order.id,"status":order.status}
