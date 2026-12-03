from fastapi import APIRouter, Depends
from app.api.dependencies import get_current_actor
from app.domains.identity.schemas import (
    AddressCreateRequest,
    ForgotPasswordRequest,
    LoginRequest,
    ProfileUpdateRequest,
    RefreshTokenRequest,
    RegisterRequest,
    ResetPasswordRequest,
)
from app.domains.identity.service import IdentityService
from app.domains.notifications.service import NotificationService

router = APIRouter(tags=["Authentication & Customer Profile"])


@router.post("/auth/register", status_code=201)
def register(req: RegisterRequest):
    return IdentityService.register_user(req)


@router.post("/auth/login")
def login(req: LoginRequest):
    return IdentityService.login(req.email, req.password)


@router.post("/auth/refresh")
def refresh_token(req: RefreshTokenRequest):
    return IdentityService.refresh_access_token(req.refresh_token)


@router.post("/auth/logout")
def logout(req: RefreshTokenRequest):
    return IdentityService.logout(req.refresh_token)


@router.post("/auth/forgot-password")
def forgot_password(req: ForgotPasswordRequest):
    return IdentityService.request_password_reset(req.email)


@router.post("/auth/reset-password")
def reset_password(req: ResetPasswordRequest):
    return IdentityService.complete_password_reset(req.email, req.reset_token, req.new_password)


@router.get("/me")
def get_me(actor: dict = Depends(get_current_actor)):
    return IdentityService.get_profile(actor["user_id"])


@router.patch("/me")
def update_me(req: ProfileUpdateRequest, actor: dict = Depends(get_current_actor)):
    return IdentityService.update_profile(actor["user_id"], req)


@router.get("/me/addresses")
def list_my_addresses(actor: dict = Depends(get_current_actor)):
    profile = IdentityService.get_profile(actor["user_id"])
    return {"addresses": profile["addresses"]}


@router.post("/me/addresses", status_code=201)
def add_my_address(req: AddressCreateRequest, actor: dict = Depends(get_current_actor)):
    return IdentityService.add_address(actor["user_id"], req)


@router.get("/me/notifications")
def list_my_notifications(actor: dict = Depends(get_current_actor)):
    return {"notifications": NotificationService.list_notifications(actor["user_id"])}
