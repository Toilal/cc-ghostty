from dataclasses import dataclass


@dataclass(frozen=True)
class Drink:
    id: str
    name: str
    price_cents: int


MENU = [
    Drink("espresso", "Espresso", 250),
    Drink("flat-white", "Flat white", 380),
    Drink("cappuccino", "Cappuccino", 360),
    Drink("cold-brew", "Cold brew", 420),
    Drink("matcha-latte", "Matcha latte", 450),
]

BY_ID = {drink.id: drink for drink in MENU}
