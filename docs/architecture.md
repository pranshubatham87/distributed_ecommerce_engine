# System Architecture — Distributed Commerce Engine

## 1. Architectural Overview & Service Boundaries

The Distributed Commerce Engine starts as a **modular monolith** with strict domain boundaries and centralized database routing (`app/database/router.py`). Business services never directly instantiate database connections or pick arbitrary replicas; all persistence passes through `DatabaseRouter` and `atomic_write_transaction` / `read_only_session`.

```
                        +---------------------------------------+
                        |   React + TypeScript Frontend SPA     |
                        |   (Customer · Vendor · Admin Views)   |
                        +-------------------+-------------------+
                                            |
                                            v
                        +---------------------------------------+
                        |     Nginx Reverse Proxy / LB          |
                        +---------+-------------------+---------+
                                  |                   |
                                  v                   v
                        +-----------------+ +-----------------+
                        | FastAPI Node 1  | | FastAPI Node 2  |
                        |  Domain Modules | |  Domain Modules |
                        |  DatabaseRouter | |  DatabaseRouter |
                        +----+--------+---+ +---+--------+----+
                             |        |         |        |
              +--------------+        |         |        +--------------+
              | (Shard A Routing)     |         |     (Shard B Routing) |
              v                       v         v                       v
    +-------------------+   +-------------------+   +-------------------+
    |  Shard A Group    |   |  Redis Cache &    |   |  Shard B Group    |
    |  - Primary A (RW) |   |  RabbitMQ Broker  |   |  - Primary B (RW) |
    |  - Replica A1 (RO)|   |  - Outbox Workers |   |  - Replica B1 (RO)|
    |  - Replica A2 (RO)|   |  - Reconciler     |   |  - Replica B2 (RO)|
    +-------------------+   +-------------------+   +-------------------+
```

## 2. Role-Based Domain Services

| Role | Logical Backend Services | Ownership Enforcement |
| :--- | :--- | :--- |
| **Guest** | Public Catalog, Search, Identity, Session | Read-only public catalog + token issuance |
| **Customer** | Profile, Cart, Checkout, Order, Inventory Reservation, Payment, Review, Notification | Server-side verification that `order.customer_id == actor.user_id` |
| **Vendor** | Vendor Account, Product Management, Inventory Management, Vendor Order, Fulfilment, Sales Reporting | Server-side verification that `product.vendor_id == actor.vendor_id` |
| **Administrator** | User Administration, Vendor Approval, Catalog Moderation, Order Operations, Payment Reconciliation, Audit | Restricted to `role == 'admin'`; every mutating action appends to `audit_logs` |
| **Internal Operators** | Outbox Publisher, Idempotent Consumer, Reconciliation Worker, Shard Manager, Replica Monitor | Protected by `X-Internal-Token` and network isolation |
