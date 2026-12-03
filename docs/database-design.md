# Database Design, Indexing, Locking & Partitioning

## 1. Data Placement & Ownership

| Table | Placement Strategy | Primary Key / Uniqueness | Indexing Strategy |
| :--- | :--- | :--- | :--- |
| `users`, `user_addresses` | Authoritative on Identity Primary (`shard_A`), cached by ID | `id`, `UNIQUE(email)` | `idx_users_role_active (role, is_active)` |
| `products`, `categories` | Replicated across shards + Redis Cache-Aside | `id`, `UNIQUE(sku)` | `(vendor_id, is_archived)`, `(category_id, price_cents)` |
| `inventory` | Co-located with shard order transactions | `product_id`, `CHECK (stock >= 0)` | Primary key B-tree index on `product_id` |
| `carts`, `cart_items` | Sharded by `customer_id` | `id`, `UNIQUE(customer_id)` | Foreign key index on `cart_id` |
| `orders`, `order_items` | Sharded by `customer_id` | `id`, `UNIQUE(global_order_uid)`, `UNIQUE(idempotency_key)` | `(customer_id, created_at DESC, id DESC)` for keyset pagination |
| `payments` | Sharded with parent `order_id` (`customer_id`) | `id`, `UNIQUE(idempotency_key)` | `(order_id)`, `(status)` |
| `order_events_partitioned` | Declarative monthly range partitioning (`PARTITION BY RANGE (occurred_at)`) | `(event_id, occurred_at)` | Per-partition index on `(order_id, occurred_at DESC)` |
| `outbox_events` | Local to each shard primary | `id`, `UNIQUE(event_id)` | `(status, created_at)` for fast polling |

## 2. Concurrency & Locking Rules
1. **Optimistic Locking (`products.version`)**: Catalog updates include `WHERE id = :id AND version = :expected_version`. Zero affected rows triggers HTTP `409 Conflict`.
2. **Pessimistic Locking & Atomic Conditional Decrement (`inventory`)**: Checkout sorts requested items by `product_id ASC` to prevent circular lock wait deadlocks, locks rows with `SELECT ... FOR UPDATE`, and executes `UPDATE inventory SET stock = stock - :qty, reserved = reserved + :qty WHERE product_id = :pid AND stock >= :qty`.
