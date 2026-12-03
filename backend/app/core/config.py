import os
from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class ShardNodeConfig:
    shard_id: str
    primary_url: str
    replica_urls: List[str] = field(default_factory=list)
    weight: int = 100


@dataclass
class Settings:
    app_name: str = os.getenv("APP_NAME", "Distributed Commerce Engine")
    app_env: str = os.getenv("APP_ENV", "development")
    debug: bool = os.getenv("DEBUG", "true").lower() == "true"
    api_v1_prefix: str = os.getenv("API_V1_PREFIX", "/api/v1")
    secret_key: str = os.getenv("SECRET_KEY", "super-secret-production-grade-signing-key-change-me")
    access_token_expire_minutes: int = int(os.getenv("ACCESS_TOKEN_EXPIRE_MINUTES", "30"))
    refresh_token_expire_days: int = int(os.getenv("REFRESH_TOKEN_EXPIRE_DAYS", "7"))
    internal_service_token: str = os.getenv("INTERNAL_SERVICE_TOKEN", "internal-ops-secret-token-2026")

    db_pool_size: int = int(os.getenv("DB_POOL_SIZE", "20"))
    db_max_overflow: int = int(os.getenv("DB_MAX_OVERFLOW", "10"))
    db_pool_timeout_seconds: int = int(os.getenv("DB_POOL_TIMEOUT_SECONDS", "5"))
    db_statement_timeout_ms: int = int(os.getenv("DB_STATEMENT_TIMEOUT_MS", "3000"))

    max_acceptable_replica_lag_bytes: int = int(os.getenv("MAX_ACCEPTABLE_REPLICA_LAG_BYTES", "1048576"))
    max_acceptable_replica_lag_seconds: float = float(os.getenv("MAX_ACCEPTABLE_REPLICA_LAG_SECONDS", "2.0"))
    read_after_write_window_seconds: float = float(os.getenv("READ_AFTER_WRITE_WINDOW_SECONDS", "5.0"))

    redis_url: str = os.getenv("REDIS_URL", "redis://localhost:6379/0")
    rabbitmq_url: str = os.getenv("RABBITMQ_URL", "amqp://guest:guest@localhost:5672/")
    rate_limit_per_minute: int = int(os.getenv("RATE_LIMIT_PER_MINUTE", "120"))
    product_cache_ttl_seconds: int = int(os.getenv("PRODUCT_CACHE_TTL_SECONDS", "300"))
    stampede_lock_timeout_seconds: int = int(os.getenv("STAMPEDE_LOCK_TIMEOUT_SECONDS", "3"))

    def get_shard_configs(self) -> Dict[str, ShardNodeConfig]:
        # Default to SQLite file/shared-memory URLs in local unit-test mode if Postgres env vars are not set
        use_sqlite = os.getenv("DCE_USE_SQLITE", "true").lower() == "true"
        if use_sqlite:
            return {
                "shard_A": ShardNodeConfig(
                    shard_id="shard_A",
                    primary_url="sqlite:///./dce_shard_a_primary.db",
                    replica_urls=[
                        "sqlite:///./dce_shard_a_primary.db",
                        "sqlite:///./dce_shard_a_primary.db",
                    ],
                ),
                "shard_B": ShardNodeConfig(
                    shard_id="shard_B",
                    primary_url="sqlite:///./dce_shard_b_primary.db",
                    replica_urls=[
                        "sqlite:///./dce_shard_b_primary.db",
                        "sqlite:///./dce_shard_b_primary.db",
                    ],
                ),
            }
        return {
            "shard_A": ShardNodeConfig(
                shard_id="shard_A",
                primary_url=os.getenv(
                    "SHARD_A_PRIMARY_URL",
                    "postgresql+psycopg2://dce_user:dce_pass@pg-shard-a-primary:5432/dce_shard_a",
                ),
                replica_urls=[
                    os.getenv(
                        "SHARD_A_REPLICA_1_URL",
                        "postgresql+psycopg2://dce_user:dce_pass@pg-shard-a-replica-1:5432/dce_shard_a",
                    ),
                    os.getenv(
                        "SHARD_A_REPLICA_2_URL",
                        "postgresql+psycopg2://dce_user:dce_pass@pg-shard-a-replica-2:5432/dce_shard_a",
                    ),
                ],
            ),
            "shard_B": ShardNodeConfig(
                shard_id="shard_B",
                primary_url=os.getenv(
                    "SHARD_B_PRIMARY_URL",
                    "postgresql+psycopg2://dce_user:dce_pass@pg-shard-b-primary:5432/dce_shard_b",
                ),
                replica_urls=[
                    os.getenv(
                        "SHARD_B_REPLICA_1_URL",
                        "postgresql+psycopg2://dce_user:dce_pass@pg-shard-b-replica-1:5432/dce_shard_b",
                    ),
                    os.getenv(
                        "SHARD_B_REPLICA_2_URL",
                        "postgresql+psycopg2://dce_user:dce_pass@pg-shard-b-replica-2:5432/dce_shard_b",
                    ),
                ],
            ),
        }


settings = Settings()
