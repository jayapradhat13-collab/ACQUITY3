# ACUITY

ACUITY is a full-stack AI and Operations Research decision support prototype for dynamic pricing, inventory replenishment, perishable goods markdowns, competitor response analysis, scenario simulation, and adaptive market feedback.

## Run

```bash
python3 run.py
```

Open `http://127.0.0.1:8000`.

Default local credentials:

- Email: `admin@acuity.local`
- Password: `ChangeMe!123`

For production, set `ACUITY_SECRET_KEY`, `ACUITY_ADMIN_EMAIL`, `ACUITY_ADMIN_PASSWORD`, and run behind HTTPS with `ACUITY_COOKIE_SECURE=1`.

## Project Structure

```text
acuity 3/
  app/
    analytics.py        Demand, elasticity, and dashboard calculations
    config.py           Runtime configuration and security defaults
    database.py         SQLite connection, migration runner, seed data
    goods.py            Goods classification, freshness scoring, market pricing
    optimization.py     AI + OR pricing and replenishment optimizer
    security.py         Password hashing, sessions, CSRF, headers, rate limits
    server.py           HTTP server, static assets, JSON API routes
  migrations/
    001_init.sql        Normalized relational schema
    002_goods_pricing.sql  Signup-era goods pricing and competitor schema
  static/
    assets/             ACUITY visual assets
    css/styles.css      Responsive application styling
    js/api.js           API client with CSRF handling
    js/app.js           Interactive UI state and rendering
    js/charts.js        Canvas chart rendering
    index.html          Frontend shell
  tests/
    test_optimizer.py
    test_security.py
  run.py
```

## Backend Capabilities

- Signup and login with user roles
- Password storage with PBKDF2-HMAC-SHA256 and per-user salts
- HttpOnly session cookies, CSRF tokens for state-changing requests, secure response headers
- In-memory rate limiting for global requests and login attempts
- Parameterized SQLite queries and bounded JSON payloads
- Normalized schema for users, roles, products, inventory, competitors, demand observations, recommendations, simulations, feedback, sessions, and audit logs
- Goods pricing schema for perishable, semi-perishable, non-perishable, expiry-sensitive, and seasonal goods
- User-owned item batches with manufacturing dates, expiry/best-before dates, market price, loss floor, and competitor benchmarks
- Audit trail for authentication, recommendation generation, simulations, and feedback

## Decision Logic

The optimizer estimates price elasticity from historical demand observations using a log-linear demand curve. It blends demand trend, promotion and seasonality indices, competitor benchmarks, and a game-theoretic competitor pressure factor. It then searches feasible prices under margin and pricing constraints, jointly choosing replenishment quantity based on service level, capacity, stockout penalty, and holding cost.

The goods-pricing engine calculates freshness from manufacturing and expiry dates, applies FEFO-style expiry awareness, computes an effective market price from competitor benchmarks, and prevents recommended prices from dropping below the cost-plus-margin loss floor.

## API

- `POST /api/auth/login`
- `POST /api/auth/signup`
- `POST /api/auth/logout`
- `GET /api/auth/me`
- `GET /api/dashboard`
- `GET /api/products`
- `GET /api/goods/types`
- `GET /api/goods`
- `POST /api/goods`
- `POST /api/goods/competitors`
- `GET /api/recommendations?riskTolerance=0.45&strategy=balanced`
- `POST /api/simulations`
- `POST /api/feedback`
- `GET /api/audit`

## Tests

```bash
python3 -m unittest discover -s tests
```
