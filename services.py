from typing import List

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database import get_db
from security import get_current_user

from schemas import (
    ServiceCreate,
    ServiceUpdate,
    ServiceResponse,
)

from crud_services import (
    create_service,
    get_services,
    get_service,
    update_service,
    delete_service,
)


router = APIRouter(
    prefix="/api/v1/services",
    tags=["Services"],
)


@router.post(
    "/",
    response_model=ServiceResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_service_route(
    data: ServiceCreate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    service = create_service(
        db=db,
        data=data,
        user_id=current_user.id,
    )

    if not service:
        raise HTTPException(
            status_code=404,
            detail="Business not found or access denied",
        )

    return service


@router.get(
    "/business/{business_id}",
    response_model=List[ServiceResponse],
)
def list_services_route(
    business_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    services = get_services(
        db=db,
        business_id=business_id,
        user_id=current_user.id,
    )

    if services is None:
        raise HTTPException(
            status_code=404,
            detail="Business not found or access denied",
        )

    return services


@router.get(
    "/{service_id}",
    response_model=ServiceResponse,
)
def get_service_route(
    service_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    service = get_service(
        db=db,
        service_id=service_id,
        user_id=current_user.id,
    )

    if not service:
        raise HTTPException(
            status_code=404,
            detail="Service not found",
        )

    return service


@router.patch(
    "/{service_id}",
    response_model=ServiceResponse,
)
def update_service_route(
    service_id: int,
    data: ServiceUpdate,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    service = update_service(
        db=db,
        service_id=service_id,
        data=data,
        user_id=current_user.id,
    )

    if not service:
        raise HTTPException(
            status_code=404,
            detail="Service not found",
        )

    return service


@router.delete(
    "/{service_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_service_route(
    service_id: int,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    deleted = delete_service(
        db=db,
        service_id=service_id,
        user_id=current_user.id,
    )

    if not deleted:
        raise HTTPException(
            status_code=404,
            detail="Service not found",
        )

    return None