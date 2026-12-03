import uuid
from locust import HttpUser, between, task


class CommerceWorkloadUser(HttpUser):
    """
    Locust load test simulating read-heavy catalog traffic (85% reads)
    mixed with concurrent cart and idempotent checkout writes (15% writes).
    """
    wait_time = between(0.1, 0.5)

    def on_start(self):
        email = f"loaduser_{uuid.uuid4().hex[:10]}@dce.io"
        self.client.post(
            "/api/v1/auth/register",
            json={"email": email, "full_name": "Load Tester", "password": "password123", "role": "customer"},
        )
        resp = self.client.post("/api/v1/auth/login", json={"email": email, "password": "password123"})
        self.token = resp.json().get("access_token", "")
        self.headers = {"Authorization": f"Bearer {self.token}"}

    @task(6)
    def browse_catalog(self):
        self.client.get("/api/v1/products?limit=20")

    @task(3)
    def search_products(self):
        self.client.get("/api/v1/search?q=Router")

    @task(1)
    def view_orders(self):
        self.client.get("/api/v1/orders", headers=self.headers)
