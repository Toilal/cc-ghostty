# Brewly API

HTTP API behind the Brewly coffee ordering app. Python 3.11+, standard library only.

```sh
python3 -m brewly_api         # serves on http://localhost:8000
python3 -m unittest           # tests
```

| Method | Path            | Description              |
|--------|-----------------|--------------------------|
| GET    | `/menu`         | drinks and their prices  |
| POST   | `/orders`       | place an order           |
| GET    | `/orders/{id}`  | order status             |
