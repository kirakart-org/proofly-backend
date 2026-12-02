from sqlalchemy.orm import Session

from models import Service, Business
from schemas import ServiceCreate, ServiceUpdate


def create_service(db: Session, data: ServiceCreate, user_id: int):
    business = (
        db.query(Business)
        .filter(
            Business.id == data.business_id,
            Business.user_id == user_id,
        )
        .first()
    )

    if not business:
        return None

    service = Service(
        business_id=data.business_id,
        type=data.type,
        name=data.name,
        description=data.description,
        price=data.price,
        currency=data.currency,
        image_url=data.image_url,
    )

    db.add(service)
    db.commit()
    db.refresh(service)

    return service


def get_services(db: Session, business_id: int, user_id: int):
    business = (
        db.query(Business)
        .filter(
            Business.id == business_id,
            Business.user_id == user_id,
        )
        .first()
    )

    if not business:
        return None

    return (
        db.query(Service)
        .filter(Service.business_id == business_id)
        .order_by(Service.created_at.desc())
        .all()
    )


def get_service(db: Session, service_id: int, user_id: int):
    return (
        db.query(Service)
        .join(Business, Service.business_id == Business.id)
        .filter(
            Service.id == service_id,
            Business.user_id == user_id,
        )
        .first()
    )


def update_service(
    db: Session,
    service_id: int,
    data: ServiceUpdate,
    user_id: int,
):
    service = get_service(db, service_id, user_id)

    if not service:
        return None

    update_data = data.model_dump(exclude_unset=True)

    # Prevent changing the business_id through an update.
    update_data.pop("business_id", None)

    for field, value in update_data.items():
        setattr(service, field, value)

    db.commit()
    db.refresh(service)

    return service


def delete_service(db: Session, service_id: int, user_id: int):
    service = get_service(db, service_id, user_id)

    if not service:
        return False

    db.delete(service)
    db.commit()

    return True