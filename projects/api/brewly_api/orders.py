import itertools
from dataclasses import dataclass, field

from .menu import BY_ID

_ids = itertools.count(1)


@dataclass
class Order:
    id: int
    items: dict[str, int]
    status: str = "received"
    total_cents: int = field(init=False)

    def __post_init__(self) -> None:
        self.total_cents = sum(BY_ID[drink_id].price_cents for drink_id in self.items)


ORDERS: dict[int, Order] = {}


def place(items: dict[str, int]) -> Order:
    unknown = set(items) - set(BY_ID)
    if unknown:
        raise ValueError(f"unknown drinks: {', '.join(sorted(unknown))}")
    order = Order(next(_ids), items)
    ORDERS[order.id] = order
    return order
