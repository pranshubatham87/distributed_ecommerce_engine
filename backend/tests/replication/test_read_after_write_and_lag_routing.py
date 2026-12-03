from app.database.replicas import replica_registry
from app.domains.catalog.schemas import ProductCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutItemInput
from app.domains.orders.service import OrderService


def test_read_after_write_consistency_routes_to_primary(isolated_cluster):
    """
    Acceptance Test (Section 6.4):
    When a customer creates an order and immediately fetches it, the read router
    must route to the authoritative shard primary within the consistency window
    so a lagging replica cannot make the newly created order appear missing.
    """
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="RAW-01", name="Consistent Router Switch", price_cents=4000, initial_stock=20),
    )
    created = OrderService.create_order_checkout(
        customer_id=1001,
        req=CheckoutCreateRequest(
            idempotency_key="raw-order-01",
            items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
        ),
    )

    fetched = OrderService.get_customer_order(customer_id=1001, order_id=created["id"])
    assert fetched["global_order_uid"] == created["global_order_uid"]
    assert fetched["routed_node"] == "primary"


def test_lagging_or_unhealthy_replicas_fallback_to_primary(isolated_cluster):
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="LAG-01", name="Replica Test Sensor", price_cents=2500, initial_stock=15),
    )

    # Mark Replica 1 as lagging (10 MB lag) and Replica 2 as unhealthy
    replica_registry.update_replica_telemetry(
        "shard_A", "shard_A_replica_1", healthy=True, lag_bytes=10_000_000, lag_seconds=9.5
    )
    replica_registry.update_replica_telemetry(
        "shard_A", "shard_A_replica_2", healthy=False, lag_bytes=0, lag_seconds=0.0
    )

    # Clear cache so get_product hits the database router
    from app.domains.catalog.repository import product_cache
    product_cache.clear()

    fetched = CatalogService.get_product(prod["id"])
    assert fetched["routed_node"] == "primary"
