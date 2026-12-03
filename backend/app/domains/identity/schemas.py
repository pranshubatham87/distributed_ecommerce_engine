from typing import List, Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    email: str
    full_name: str
    password: str = Field(min_length=6)
    role: str = "customer"
    store_name: Optional[str] = None
    store_description: Optional[str] = ""


class LoginRequest(BaseModel):
    email: str
    password: str


class RefreshTokenRequest(BaseModel):
    refresh_token: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    email: str
    reset_token: str
    new_password: str = Field(min_length=6)


class ProfileUpdateRequest(BaseModel):
    full_name: Optional[str] = None


class AddressCreateRequest(BaseModel):
    label: str
    line1: str
    city: str
    state: str
    postal_code: str
    country: str = "IN"
    is_default: bool = False


class VendorProfileUpdateRequest(BaseModel):
    store_name: Optional[str] = None
    description: Optional[str] = None


class UserStatusUpdateRequest(BaseModel):
    is_active: bool
