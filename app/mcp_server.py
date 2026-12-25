
"""Twiggy Genie MCP server with database-backed HTTP Bearer authentication."""

import os
from dotenv import load_dotenv
from sqlmodel import select

from mcp.server.mcpserver import MCPServer
from mcp.server.auth.provider import AccessToken
from mcp.server.auth.settings import AuthSettings
from mcp.server.auth.middleware.auth_context import get_access_token

from .db import init_db, session
from .models import User
from .commerce import (
    search_restaurants as search_impl,
    menu,
    add,
    view_cart as cart_impl,
    preview,
    place,
    track,
    cancel,
    seed,
)

load_dotenv()


class DatabaseTokenVerifier:
    async def verify_token(self, token: str) -> AccessToken | None:
        with session() as s:
            user = s.exec(
                select(User).where(User.token == token)
            ).first()

            if not user:
                return None

            return AccessToken(
                token=token,
                client_id="twiggy-genie",
                subject=user.id,
                scopes=["twiggy"],
                claims={"user_id": user.id},
            )


mcp = MCPServer(
    name="Twiggy Genie",
    version="1.0.0",
    token_verifier=DatabaseTokenVerifier(),
   auth=AuthSettings(
    issuer_url="http://localhost:8001",
    resource_server_url=None,
    required_scopes=["twiggy"],
    validate_token_resource=False,
),
)


def current():
    access_token = get_access_token()

    if access_token is None or not access_token.subject:
        raise ValueError("Authentication required. Send a valid Bearer token.")

    with session() as s:
        user = s.exec(
            select(User).where(User.id == access_token.subject)
        ).first()

        if not user:
            raise ValueError("Authenticated user no longer exists.")

        return user


@mcp.tool()
def search_restaurants(
    cuisine: str = "",
    max_price: float = 500,
    min_rating: float = 0,
    max_eta: int = 60,
    spice_level: int | None = None,
    veg_type: str | None = None,
) -> list:
    return search_impl(
        current(),
        cuisine=cuisine or None,
        max_price=max_price,
        min_rating=min_rating,
        max_eta=max_eta,
        spice_level=spice_level,
        veg_type=veg_type,
    )


@mcp.tool()
def get_menu(restaurant_id: str) -> list:
    return menu(current(), restaurant_id)


@mcp.tool()
def add_to_cart(dish_id: str, quantity: int = 1) -> dict:
    return add(current(), dish_id, quantity)


@mcp.tool()
def view_cart() -> dict:
    return cart_impl(current())


@mcp.tool()
def preview_order(high_value_ack: bool = False) -> dict:
    return preview(current(), high_value_ack)


@mcp.tool()
def place_order(confirmation_id: str) -> dict:
    return place(current(), confirmation_id)


@mcp.tool()
def track_order(order_id: str) -> dict:
    return track(current(), order_id)


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    return cancel(current(), order_id)


if __name__ == "__main__":
    init_db()
    seed()

    mcp.run(
        transport="streamable-http",
        host=os.getenv("MCP_HOST", "0.0.0.0"),
        port=int(os.getenv("MCP_PORT", "8001")),
        stateless_http=True,
    )
