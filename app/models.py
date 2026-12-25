from typing import Optional
from sqlmodel import SQLModel, Field
import uuid, time
class User(SQLModel, table=True):
    id: str=Field(default_factory=lambda:str(uuid.uuid4()),primary_key=True)
    token: str=Field(index=True,unique=True)
    email: Optional[str]=Field(default=None,index=True,unique=True)
    password_hash: Optional[str]=None
    diet: str="veg"
    allergens: str="[]"
    city: str="Hyderabad"
    budget: float=500
    address: str=""
    lat: Optional[float]=None
    lng: Optional[float]=None
class Restaurant(SQLModel, table=True):
    id: str=Field(primary_key=True)
    name: str
    cuisine: str="Indian"
    city: str="Hyderabad"
    description: str=""
    lat: float=0
    lng: float=0
    rating: float=0
    open_hours: str="10:00-23:00"
    is_open: bool=True
    price_band: int=1
class Dish(SQLModel, table=True):
    id: str = Field(primary_key=True)
    restaurant_id: str = Field(index=True)
    name: str
    veg_type: str = "veg"
    jain_friendly: bool = False
    spice_level: int = 1
    allergens: str = "[]"
    price: float = 0
    prep_minutes: int = 15
    rating: float = 0
    is_available: bool = True
class CartItem(SQLModel, table=True):
    id: Optional[int]=Field(default=None,primary_key=True)
    user_id: str=Field(index=True)
    dish_id: str
    quantity: int=1
class Order(SQLModel, table=True):
    id: str=Field(default_factory=lambda:str(uuid.uuid4()),primary_key=True)
    user_id: str=Field(index=True)
    items_json: str
    total: float
    status: str="PLACED"
    created_at: float=Field(default_factory=time.time)
class Confirmation(SQLModel, table=True):
    id: str=Field(primary_key=True)
    user_id: str=Field(index=True)
    cart_hash: str
    expires_at: float
    used: bool=False
    high_value_ack: bool=False
