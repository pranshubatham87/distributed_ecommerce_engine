from typing import List, Optional
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload
from app.domains.identity.models import (
    AuditLogModel,
    SessionTokenModel,
    UserAddressModel,
    UserModel,
    VendorModel,
)


class IdentityRepository:
    @staticmethod
    def get_user_by_email(session: Session, email: str) -> Optional[UserModel]:
        return session.scalar(select(UserModel).where(UserModel.email == email))

    @staticmethod
    def get_user_by_id(session: Session, user_id: int) -> Optional[UserModel]:
        return session.scalar(
            select(UserModel)
            .options(selectinload(UserModel.addresses))
            .where(UserModel.id == user_id)
        )

    @staticmethod
    def list_users(session: Session, limit: int = 100) -> List[UserModel]:
        return list(session.scalars(select(UserModel).order_by(UserModel.id.asc()).limit(limit)).all())

    @staticmethod
    def get_vendor_by_user_id(session: Session, user_id: int) -> Optional[VendorModel]:
        return session.scalar(select(VendorModel).where(VendorModel.user_id == user_id))

    @staticmethod
    def get_vendor_by_id(session: Session, vendor_id: int) -> Optional[VendorModel]:
        return session.scalar(select(VendorModel).where(VendorModel.id == vendor_id))

    @staticmethod
    def list_pending_vendors(session: Session) -> List[VendorModel]:
        return list(session.scalars(select(VendorModel).where(VendorModel.status == "pending")).all())

    @staticmethod
    def record_audit_log(
        session: Session,
        actor_id: int,
        actor_role: str,
        action: str,
        target_type: str,
        target_id: str,
        details_json: str = "{}",
    ) -> AuditLogModel:
        entry = AuditLogModel(
            actor_id=actor_id,
            actor_role=actor_role,
            action=action,
            target_type=target_type,
            target_id=str(target_id),
            details_json=details_json,
        )
        session.add(entry)
        return entry
