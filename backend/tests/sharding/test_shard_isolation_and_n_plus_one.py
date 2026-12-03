from app.database.connection import connection_manager
from app.database.transactions import read_only_session
from app.domains.catalog.schemas import ProductCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.orders.models import OrderModel
from app.domains.orders.repository import OrderRepository
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutItemInput
from app.domains.orders.service import OrderService
from sqlalchemy import select


def test_customer_orders_isolated_across_shards_and_scatter_gather_merges(isolated_cluster):
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="SHARD-ISO-01", name="Distributed Node Server", price_cents=50000, initial_stock=50),
    )

    # Customer 1001 -> shard_A; Customer 1002 -> shard_B
    ord_a = OrderService.create_order_checkout(
        customer_id=1001,
        req=CheckoutCreateRequest(
            idempotency_key="shard-a-order-1",
            items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
        ),
    )
    ord_b = OrderService.create_order_checkout(
        customer_id=1002,
        req=CheckoutCreateRequest(
            idempotency_key="shard-b-order-1",
            items=[CheckoutItemInput(product_id=prod["id"], quantity=2)],
        ),
    )

    assert ord_a["shard_id"] == "shard_A"
    assert ord_b["shard_id"] == "shard_B"

    # Verify physical shard isolation
    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as s_a:
        customers_in_a = [o.customer_id for o in s_a.session.scalars(select(OrderModel)).all()]
        assert 1001 in customers_in_a
        assert 1002 not in customers_in_a

    with read_only_session(explicit_shard_id="shard_B", force_primary=True) as s_b:
        customers_in_b = [o.customer_id for o in s_b.session.scalars(select(OrderModel)).all()]
        assert 1002 in customers_in_b
        assert 1001 not in customers_in_b

    # Verify cross-shard scatter-gather merge
    merged = OrderService.search_all_shards_orders()
    assert merged["total"] == 2


def test_n_plus_one_query_elimination_on_100_orders(isolated_cluster):
    """
    Acceptance Test (Section 6.1):
    Retrieving 100 orders with their items must NOT issue 101 individual relationship queries.
    With `selectinload`, SQLAlchemy issues 2 queries total (1 for orders + 1 batched IN query for items).
    """
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="NPLUS1-01", name="Batch Query Item", price_cents=100, initial_stock=500),
    )
    for i in range(100):
        OrderService.create_order_checkout(
            customer_id=1001,
            req=CheckoutCreateRequest(
                idempotency_key=f"bulk-ord-{i}",
                items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
            ),
        )

    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
        # 1. Measure naive N+1 loading
        connection_manager.reset_query_counter()
        naive_res = OrderRepository.list_orders_naive_n_plus_one(routed.session, customer_id=1001, limit=100)
        naive_queries = connection_manager.query_counter
        assert len(naive_res) == 100
        assert naive_queries >= 101

        # 2. Measure eager batched loading (`selectinload`)
        routed.session.expire_all()
        connection_manager.reset_query_counter()
        eager_orders = OrderRepository.list_orders_eager(routed.session, customer_id=1001, limit=100)
        total_items = sum(len(o.items) for o in eager_orders)
        eager_queries = connection_manager.query_counter

        assert len(eager_orders) == 100
        assert total_items == 100
        assert eager_queries <= 3  # Strictly bounded (2 SELECT statements), orders of magnitude below 101

import pytest
from app.core.errors import DomainError
from app.database.partitions import partition_manager
from app.domains.orders.saga import CrossShardCheckoutSaga


def test_cross_shard_saga_compensates_on_partial_failure(isolated_cluster):
    """
    Acceptance Test (Section 6.3 & 6.5):
    When an order spans Shard A and Shard B and the Shard B reservation fails due to
    insufficient stock, the Saga orchestrator must automatically release the reservation
    made on Shard A so stock on Shard A is restored to its original value.
    """
    p1 = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="SAGA-P1", name="Shard A Item", price_cents=1000, initial_stock=5),
    )
    p2 = CatalogService.create_product(
        vendor_id=2,
        req=ProductCreateRequest(sku="SAGA-P2", name="Shard B Scarce Item", price_cents=2000, initial_stock=1),
    )

    # Request 2 units of p1 on shard_A (succeeds) and 5 units of p2 on shard_B (fails -> triggers compensation)
    with pytest.raises(DomainError) as exc_info:
        CrossShardCheckoutSaga.execute_cross_shard_reservation(
            order_uid="ord_saga_test_001",
            shard_items_map={
                "shard_A": [{"product_id": p1["id"], "quantity": 2}],
                "shard_B": [{"product_id": p2["id"], "quantity": 5}],
            },
        )
    assert exc_info.value.code == "CROSS_SHARD_SAGA_COMPENSATED"
    assert "shard_A" in exc_info.value.details["compensated_shards"]

    # Verify Shard A stock was restored back to 5
    assert CatalogService.get_product(p1["id"])["stock"] == 5


def test_monthly_table_partition_pruning_and_missing_partition_guard(isolated_cluster):
    """
    Acceptance Test (Section 6.6):
    Verifies future partition creation, partition pruning on date-range queries,
    and missing-partition error handling.
    """
    created = partition_manager.ensure_future_partitions(["2027-01", "2027-02"])
    assert "2027-01" in created

    with pytest.raises(DomainError) as exc_info:
        partition_manager.validate_partition_exists("2099-12")
    assert exc_info.value.code == "MISSING_TABLE_PARTITION"

    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
        pruned = partition_manager.query_with_partition_pruning(
            routed.session, start_month="2026-10", end_month="2026-11"
        )
        assert pruned["pruned_partitions_scanned"] == ["2026-10", "2026-11"]
        assert pruned["total_partitions_skipped"] >= 2
