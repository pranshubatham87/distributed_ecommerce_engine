from concurrent.futures import ThreadPoolExecutor
import pytest
from app.core.errors import IdempotencyConflictError, InsufficientStockError, OptimisticLockConflictError
from app.domains.catalog.schemas import ProductCreateRequest, ProductUpdateRequest
from app.domains.catalog.service import CatalogService
from app.domains.orders.schemas import CheckoutCreateRequest, CheckoutItemInput
from app.domains.orders.service import OrderService


def test_optimistic_locking_prevents_lost_product_updates(isolated_cluster):
    prod = CatalogService.create_product(
        vendor_id=10,
        req=ProductCreateRequest(
            sku="OPT-LOCK-001",
            name="Precision Mechanical Keyboard",
            price_cents=12000,
            initial_stock=25,
        ),
    )
    assert prod["version"] == 1

    # Vendor A updates using version 1 -> succeeds and increments version to 2
    updated = CatalogService.update_product_optimistic(
        actor_vendor_id=10,
        actor_role="vendor",
        product_id=prod["id"],
        req=ProductUpdateRequest(price_cents=11500, expected_version=1),
    )
    assert updated["version"] == 2
    assert updated["price_cents"] == 11500

    # Concurrent Vendor B tries to update using stale version 1 -> raises 409 OptimisticLockConflictError
    with pytest.raises(OptimisticLockConflictError):
        CatalogService.update_product_optimistic(
            actor_vendor_id=10,
            actor_role="vendor",
            product_id=prod["id"],
            req=ProductUpdateRequest(price_cents=9900, expected_version=1),
        )


def test_concurrent_checkout_never_oversells_last_unit(isolated_cluster):
    """
    Acceptance Test (Section 6.2):
    10 concurrent checkout attempts compete for a product with only 3 units in stock.
    Exactly 3 must succeed and 7 must fail with InsufficientStockError. Final stock must be 0 (never negative).
    """
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(
            sku="LIMITED-GPU-01",
            name="Limited Edition Accelerator",
            price_cents=99900,
            initial_stock=3,
        ),
    )

    def _attempt_buy(idx: int):
        # Route all customers to shard_A (e.g. customer 1001) so they contend on the exact same shard inventory row
        return OrderService.create_order_checkout(
            customer_id=1001,
            req=CheckoutCreateRequest(
                idempotency_key=f"concurrent-key-{idx}",
                items=[CheckoutItemInput(product_id=prod["id"], quantity=1)],
            ),
        )

    successes = 0
    insufficient_errors = 0
    with ThreadPoolExecutor(max_workers=10) as pool:
        futures = [pool.submit(_attempt_buy, i) for i in range(10)]
        for fut in futures:
            try:
                res = fut.result()
                if res["status"] == "PENDING_PAYMENT":
                    successes += 1
            except InsufficientStockError:
                insufficient_errors += 1

    assert successes == 3
    assert insufficient_errors == 7

    fresh = CatalogService.get_product(prod["id"])
    assert fresh["stock"] == 0


def test_idempotent_checkout_retries_and_payload_mismatch(isolated_cluster):
    prod = CatalogService.create_product(
        vendor_id=1,
        req=ProductCreateRequest(
            sku="IDEM-ITEM-01",
            name="NVMe Storage Drive",
            price_cents=8500,
            initial_stock=10,
        ),
    )

    req = CheckoutCreateRequest(
        idempotency_key="retry-safe-order-key-001",
        items=[CheckoutItemInput(product_id=prod["id"], quantity=2)],
    )
    first = OrderService.create_order_checkout(customer_id=1001, req=req)
    assert first["idempotent_replay"] is False

    # Retrying with identical key and payload returns exact same order without deducting stock twice
    second = OrderService.create_order_checkout(customer_id=1001, req=req)
    assert second["idempotent_replay"] is True
    assert second["global_order_uid"] == first["global_order_uid"]
    assert CatalogService.get_product(prod["id"])["stock"] == 8

    # Reusing the same idempotency key with different quantity raises IdempotencyConflictError
    with pytest.raises(IdempotencyConflictError):
        OrderService.create_order_checkout(
            customer_id=1001,
            req=CheckoutCreateRequest(
                idempotency_key="retry-safe-order-key-001",
                items=[CheckoutItemInput(product_id=prod["id"], quantity=5)],
            ),
        )
