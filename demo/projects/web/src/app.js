const API = "http://localhost:8000";
const cart = new Map();

const euros = (cents) => `${(cents / 100).toFixed(2)} €`;

async function loadMenu() {
  const drinks = await (await fetch(`${API}/menu`)).json();
  const list = document.querySelector("#menu");
  for (const drink of drinks) {
    const item = document.createElement("li");
    item.innerHTML = `<span>${drink.name}</span><span>${euros(drink.price_cents)}</span>`;
    const add = document.createElement("button");
    add.className = "btn";
    add.textContent = "+";
    add.onclick = () => addToCart(drink);
    item.append(add);
    list.append(item);
  }
}

function addToCart(drink) {
  const line = cart.get(drink.id) ?? { drink, quantity: 0 };
  line.quantity += 1;
  cart.set(drink.id, line);
  renderCart();
}

function renderCart() {
  const items = document.querySelector("#cart-items");
  items.replaceChildren(
    ...[...cart.values()].map(({ drink, quantity }) => {
      const li = document.createElement("li");
      li.textContent = `${quantity} × ${drink.name}`;
      return li;
    }),
  );
  const total = [...cart.values()].reduce((sum, l) => sum + l.drink.price_cents * l.quantity, 0);
  document.querySelector("#total").textContent = euros(total);
}

async function checkout() {
  const items = Object.fromEntries([...cart].map(([id, line]) => [id, line.quantity]));
  const response = await fetch(`${API}/orders`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ items }),
  });
  const order = await response.json();
  alert(`Order #${order.id} received: ${euros(order.total_cents)}`);
  cart.clear();
  renderCart();
}

document.querySelector("#checkout").onclick = checkout;
loadMenu();
