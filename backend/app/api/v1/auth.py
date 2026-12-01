"""Auth routes: register (patients only), login, refresh (rotating), logout, me, change-password."""
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.deps import get_current_user, get_current_user_allow_pwchange
from app.core.rate_limit import rate_limit
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import (ChangePasswordRequest, ForgotPasswordRequest, LoginRequest, LoginResponse, MfaDisableRequest, MfaEnableRequest, MfaSetupRequest,
                              MfaVerifyRequest, NotificationPrefs, RefreshRequest, RegisterRequest, ResetPasswordRequest, TokenOnly, TokenResponse,
                              UserResponse)
from app.services import auth_service
from app.services.auth_service import AuthError

router = APIRouter(prefix="/auth", tags=["auth"])


def _http(e: AuthError) -> HTTPException:
    return HTTPException(e.status_code, str(e))


@router.post("/register", response_model=UserResponse, status_code=status.HTTP_201_CREATED,
             dependencies=[Depends(rate_limit("register", 5, 60))])
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> User:
    try:
        org = await auth_service.resolve_org_for_registration(db, payload.lab)
        user = await auth_service.register_patient(db, payload.email, payload.password, payload.full_name, org.id)
    except AuthError as e:
        raise _http(e)
    await auth_service.send_verification(db, user)
    return user


@router.post("/login", response_model=LoginResponse, dependencies=[Depends(rate_limit("login", 10, 60))])
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        user = await auth_service.authenticate_user(db, payload.email, payload.password)
    except AuthError as e:
        raise _http(e)
    if user.mfa_enabled:                       # password was right: now ask for the code from the authenticator app
        return {"mfa_required": True, "mfa_token": auth_service.begin_mfa(user)}
    return await auth_service.issue_tokens(db, user)


@router.post("/mfa/verify", response_model=TokenResponse, dependencies=[Depends(rate_limit("mfa", 10, 60))])
async def mfa_verify(payload: MfaVerifyRequest, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        user = await auth_service.complete_mfa_login(db, payload.mfa_token, payload.code)
    except AuthError as e:
        raise _http(e)
    return await auth_service.issue_tokens(db, user)


@router.post("/mfa/setup", dependencies=[Depends(rate_limit("mfasetup", 10, 60))])
async def mfa_setup(payload: MfaSetupRequest, user: User = Depends(get_current_user_allow_pwchange), db: AsyncSession = Depends(get_db)) -> dict:
    try:
        return await auth_service.mfa_setup(db, user, payload.password)
    except AuthError as e:
        raise _http(e)


@router.post("/mfa/enable", dependencies=[Depends(rate_limit("mfaenable", 10, 60))])
async def mfa_enable(payload: MfaEnableRequest, user: User = Depends(get_current_user_allow_pwchange), db: AsyncSession = Depends(get_db)) -> dict:
    try:
        return {"recovery_codes": await auth_service.mfa_enable(db, user, payload.code),
                "note": "Save these one-time recovery codes somewhere safe. Each works once if you lose your phone. They are not shown again."}
    except AuthError as e:
        raise _http(e)


@router.post("/mfa/disable", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit("mfadis", 10, 60))])
async def mfa_disable(payload: MfaDisableRequest, user: User = Depends(get_current_user_allow_pwchange), db: AsyncSession = Depends(get_db)) -> None:
    try:
        await auth_service.mfa_disable(db, user, payload.password, payload.code)
    except AuthError as e:
        raise _http(e)


@router.post("/forgot-password", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(rate_limit("forgot", 5, 60))])
async def forgot_password(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)) -> dict:
    await auth_service.forgot_password(db, payload.email)
    return {"message": "If an account exists for that e-mail address, a reset link is on its way."}


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit("reset", 10, 60))])
async def reset_password(payload: ResetPasswordRequest, db: AsyncSession = Depends(get_db)) -> None:
    try:
        await auth_service.reset_password(db, payload.token, payload.new_password)
    except AuthError as e:
        raise _http(e)


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit("verify", 10, 60))])
async def verify_email(payload: TokenOnly, db: AsyncSession = Depends(get_db)) -> None:
    try:
        await auth_service.verify_email(db, payload.token)
    except AuthError as e:
        raise _http(e)


@router.post("/resend-verification", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(rate_limit("resend", 5, 60))])
async def resend_verification(payload: ForgotPasswordRequest, db: AsyncSession = Depends(get_db)) -> dict:
    await auth_service.resend_verification(db, payload.email)
    return {"message": "If that address needs confirming, a new link is on its way."}


@router.patch("/me/notifications", response_model=UserResponse)
async def set_notification_prefs(payload: NotificationPrefs, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)) -> User:
    """Choose how to be told that a report or scan is ready. Messages never contain results."""
    if (payload.notify_sms or payload.notify_whatsapp) and not payload.phone:
        raise HTTPException(422, "Add a mobile number (with country code) to get SMS or WhatsApp messages.")
    user.phone, user.notify_email, user.notify_sms, user.notify_whatsapp = payload.phone, payload.notify_email, payload.notify_sms, payload.notify_whatsapp
    await db.commit()
    return user


@router.post("/refresh", response_model=TokenResponse, dependencies=[Depends(rate_limit("refresh", 30, 60))])
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> dict:
    try:
        return await auth_service.rotate_refresh_token(db, payload.refresh_token)
    except AuthError as e:
        raise _http(e)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> None:
    await auth_service.logout(db, payload.refresh_token)


@router.get("/me", response_model=UserResponse)
async def me(current_user: User = Depends(get_current_user_allow_pwchange), db: AsyncSession = Depends(get_db)) -> UserResponse:
    from sqlalchemy import select
    from app.models.org import Organization
    org_name = (await db.execute(select(Organization.name).where(Organization.id == current_user.organization_id))).scalar_one_or_none()
    return UserResponse.model_validate(current_user).model_copy(update={"organization_name": org_name})


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT, dependencies=[Depends(rate_limit("chpw", 10, 60))])
async def change_password(payload: ChangePasswordRequest, user: User = Depends(get_current_user_allow_pwchange),
                          db: AsyncSession = Depends(get_db)) -> None:
    try:
        await auth_service.change_password(db, user, payload.current_password, payload.new_password)
    except AuthError as e:
        raise _http(e)
