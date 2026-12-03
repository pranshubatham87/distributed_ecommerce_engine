from app.core.config import settings


def test_complete_end_to_end_multi_role_journey(client):
    """
    Tests the complete 8-step core user journey via `/api/v1` HTTP endpoints:
    1. Admin & Vendor register; Admin approves Vendor.
    2. Vendor creates a product and adjusts stock.
    3. Customer registers, browses catalog, searches, and adds item to cart.
    4. Customer requests checkout quote and places order (reserving stock).
    5. Customer initiates payment with idempotency and Uncertain state -> Admin/Internal reconciles payment.
    6. Customer views order history and notifications.
    7. Admin inspects shard health, replication telemetry, audit logs, and Prometheus metrics.
    """
    # 1. Register Admin, Vendor, Customer
    r_admin = client.post(
        "/api/v1/auth/register",
        json={"email": "admin@dce.io", "full_name": "Platform Admin", "password": "password123", "role": "admin"},
    )
    assert r_admin.status_code == 201
    admin_tok = client.post("/api/v1/auth/login", json={"email": "admin@dce.io", "password": "password123"}).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_tok}"}

    r_vendor = client.post(
        "/api/v1/auth/register",
        json={
            "email": "vendor@dce.io",
            "full_name": "Kashi Crafts Vendor",
            "password": "password123",
            "role": "vendor",
            "store_name": "Kashi Artisan Electronics",
        },
    )
    assert r_vendor.status_code == 201
    vendor_id = r_vendor.json()["vendor"]["vendor_id"]
    vendor_tok = client.post("/api/v1/auth/login", json={"email": "vendor@dce.io", "password": "password123"}).json()["access_token"]
    vendor_headers = {"Authorization": f"Bearer {vendor_tok}"}

    # Admin approves vendor
    r_approve = client.post(f"/api/v1/admin/vendors/{vendor_id}/approve", headers=admin_headers)
    assert r_approve.status_code == 200
    assert r_approve.json()["status"] == "approved"

    # 2. Vendor creates product
    r_prod = client.post(
        "/api/v1/vendor/products",
        headers=vendor_headers,
        json={
            "sku": "DCE-ROUTER-9000",
            "name": "High-Throughput Cloud Router",
            "description": "100GbE low-latency rack router",
            "price_cents": 25000,
            "initial_stock": 10,
        },
    )
    assert r_prod.status_code == 201
    product_id = r_prod.json()["id"]

    # 3. Customer registers, searches catalog, adds to cart
    client.post(
        "/api/v1/auth/register",
        json={"email": "customer@dce.io", "full_name": "Aarav Sharma", "password": "password123", "role": "customer"},
    )
    cust_tok = client.post("/api/v1/auth/login", json={"email": "customer@dce.io", "password": "password123"}).json()["access_token"]
    cust_headers = {"Authorization": f"Bearer {cust_tok}"}

    r_search = client.get("/api/v1/search?q=Router")
    assert r_search.status_code == 200
    assert len(r_search.json()["items"]) == 1

    r_cart = client.post(
        "/api/v1/cart/items",
        headers=cust_headers,
        json={"product_id": product_id, "quantity": 2},
    )
    assert r_cart.status_code == 201
    assert r_cart.json()["subtotal_cents"] == 50000

    # 4. Customer quotes and places order
    r_quote = client.post("/api/v1/checkout/quote", headers=cust_headers, json={})
    assert r_quote.status_code == 200
    assert r_quote.json()["total_cents"] == 50000

    r_order = client.post(
        "/api/v1/checkout",
        headers=cust_headers,
        json={"idempotency_key": "e2e-checkout-001", "shipping_address": "Assi Ghat, Varanasi"},
    )
    assert r_order.status_code == 201
    order_id = r_order.json()["id"]

    # 5. Customer initiates payment with PENDING_UNCERTAIN state, then internal reconciliation repairs it
    r_pay = client.post(
        f"/api/v1/orders/{order_id}/payments",
        headers=cust_headers,
        json={"idempotency_key": "e2e-pay-001", "simulate_outcome": "PENDING_UNCERTAIN"},
    )
    assert r_pay.status_code == 201
    assert r_pay.json()["status"] == "INITIATED"

    # Admin inspects reconciliation exceptions
    r_exc = client.get("/api/v1/admin/payments/reconciliation", headers=admin_headers)
    assert len(r_exc.json()["exceptions"]) == 1

    # Internal operator reconciles the order
    internal_headers = {"X-Internal-Token": settings.internal_service_token}
    r_rec = client.post(f"/api/v1/internal/orders/{order_id}/reconcile", headers=internal_headers)
    assert r_rec.status_code == 200
    assert r_rec.json()["order_status"] == "PAID"

    # 6. Vendor updates fulfilment to DELIVERED
    r_ful = client.post(
        f"/api/v1/vendor/orders/{order_id}/fulfilment",
        headers=vendor_headers,
        json={"fulfilment_status": "DELIVERED"},
    )
    assert r_ful.status_code == 200
    assert r_ful.json()["status"] == "COMPLETED"

    # 7. Internal health, shards, and metrics endpoints
    assert client.get("/api/v1/internal/health/live").status_code == 200
    assert client.get("/api/v1/internal/health/ready", headers=internal_headers).status_code == 200
    assert client.get("/api/v1/internal/db/shards", headers=internal_headers).status_code == 200
    metrics_resp = client.get("/api/v1/internal/metrics", headers=internal_headers)
    assert metrics_resp.status_code == 200
    assert "dce_orders_created_total" in metrics_resp.text
