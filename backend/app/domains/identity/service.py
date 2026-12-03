import json
import secrets
from typing import Any, Dict, List
from fastapi import status
from sqlalchemy import select
from app.core.errors import DomainError, ResourceNotFoundError
from app.core.security import create_jwt_token, decode_jwt_token, hash_password, verify_password
from app.database.shard_map import shard_map
from app.database.transactions import atomic_write_transaction, read_only_session
from app.domains.identity.models import (
    AuditLogModel,
    SessionTokenModel,
    UserAddressModel,
    UserModel,
    VendorModel,
)
from app.domains.identity.repository import IdentityRepository
from app.domains.identity.schemas import (
    AddressCreateRequest,
    ProfileUpdateRequest,
    RegisterRequest,
    VendorProfileUpdateRequest,
)


class IdentityService:
    """
    Handles identity registration, JWT authentication, refresh session management,
    customer addresses, vendor onboarding/approval, and administrative auditing.
    """

    @staticmethod
    def register_user(req: RegisterRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            session = routed.session
            existing = IdentityRepository.get_user_by_email(session, req.email)
            if existing:
                raise DomainError(
                    message=f"Account with email '{req.email}' already exists.",
                    code="EMAIL_ALREADY_EXISTS",
                    status_code=status.HTTP_409_CONFLICT,
                )

            user = UserModel(
                email=req.email,
                full_name=req.full_name,
                password_hash=hash_password(req.password),
                role=req.role if req.role in ("customer", "vendor", "admin") else "customer",
                is_active=True,
                shard_id="shard_A",
            )
            session.add(user)
            session.flush()

            assigned_shard = shard_map.resolve_shard(user.id)
            user.shard_id = assigned_shard

            vendor_info = None
            if user.role == "vendor":
                store_name = req.store_name or f"{req.full_name} Store #{user.id}"
                vendor = VendorModel(
                    user_id=user.id,
                    store_name=store_name,
                    description=req.store_description or "",
                    status="pending",
                )
                session.add(vendor)
                session.flush()
                vendor_info = {"vendor_id": vendor.id, "store_name": vendor.store_name, "status": vendor.status}

            return {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role,
                "shard_id": user.shard_id,
                "vendor": vendor_info,
            }

    @staticmethod
    def login(email: str, password: str) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            session = routed.session
            user = IdentityRepository.get_user_by_email(session, email)
            if not user or not verify_password(password, user.password_hash):
                raise DomainError(
                    message="Invalid email or password.",
                    code="INVALID_CREDENTIALS",
                    status_code=status.HTTP_401_UNAUTHORIZED,
                )
            if not user.is_active:
                raise DomainError(
                    message="User account is suspended.",
                    code="ACCOUNT_SUSPENDED",
                    status_code=status.HTTP_403_FORBIDDEN,
                )

            access_token = create_jwt_token(subject=user.id, role=user.role, token_type="access")
            refresh_token = create_jwt_token(subject=user.id, role=user.role, token_type="refresh")
            session.add(SessionTokenModel(user_id=user.id, refresh_token=refresh_token, revoked=False))

            return {
                "access_token": access_token,
                "refresh_token": refresh_token,
                "token_type": "bearer",
                "user": {
                    "id": user.id,
                    "email": user.email,
                    "full_name": user.full_name,
                    "role": user.role,
                    "shard_id": user.shard_id,
                },
            }

    @staticmethod
    def refresh_access_token(refresh_token: str) -> Dict[str, Any]:
        payload = decode_jwt_token(refresh_token)
        if payload.get("type") != "refresh":
            raise DomainError("Provided token is not a refresh token", code="INVALID_TOKEN_TYPE", status_code=401)

        with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
            tok = routed.session.scalar(
                select(SessionTokenModel).where(SessionTokenModel.refresh_token == refresh_token)
            )
            if not tok or tok.revoked:
                raise DomainError("Refresh session has been revoked", code="SESSION_REVOKED", status_code=401)
            new_access = create_jwt_token(subject=int(payload["sub"]), role=payload["role"], token_type="access")
            return {"access_token": new_access, "token_type": "bearer"}

    @staticmethod
    def logout(refresh_token: str) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            tok = routed.session.scalar(
                select(SessionTokenModel).where(SessionTokenModel.refresh_token == refresh_token)
            )
            if tok:
                tok.revoked = True
            return {"status": "logged_out"}

    @staticmethod
    def request_password_reset(email: str) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            user = IdentityRepository.get_user_by_email(routed.session, email)
            token = secrets.token_urlsafe(24)
            if user:
                user.reset_token = token
            return {"message": "If the account exists, a reset token was issued.", "reset_token_preview": token}

    @staticmethod
    def complete_password_reset(email: str, reset_token: str, new_password: str) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            user = IdentityRepository.get_user_by_email(routed.session, email)
            if not user or not user.reset_token or user.reset_token != reset_token:
                raise DomainError("Invalid or expired password reset token", code="INVALID_RESET_TOKEN", status_code=400)
            user.password_hash = hash_password(new_password)
            user.reset_token = None
            return {"status": "password_updated"}

    @staticmethod
    def get_profile(user_id: int) -> Dict[str, Any]:
        with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
            user = IdentityRepository.get_user_by_id(routed.session, user_id)
            if not user:
                raise ResourceNotFoundError("User", user_id)
            return {
                "id": user.id,
                "email": user.email,
                "full_name": user.full_name,
                "role": user.role,
                "is_active": user.is_active,
                "shard_id": user.shard_id,
                "addresses": [
                    {
                        "id": a.id,
                        "label": a.label,
                        "line1": a.line1,
                        "city": a.city,
                        "state": a.state,
                        "postal_code": a.postal_code,
                        "country": a.country,
                        "is_default": a.is_default,
                    }
                    for a in user.addresses
                ],
            }

    @staticmethod
    def update_profile(user_id: int, req: ProfileUpdateRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            user = IdentityRepository.get_user_by_id(routed.session, user_id)
            if not user:
                raise ResourceNotFoundError("User", user_id)
            if req.full_name is not None:
                user.full_name = req.full_name
            return {"id": user.id, "email": user.email, "full_name": user.full_name, "role": user.role}

    @staticmethod
    def add_address(user_id: int, req: AddressCreateRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            addr = UserAddressModel(
                user_id=user_id,
                label=req.label,
                line1=req.line1,
                city=req.city,
                state=req.state,
                postal_code=req.postal_code,
                country=req.country,
                is_default=req.is_default,
            )
            routed.session.add(addr)
            routed.session.flush()
            return {
                "id": addr.id,
                "label": addr.label,
                "line1": addr.line1,
                "city": addr.city,
                "state": addr.state,
                "postal_code": addr.postal_code,
                "country": addr.country,
                "is_default": addr.is_default,
            }

    @staticmethod
    def get_vendor_profile_by_user(user_id: int) -> Dict[str, Any]:
        with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
            vendor = IdentityRepository.get_vendor_by_user_id(routed.session, user_id)
            if not vendor:
                raise ResourceNotFoundError("VendorProfile", user_id)
            return {
                "id": vendor.id,
                "user_id": vendor.user_id,
                "store_name": vendor.store_name,
                "description": vendor.description,
                "status": vendor.status,
            }

    @staticmethod
    def get_public_vendor(vendor_id: int) -> Dict[str, Any]:
        with read_only_session(explicit_shard_id="shard_A") as routed:
            vendor = IdentityRepository.get_vendor_by_id(routed.session, vendor_id)
            if not vendor:
                raise ResourceNotFoundError("Vendor", vendor_id)
            return {
                "id": vendor.id,
                "store_name": vendor.store_name,
                "description": vendor.description,
                "status": vendor.status,
            }

    @staticmethod
    def update_vendor_profile(user_id: int, req: VendorProfileUpdateRequest) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            vendor = IdentityRepository.get_vendor_by_user_id(routed.session, user_id)
            if not vendor:
                raise ResourceNotFoundError("VendorProfile", user_id)
            if req.store_name is not None:
                vendor.store_name = req.store_name
            if req.description is not None:
                vendor.description = req.description
            return {
                "id": vendor.id,
                "user_id": vendor.user_id,
                "store_name": vendor.store_name,
                "description": vendor.description,
                "status": vendor.status,
            }

    @staticmethod
    def set_vendor_approval(admin_id: int, vendor_id: int, decision: str) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            vendor = IdentityRepository.get_vendor_by_id(routed.session, vendor_id)
            if not vendor:
                raise ResourceNotFoundError("Vendor", vendor_id)
            vendor.status = decision
            IdentityRepository.record_audit_log(
                routed.session,
                actor_id=admin_id,
                actor_role="admin",
                action=f"VENDOR_{decision.upper()}",
                target_type="vendor",
                target_id=str(vendor_id),
                details_json=json.dumps({"store_name": vendor.store_name, "new_status": decision}),
            )
            return {"vendor_id": vendor.id, "store_name": vendor.store_name, "status": vendor.status}

    @staticmethod
    def update_user_status(admin_id: int, target_user_id: int, is_active: bool) -> Dict[str, Any]:
        with atomic_write_transaction(explicit_shard_id="shard_A") as routed:
            user = IdentityRepository.get_user_by_id(routed.session, target_user_id)
            if not user:
                raise ResourceNotFoundError("User", target_user_id)
            user.is_active = is_active
            IdentityRepository.record_audit_log(
                routed.session,
                actor_id=admin_id,
                actor_role="admin",
                action="USER_STATUS_CHANGE",
                target_type="user",
                target_id=str(target_user_id),
                details_json=json.dumps({"is_active": is_active}),
            )
            return {"id": user.id, "email": user.email, "is_active": user.is_active}

    @staticmethod
    def list_audit_logs(limit: int = 100) -> List[Dict[str, Any]]:
        with read_only_session(explicit_shard_id="shard_A", force_primary=True) as routed:
            rows = routed.session.scalars(
                select(AuditLogModel).order_by(AuditLogModel.id.desc()).limit(limit)
            ).all()
            return [
                {
                    "id": r.id,
                    "actor_id": r.actor_id,
                    "actor_role": r.actor_role,
                    "action": r.action,
                    "target_type": r.target_type,
                    "target_id": r.target_id,
                    "details": json.loads(r.details_json),
                    "created_at": r.created_at.isoformat() if r.created_at else None,
                }
                for r in rows
            ]
