from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.v1 import admin, auth, carts, orders, payments, products, vendors
from app.core.config import settings
from app.core.errors import DomainError, domain_error_handler
from app.database.connection import connection_manager
from app.observability.tracing import RequestTracingMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    connection_manager.ensure_initialized()
    connection_manager.create_all_tables()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        title=settings.app_name,
        version="1.0.0",
        description="Distributed Commerce Engine — Database Scaling, Sharding, Replication & Concurrency Platform",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.add_middleware(RequestTracingMiddleware)
    app.add_exception_handler(DomainError, domain_error_handler)

    prefix = settings.api_v1_prefix
    app.include_router(auth.router, prefix=prefix)
    app.include_router(products.router, prefix=prefix)
    app.include_router(carts.router, prefix=prefix)
    app.include_router(orders.router, prefix=prefix)
    app.include_router(payments.router, prefix=prefix)
    app.include_router(vendors.router, prefix=prefix)
    app.include_router(admin.router, prefix=prefix)

    return app


app = create_app()
