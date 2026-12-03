import uuid
from typing import Any, Dict, List, Tuple
from app.core.errors import DomainError
from app.database.transactions import atomic_write_transaction
from app.domains.inventory.service import InventoryService


class CrossShardCheckoutSaga:
    """
    Implements Saga-style distributed workflow (Section 6.3 & 6.5) when an order
    must reserve inventory across multiple independent database shards:
    - Step 1: Reserve stock on each target shard in deterministic shard order.
    - Step 2: If any shard reservation fails, execute compensating transactions
      (`release_reservations_in_session`) on all previously succeeded shards so
      no leaked stock reservations remain.
    """

    @staticmethod
    def execute_cross_shard_reservation(
        order_uid: str,
        shard_items_map: Dict[str, List[Dict[str, int]]],
    ) -> Dict[str, Any]:
        completed_shards: List[str] = []
        reservation_ids: Dict[str, List[str]] = {}

        try:
            for shard_id in sorted(shard_items_map.keys()):
                items = shard_items_map[shard_id]
                with atomic_write_transaction(explicit_shard_id=shard_id) as routed:
                    res_models = InventoryService.reserve_items_in_session(
                        session=routed.session,
                        order_uid=order_uid,
                        items=items,
                        use_pessimistic_lock=True,
                    )
                    reservation_ids[shard_id] = [r.reservation_uid for r in res_models]
                completed_shards.append(shard_id)

            return {
                "order_uid": order_uid,
                "status": "SAGA_COMPLETED",
                "reserved_shards": completed_shards,
                "reservations": reservation_ids,
            }
        except Exception as exc:
            # Compensating action: release reservations on all previously committed shards
            compensated_shards: List[str] = []
            for prev_shard in reversed(completed_shards):
                with atomic_write_transaction(explicit_shard_id=prev_shard) as comp_routed:
                    InventoryService.release_reservations_in_session(comp_routed.session, order_uid)
                compensated_shards.append(prev_shard)

            raise DomainError(
                message=f"Cross-shard checkout saga failed and compensated {len(compensated_shards)} shard(s): {exc}",
                code="CROSS_SHARD_SAGA_COMPENSATED",
                status_code=409,
                details={
                    "order_uid": order_uid,
                    "compensated_shards": compensated_shards,
                    "original_error": str(exc),
                },
            ) from exc
