from fastapi import APIRouter, Depends, PlainTextResponse
from app.api.dependencies import require_admin, require_internal_service
from app.database.health import check_database_cluster_health
from app.database.replicas import replica_registry
from app.database.shard_map import shard_map
from app.database.transactions import read_only_session
from app.domains.catalog.service import CatalogService
from app.domains.identity.repository import IdentityRepository
from app.domains.identity.schemas import UserStatusUpdateRequest
from app.domains.identity.service import IdentityService
from app.domains.orders.service import OrderService
from app.domains.payments.service import PaymentService
from app.observability.healthchecks import liveness_check, readiness_check
from app.observability.metrics import metrics_registry
from app.workers.reconciliation_worker import reconciliation_worker

router = APIRouter(tags=["Administration & Internal Operations"])


@router.get("/admin/users")
def admin_list_users(actor: dict = Depends(require_admin)):
    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
        users = IdentityRepository.list_users(routed.session)
        return {
            "users": [
                {
                    "id": u.id,
                    "email": u.email,
                    "full_name": u.full_name,
                    "role": u.role,
                    "is_active": u.is_active,
                    "shard_id": u.shard_id,
                }
                for u in users
            ]
        }


@router.patch("/admin/users/{user_id}/status")
def admin_update_user_status(user_id: int, req: UserStatusUpdateRequest, actor: dict = Depends(require_admin)):
    return IdentityService.update_user_status(actor["user_id"], user_id, req.is_active)


@router.get("/admin/vendors/pending")
def admin_list_pending_vendors(actor: dict = Depends(require_admin)):
    with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
        vendors = IdentityRepository.list_pending_vendors(routed.session)
        return {
            "pending_vendors": [
                {"id": v.id, "user_id": v.user_id, "store_name": v.store_name, "status": v.status}
                for v in vendors
            ]
        }


@router.post("/admin/vendors/{vendor_id}/approve")
def admin_approve_vendor(vendor_id: int, actor: dict = Depends(require_admin)):
    return IdentityService.set_vendor_approval(actor["user_id"], vendor_id, "approved")


@router.post("/admin/vendors/{vendor_id}/reject")
def admin_reject_vendor(vendor_id: int, actor: dict = Depends(require_admin)):
    return IdentityService.set_vendor_approval(actor["user_id"], vendor_id, "rejected")


@router.get("/admin/products/flagged")
def admin_list_flagged_products(actor: dict = Depends(require_admin)):
    return CatalogService.list_products_cursor(flagged_only=True, limit=100)


@router.get("/admin/orders")
def admin_search_orders(actor: dict = Depends(require_admin)):
    return OrderService.search_all_shards_orders(limit_per_shard=50)


@router.get("/admin/payments/reconciliation")
def admin_list_reconciliation_exceptions(actor: dict = Depends(require_admin)):
    return {"exceptions": PaymentService.list_reconciliation_exceptions()}


@router.get("/admin/audit-logs")
def admin_list_audit_logs(actor: dict = Depends(require_admin)):
    return {"audit_logs": IdentityService.list_audit_logs()}


@router.get("/admin/metrics/overview")
def admin_metrics_overview(actor: dict = Depends(require_admin)):
    return {
        "metrics": metrics_registry.summary(),
        "shards": shard_map.snapshot(),
        "replication": replica_registry.snapshot(),
    }


# ============================================================================
# 5.5 INTERNAL & OPERATIONAL ROUTES (Protected by service token)
# ============================================================================
@router.get("/internal/health/live")
def internal_liveness():
    return liveness_check()


@router.get("/internal/health/ready")
def internal_readiness(_: bool = Depends(require_internal_service)):
    return readiness_check()


@router.get("/internal/db/shards")
def internal_db_shards(_: bool = Depends(require_internal_service)):
    return {
        "shard_map": shard_map.snapshot(),
        "cluster_health": check_database_cluster_health(),
    }


@router.get("/internal/db/replication")
def internal_db_replication(_: bool = Depends(require_internal_service)):
    return {"replication": replica_registry.snapshot()}


@router.post("/internal/orders/{order_id}/reconcile")
def internal_reconcile_order(order_id: int, _: bool = Depends(require_internal_service)):
    return reconciliation_worker.reconcile_order(order_id)


@router.get("/internal/metrics", response_class=PlainTextResponse)
def internal_prometheus_metrics(_: bool = Depends(require_internal_service)):
    return metrics_registry.export_prometheus_text()

from app.domains.identity.platform_ops import backup_recovery_service, platform_config_service
from app.database.partitions import partition_manager


@router.get("/admin/config")
def admin_get_platform_config(actor: dict = Depends(require_admin)):
    return {"config": platform_config_service.get_config()}


@router.patch("/admin/config")
def admin_update_platform_config(updates: dict, actor: dict = Depends(require_admin)):
    return {"config": platform_config_service.update_config(updates)}


@router.post("/internal/db/shards/{shard_id}/backup-verify")
def internal_verify_shard_backup(shard_id: str, _: bool = Depends(require_internal_service)):
    return backup_recovery_service.create_and_verify_shard_backup(shard_id)


@router.get("/internal/db/partitions")
def internal_list_partitions(_: bool = Depends(require_internal_service)):
    return {
        "registered_partitions": sorted(partition_manager.registered_partitions),
        "archived_partitions": partition_manager.archived_partitions,
    }
