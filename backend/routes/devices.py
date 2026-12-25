from typing import Optional

from fastapi import APIRouter, Body, Depends, HTTPException, Query, status

from schemas.device import (
    DeviceDeactivateRequest,
    DeviceDeactivateResponse,
    DeviceRegisterRequest,
    DeviceRegisterResponse,
)
from services.auth_service import get_current_user
from services.device_service import deactivate_device, register_device

router = APIRouter(prefix="/api/devices", tags=["Devices"])


@router.post("/register", response_model=DeviceRegisterResponse)
async def register_current_device(
    payload: DeviceRegisterRequest,
    current_user: dict = Depends(get_current_user),
):
    device = await register_device(
        user_oid=current_user["_id"],
        device_id=payload.device_id,
        fcm_token=payload.fcm_token,
        platform=payload.platform,
    )
    return DeviceRegisterResponse(
        status="registered",
        device_id=device["device_id"],
        platform=device["platform"],
        is_active=device["is_active"],
        created_at=device["created_at"],
        updated_at=device["updated_at"],
    )


@router.delete("/current", response_model=DeviceDeactivateResponse)
async def deactivate_current_device(
    payload: Optional[DeviceDeactivateRequest] = Body(default=None),
    device_id: Optional[str] = Query(default=None),
    current_user: dict = Depends(get_current_user),
):
    target_device_id = None
    if payload is not None:
        target_device_id = payload.device_id
    elif isinstance(device_id, str) and device_id.strip():
        target_device_id = device_id.strip()

    if not target_device_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="device_id is required",
        )

    deactivated = await deactivate_device(current_user["_id"], target_device_id)
    return DeviceDeactivateResponse(
        status="deactivated" if deactivated else "not_found",
        device_id=target_device_id,
        deactivated=deactivated,
    )
