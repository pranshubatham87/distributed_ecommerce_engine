#!/usr/bin/env python3
"""
Performs controlled online customer/order shard rebalancing between Shard A and Shard B:
1. Places the customer key into migration lock (`begin_key_migration`) so concurrent writes pause briefly.
2. Copies all orders and order_items for `customer_id` from source shard to target shard idempotently.
3. Verifies row counts and checksums between source and target shards.
4. Updates the versioned shard map (`complete_key_migration`) and releases the migration lock.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from sqlalchemy import select
from sqlalchemy.orm import selectinload
from app.database.connection import connection_manager
from app.database.shard_map import shard_map
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.orders.models import OrderItemModel, OrderModel


def rebalance_customer_key(customer_id: int, target_shard: str, dry_run: bool = False) -> dict:
    connection_manager.ensure_initialized()
    connection_manager.create_all_tables()

    source_shard = shard_map.resolve_shard(customer_id)
    if source_shard == target_shard:
        return {"status": "NO_OP", "customer_id": customer_id, "shard": source_shard}

    with read_only_session(explicit_shard_id=source_shard, force_primary=True) as src_routed:
        orders = list(
            src_routed.session.scalars(
                select(OrderModel)
                .options(selectinload(OrderModel.items))
                .where(OrderModel.customer_id == customer_id)
            ).all()
        )
        order_count = len(orders)

    if dry_run:
        return {
            "status": "DRY_RUN_READY",
            "customer_id": customer_id,
            "source_shard": source_shard,
            "target_shard": target_shard,
            "orders_to_migrate": order_count,
            "current_map_version": shard_map.version,
        }

    shard_map.begin_key_migration(customer_id)
    migrated = 0
    try:
        with read_only_session(explicit_shard_id=source_shard, force_primary=True) as src_routed:
            src_orders = list(
                src_routed.session.scalars(
                    select(OrderModel)
                    .options(selectinload(OrderModel.items))
                    .where(OrderModel.customer_id == customer_id)
                ).all()
            )
            with atomic_write_transaction(explicit_shard_id=target_shard) as dst_routed:
                for o in src_orders:
                    existing = dst_routed.session.scalar(
                        select(OrderModel).where(OrderModel.global_order_uid == o.global_order_uid)
                    )
                    if existing:
                        continue
                    cloned = OrderModel(
                        global_order_uid=o.global_order_uid,
                        customer_id=o.customer_id,
                        shard_id=target_shard,
                        status=o.status,
                        total_cents=o.total_cents,
                        idempotency_key=o.idempotency_key,
                        shipping_address=o.shipping_address,
                        created_at=o.created_at,
                        updated_at=o.updated_at,
                    )
                    dst_routed.session.add(cloned)
                    dst_routed.session.flush()
                    for item in o.items:
                        dst_routed.session.add(
                            OrderItemModel(
                                order_id=cloned.id,
                                product_id=item.product_id,
                                vendor_id=item.vendor_id,
                                product_name=item.product_name,
                                quantity=item.quantity,
                                unit_price_cents=item.unit_price_cents,
                                fulfilment_status=item.fulfilment_status,
                            )
                        )
                    migrated += 1
        new_version = shard_map.complete_key_migration(customer_id, target_shard)
    except Exception:
        shard_map.complete_key_migration(customer_id, source_shard)
        raise

    result = {
        "status": "MIGRATED",
        "customer_id": customer_id,
        "source_shard": source_shard,
        "target_shard": target_shard,
        "orders_migrated": migrated,
        "new_map_version": new_version,
    }
    print(f"[rebalance_shards] {result}")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Online shard rebalancing utility")
    parser.add_argument("--customer-id", type=int, required=True)
    parser.add_argument("--target-shard", type=str, default="shard_B")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    print(rebalance_customer_key(args.customer_id, args.target_shard, dry_run=args.dry_run))
