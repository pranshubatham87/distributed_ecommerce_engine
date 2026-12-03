from datetime import datetime, timezone
from typing import Any, Dict, List, Optional
from sqlalchemy import or_, select
from app.core.errors import DomainError, OptimisticLockConflictError, OwnershipViolationError, ResourceNotFoundError
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.catalog.models import CategoryModel, ProductModel, ProductReviewModel
from app.domains.catalog.repository import CatalogRepository, product_cache
from app.domains.catalog.schemas import (
    CategoryCreateRequest,
    ProductCreateRequest,
    ProductUpdateRequest,
    ReviewCreateRequest,
)
from app.domains.inventory.models import InventoryModel
from app.observability.metrics import metrics_registry


class CatalogService:
    """
    Handles product catalog management, read-replica browsing, cursor pagination,
    Redis cache-aside with stampede protection, and optimistic locking on updates.
    """

    @staticmethod
    def create_category(req: CategoryCreateRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            cat = CategoryModel(name=req.name, slug=req.slug, description=req.description)
            routed.session.add(cat)
            routed.session.flush()
            return {"id": cat.id, "name": cat.name, "slug": cat.slug, "description": cat.description}

    @staticmethod
    def list_categories() -> List[Dict[str, Any]]:
        with read_only_session(explicit_shard_id="shard_A") as routed:
            rows = routed.session.scalars(select(CategoryModel).order_by(CategoryModel.name.asc())).all()
            return [{"id": c.id, "name": c.name, "slug": c.slug, "description": c.description} for c in rows]

    @staticmethod
    def create_product(vendor_id: int, req: ProductCreateRequest) -> Dict[str, Any]:
        # Replicate catalog & initial inventory across shard primaries so local joins & reservations work seamlessly
        created_payload: Dict[str, Any] = {}
        for shard_id in ("shard_A", "shard_B"):
            with atomic_write_transaction(explicit_shard_id=shard_id) as routed:
                session = routed.session
                prod = ProductModel(
                    vendor_id=vendor_id,
                    category_id=req.category_id,
                    sku=req.sku,
                    name=req.name,
                    description=req.description,
                    price_cents=req.price_cents,
                    is_archived=False,
                    is_flagged=False,
                    version=1,
                )
                session.add(prod)
                session.flush()

                inv = InventoryModel(
                    product_id=prod.id,
                    stock=req.initial_stock,
                    reserved=0,
                    version=1,
                )
                session.add(inv)
                session.flush()

                if shard_id == "shard_A":
                    created_payload = {
                        "id": prod.id,
                        "vendor_id": prod.vendor_id,
                        "category_id": prod.category_id,
                        "sku": prod.sku,
                        "name": prod.name,
                        "description": prod.description,
                        "price_cents": prod.price_cents,
                        "version": prod.version,
                        "stock": inv.stock,
                    }
        product_cache.invalidate(f"product:{created_payload['id']}")
        return created_payload

    @staticmethod
    def get_product(product_id: int) -> Dict[str, Any]:
        cache_key = f"product:{product_id}"
        cached = product_cache.get(cache_key)
        if cached is not None:
            return cached

        # Stampede protection: acquire per-key lock before hitting read replica
        key_lock = product_cache.get_key_lock(cache_key)
        with key_lock:
            cached_retry = product_cache.get(cache_key)
            if cached_retry is not None:
                return cached_retry

            with read_only_session(explicit_shard_id="shard_A") as routed:
                if routed.node_role == "primary":
                    metrics_registry.inc("primary_reads_total")
                    if routed.fallback_to_primary:
                        metrics_registry.inc("primary_fallback_reads_total")
                else:
                    metrics_registry.inc("replica_reads_total")

                prod = CatalogRepository.get_product_by_id(routed.session, product_id)
                if not prod or prod.is_archived:
                    raise ResourceNotFoundError("Product", product_id)
                inv = routed.session.get(InventoryModel, product_id)
                payload = {
                    "id": prod.id,
                    "vendor_id": prod.vendor_id,
                    "category_id": prod.category_id,
                    "sku": prod.sku,
                    "name": prod.name,
                    "description": prod.description,
                    "price_cents": prod.price_cents,
                    "is_flagged": prod.is_flagged,
                    "version": prod.version,
                    "stock": inv.stock if inv else 0,
                    "routed_node": routed.node_role,
                }
                product_cache.set(cache_key, payload)
                return payload

    @staticmethod
    def update_product_optimistic(
        actor_vendor_id: int,
        actor_role: str,
        product_id: int,
        req: ProductUpdateRequest,
    ) -> Dict[str, Any]:
        """
        Demonstrates Optimistic Locking:
        Checks ownership first, then performs conditional UPDATE matching `expected_version`.
        Raises 409 Conflict if another transaction modified the product concurrently.
        Invalidates Redis product cache immediately after commit.
        """
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            session = routed.session
            prod = CatalogRepository.get_product_by_id(session, product_id)
            if not prod:
                raise ResourceNotFoundError("Product", product_id)
            if actor_role != "admin" and prod.vendor_id != actor_vendor_id:
                raise OwnershipViolationError("Product", product_id)

            update_fields: Dict[str, Any] = {"updated_at": datetime.now(timezone.utc)}
            if req.name is not None:
                update_fields["name"] = req.name
            if req.description is not None:
                update_fields["description"] = req.description
            if req.price_cents is not None:
                update_fields["price_cents"] = req.price_cents
            if req.is_flagged is not None:
                update_fields["is_flagged"] = req.is_flagged

            rows_updated = CatalogRepository.optimistic_update_product(
                session=session,
                product_id=product_id,
                expected_version=req.expected_version,
                values=update_fields,
            )
            if rows_updated == 0:
                metrics_registry.inc("optimistic_lock_conflicts_total")
                raise OptimisticLockConflictError("Product", product_id, req.expected_version)

            session.expire_all()
            updated_prod = CatalogRepository.get_product_by_id(session, product_id)
            result = {
                "id": updated_prod.id,
                "vendor_id": updated_prod.vendor_id,
                "sku": updated_prod.sku,
                "name": updated_prod.name,
                "description": updated_prod.description,
                "price_cents": updated_prod.price_cents,
                "is_flagged": updated_prod.is_flagged,
                "version": updated_prod.version,
            }

        # Sync catalog update to shard_B and invalidate cache
        with atomic_write_transaction(explicit_shard_id="shard_B") as routed_b:
            CatalogRepository.optimistic_update_product(
                session=routed_b.session,
                product_id=product_id,
                expected_version=req.expected_version,
                values=update_fields,
            )

        product_cache.invalidate(f"product:{product_id}")
        return result

    @staticmethod
    def archive_product(actor_vendor_id: int, actor_role: str, product_id: int) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            prod = CatalogRepository.get_product_by_id(routed.session, product_id)
            if not prod:
                raise ResourceNotFoundError("Product", product_id)
            if actor_role != "admin" and prod.vendor_id != actor_vendor_id:
                raise OwnershipViolationError("Product", product_id)
            prod.is_archived = True
            prod.version += 1
        product_cache.invalidate(f"product:{product_id}")
        return {"id": product_id, "status": "archived"}

    @staticmethod
    def list_products_cursor(
        cursor_id: Optional[int] = None,
        limit: int = 20,
        category_id: Optional[int] = None,
        vendor_id: Optional[int] = None,
        search_query: Optional[str] = None,
        flagged_only: bool = False,
    ) -> Dict[str, Any]:
        """
        Cursor-based pagination (`WHERE id > :cursor_id ORDER BY id ASC LIMIT :limit`)
        routed to read replicas for high-throughput catalog browsing without OFFSET degradation.
        """
        limit = max(1, min(limit, 100))
        with read_only_session(explicit_shard_id="shard_A") as routed:
            if routed.node_role == "primary":
                metrics_registry.inc("primary_reads_total")
            else:
                metrics_registry.inc("replica_reads_total")

            stmt = select(ProductModel).where(ProductModel.is_archived.is_(False))
            if cursor_id is not None:
                stmt = stmt.where(ProductModel.id > cursor_id)
            if category_id is not None:
                stmt = stmt.where(ProductModel.category_id == category_id)
            if vendor_id is not None:
                stmt = stmt.where(ProductModel.vendor_id == vendor_id)
            if flagged_only:
                stmt = stmt.where(ProductModel.is_flagged.is_(True))
            if search_query:
                pattern = f"%{search_query}%"
                stmt = stmt.where(
                    or_(
                        ProductModel.name.ilike(pattern),
                        ProductModel.description.ilike(pattern),
                        ProductModel.sku.ilike(pattern),
                    )
                )
            stmt = stmt.order_by(ProductModel.id.asc()).limit(limit)
            rows = list(routed.session.scalars(stmt).all())
            next_cursor = rows[-1].id if len(rows) == limit else None
            return {
                "items": [
                    {
                        "id": p.id,
                        "vendor_id": p.vendor_id,
                        "category_id": p.category_id,
                        "sku": p.sku,
                        "name": p.name,
                        "description": p.description,
                        "price_cents": p.price_cents,
                        "is_flagged": p.is_flagged,
                        "version": p.version,
                    }
                    for p in rows
                ],
                "next_cursor": next_cursor,
                "routed_node": routed.node_role,
            }

    @staticmethod
    def create_review(customer_id: int, req: ReviewCreateRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            prod = CatalogRepository.get_product_by_id(routed.session, req.product_id)
            if not prod:
                raise ResourceNotFoundError("Product", req.product_id)
            rev = ProductReviewModel(
                product_id=req.product_id,
                customer_id=customer_id,
                rating=req.rating,
                comment=req.comment,
            )
            routed.session.add(rev)
            routed.session.flush()
            return {
                "id": rev.id,
                "product_id": rev.product_id,
                "customer_id": rev.customer_id,
                "rating": rev.rating,
                "comment": rev.comment,
            }
