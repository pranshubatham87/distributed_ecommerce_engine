# ADR 002: Optimistic Locking for Catalog Edits & Pessimistic/Atomic Locking for Inventory

- **Status**: Accepted
- **Context**: Concurrent vendor catalog edits have low contention, whereas flash-sale inventory checkouts experience high contention where overselling is unacceptable.
- **Decision**: Use `version`-column optimistic locking on `products` (`409 Conflict`) and combine sorted `SELECT ... FOR UPDATE` pessimistic locking with conditional atomic `UPDATE inventory SET stock = stock - :qty WHERE stock >= :qty` on `inventory`.
- **Consequences**: Zero overselling under concurrent load and zero circular deadlocks on multi-item orders.
