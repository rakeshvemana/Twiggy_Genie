"""Every service, built once per application and shared by REST and MCP."""

from __future__ import annotations

from dataclasses import dataclass

from app.services.accounts import AccountService
from app.services.carts import CartService
from app.services.catalogue import CatalogueService
from app.services.context import ServiceContext
from app.services.orders import OrderService


@dataclass(frozen=True)
class Services:
    accounts: AccountService
    catalogue: CatalogueService
    carts: CartService
    orders: OrderService

    @classmethod
    def build(cls, context: ServiceContext) -> Services:
        return cls(
            AccountService(context),
            CatalogueService(context),
            CartService(context),
            OrderService(context),
        )
