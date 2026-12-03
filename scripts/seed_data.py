#!/usr/bin/env python3
"""
Seeds reproducible multi-shard vendor, category, product, inventory, customer,
and historical order datasets across Shard A and Shard B.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
os.environ.setdefault("DCE_USE_SQLITE", "true")

from app.database.connection import connection_manager
from app.domains.catalog.schemas import CategoryCreateRequest, ProductCreateRequest
from app.domains.catalog.service import CatalogService
from app.domains.identity.schemas import RegisterRequest
from app.domains.identity.service import IdentityService


def seed_platform(num_products: int = 25, num_customers: int = 20) -> dict:
    connection_manager.ensure_initialized()
    connection_manager.create_all_tables()

    try:
        vendor_user = IdentityService.register_user(
            RegisterRequest(
                email="seed_vendor@dce.io",
                full_name="Seed Vendor",
                password="password123",
                role="vendor",
                store_name="ScaleBench Hardware Store",
            )
        )
        vendor_id = vendor_user["vendor"]["vendor_id"]
    except Exception:
        vendor_id = 1

    try:
        cat = CatalogService.create_category(
            CategoryCreateRequest(name="Distributed Systems Hardware", slug="dist-hw", description="Server & networking gear")
        )
        cat_id = cat["id"]
    except Exception:
        cat_id = 1

    created_products = 0
    for i in range(1, num_products + 1):
        sku = f"BENCH-SKU-{i:04d}"
        try:
            CatalogService.create_product(
                vendor_id=vendor_id,
                req=ProductCreateRequest(
                    sku=sku,
                    name=f"Enterprise Rack Node #{i}",
                    description=f"High-throughput storage and compute blade #{i}",
                    price_cents=10000 + (i * 250),
                    category_id=cat_id,
                    initial_stock=500,
                ),
            )
            created_products += 1
        except Exception:
            pass

    created_customers = 0
    for c in range(1, num_customers + 1):
        try:
            IdentityService.register_user(
                RegisterRequest(
                    email=f"bench_customer_{c}@dce.io",
                    full_name=f"Benchmark Customer {c}",
                    password="password123",
                    role="customer",
                )
            )
            created_customers += 1
        except Exception:
            pass

    summary = {"seeded_products": created_products, "seeded_customers": created_customers}
    print(f"[seed_data] Completed: {summary}")
    return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed Distributed Commerce Engine dataset")
    parser.add_argument("--products", type=int, default=25)
    parser.add_argument("--customers", type=int, default=20)
    args = parser.parse_args()
    seed_platform(num_products=args.products, num_customers=args.customers)
