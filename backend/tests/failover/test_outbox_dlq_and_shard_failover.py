import pytest
from app.core.errors import ShardUnavailableError
from app.database.router import db_router
from app.database.transactions import atomic_write_transaction
from app.domains.catalog.schemas import ProductCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutItemInput
from app.domains.orders.service import OrderService
from app.messaging.publisher import broker, outbox_publisher
from app.workers.email_worker import email_worker_consumer


def test_outbox_publication_and_idempotent_consumer_deduplication(isolated_cluster):
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(sku="OUTBOX-01", name="Event Driven Item", price_cents=1500, initial_stock=10),
    )
    OrderService.create_order_checkout(
        customer_id=1001,
        req=CheckoutCreateRequest(
            idempotency_key="outbox-ord-1",
            items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
        ),
    )

    with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
        stats = outbox_publisher.publish_pending_batch(routed.session)
        assert stats["published"] == 1

    messages = broker.drain_queue("OrderCreated")
    assert len(messages) == 1
    envelope = messages[0]

    # First delivery processes cleanly; second duplicate delivery is ignored idempotently
    with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
        status_1 = email_worker_consumer.process_event(routed.session, envelope)
        status_2 = email_worker_consumer.process_event(routed.session, envelope)
        assert status_1 == "PROCESSED"
        assert status_2 == "DUPLICATE_IGNORED"


def test_primary_outage_raises_shard_unavailable_for_writes(isolated_cluster):
    db_router.set_primary_health("shard_B", False)

    with pytest.raises(ShardUnavailableError):
        OrderService.create_order_checkout(
            customer_id=1002,  # Customer 1002 maps to shard_B
            req=CheckoutCreateRequest(
                idempotency_key="failover-ord-b",
                items=[CheckoutItemInput(product_id=1, quantity=1)],
            ),
        )
