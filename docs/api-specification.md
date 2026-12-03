# API Specification (`/api/v1`)

All endpoints use `/api/v1` and return structured error envelopes containing `code`, `message`, `details`, and `request_id` (`X-Request-ID`).

## 1. Guest & Authentication Routes
- `POST /api/v1/auth/register` — Register customer, vendor, or administrator account
- `POST /api/v1/auth/login` — Authenticate and receive JWT access + refresh tokens
- `POST /api/v1/auth/refresh` — Exchange active refresh token for a new access token
- `POST /api/v1/auth/logout` — Revoke refresh token session
- `POST /api/v1/auth/forgot-password` — Generate password reset token
- `POST /api/v1/auth/reset-password` — Complete password reset
- `GET /api/v1/products` — Cursor-paginated product catalog (`?cursor=&limit=20&category_id=&vendor_id=`)
- `GET /api/v1/products/{product_id}` — Product detail (Redis cache-aside + stampede lock)
- `GET /api/v1/categories` — List product categories
- `GET /api/v1/vendors/{vendor_id}` — Public vendor storefront metadata
- `GET /api/v1/search?q=` — Catalog full-text search

## 2. Customer Routes
- `GET /api/v1/me` / `PATCH /api/v1/me` — View or update profile
- `GET /api/v1/me/addresses` / `POST /api/v1/me/addresses` — Manage shipping addresses
- `GET /api/v1/cart` / `POST /api/v1/cart/items` / `PATCH /api/v1/cart/items/{item_id}` / `DELETE /api/v1/cart/items/{item_id}` — Shard-local cart operations
- `POST /api/v1/checkout/quote` — Validate prices, stock, and line totals
- `POST /api/v1/checkout` — Idempotent ACID order creation + atomic stock reservation
- `GET /api/v1/orders` / `GET /api/v1/orders/{order_id}` — Read-after-write consistent order retrieval
- `POST /api/v1/orders/{order_id}/cancel` — Cancel order and atomically release reserved inventory
- `POST /api/v1/orders/{order_id}/payments` / `GET /api/v1/orders/{order_id}/payments` — Asynchronous payment initiation & history
- `POST /api/v1/reviews` — Submit verified product review
- `GET /api/v1/me/notifications` — Retrieve customer order/payment notifications

## 3. Vendor Routes
- `GET /api/v1/vendor/profile` / `PATCH /api/v1/vendor/profile`
- `POST /api/v1/vendor/products` / `GET /api/v1/vendor/products`
- `PATCH /api/v1/vendor/products/{product_id}` — Requires `expected_version` for optimistic locking (`409 Conflict` on mismatch)
- `DELETE /api/v1/vendor/products/{product_id}` — Archive product
- `GET /api/v1/vendor/inventory` / `PATCH /api/v1/vendor/inventory/{product_id}`
- `GET /api/v1/vendor/orders` / `GET /api/v1/vendor/orders/{order_id}`
- `POST /api/v1/vendor/orders/{order_id}/fulfilment` — Transition items through `PACKED`, `DISPATCHED`, `DELIVERED`
- `GET /api/v1/vendor/reports/sales` — Aggregated vendor revenue and delivery metrics

## 4. Administrator & Internal Routes
- `GET /api/v1/admin/users` / `PATCH /api/v1/admin/users/{user_id}/status`
- `GET /api/v1/admin/vendors/pending` / `POST /api/v1/admin/vendors/{vendor_id}/approve` / `POST /api/v1/admin/vendors/{vendor_id}/reject`
- `GET /api/v1/admin/products/flagged`
- `GET /api/v1/admin/orders` — Cross-shard scatter-gather order search
- `GET /api/v1/admin/payments/reconciliation` — List internal vs provider state mismatches
- `GET /api/v1/admin/audit-logs` / `GET /api/v1/admin/metrics/overview`
- `GET /api/v1/internal/health/live` / `GET /api/v1/internal/health/ready`
- `GET /api/v1/internal/db/shards` / `GET /api/v1/internal/db/replication`
- `POST /api/v1/internal/orders/{order_id}/reconcile`
- `GET /api/v1/internal/metrics` — Prometheus exposition format
