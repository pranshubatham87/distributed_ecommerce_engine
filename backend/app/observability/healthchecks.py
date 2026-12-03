from typing import Any, Dict
from app.database.health import check_database_cluster_health
from app.observability.metrics import metrics_registry


def liveness_check() -> Dict[str, Any]:
    return {"status": "ALIVE", "service": "distributed-commerce-engine"}


def readiness_check() -> Dict[str, Any]:
    db_health = check_database_cluster_health()
    return {
        "status": "READY" if db_health["healthy"] else "DEGRADED",
        "database_cluster": db_health,
        "metrics_snapshot": metrics_registry.summary(),
    }
