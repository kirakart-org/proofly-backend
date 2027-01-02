from fastapi import FastAPI, Depends
from sqlalchemy import text
from sqlalchemy.orm import Session
from sqlalchemy.orm import Session
from database import get_db
from models import PortfolioProject
from schemas import PortfolioCreate, PortfolioUpdate, PortfolioResponse
from models import Product
from schemas import ProductCreate, ProductUpdate, ProductResponse
from models import Testimonial
from models import PageView
from models import RevokedToken
from auth_routes import router as auth_router
from dotenv import load_dotenv
from datetime import datetime, timezone
from ai_credit_routes import router as ai_credit_router
from ai.website_builder.routes import router as website_builder_router
from ai.design_engine.routes import router as studio_router
from ai.design_engine.public_routes import router as public_studio_router
from qr_routes import router as qr_router
load_dotenv()

from subscription_routes import (
    router as subscription_router,
    webhook_router,
)
import re

from sqlalchemy.exc import IntegrityError
from fastapi import HTTPException

from schemas import (
    TestimonialCreate,
    TestimonialUpdate,
    TestimonialResponse
)
from models import Enquiry
from schemas import (
    EnquiryCreate,
    EnquiryStatusUpdate,
    EnquiryResponse
)
from models import (
    Subscription,
    SubscriptionPayment,
    RazorpayWebhookEvent,
)
import os
import jwt
from fastapi import UploadFile, File
from cloudinary_service import upload_image

from datetime import datetime, timedelta, timezone
from pwdlib import PasswordHash

from fastapi import HTTPException, Depends
from sqlalchemy.orm import Session

from models import User
from schemas import RegisterRequest, LoginRequest, UserResponse
from models import Business, PortfolioProject, Product, Testimonial, Service
from services import router as services_router

 
from schemas import (
    BusinessResponse,
    PortfolioResponse,
    ProductResponse,
    TestimonialResponse,
    ServiceResponse,
)
from models import Business
from schemas import (
    BusinessCreate,
    BusinessUpdate,
    BusinessResponse,
    BusinessCreateResponse,
)
from database import engine, Base, get_db
from fastapi import HTTPException
from security import get_current_user
from models import User
from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from fastapi.middleware.cors import CORSMiddleware
from database import get_db
from models import Product, Testimonial, Enquiry, Business, User
from schemas import (
    ProductCreate, ProductUpdate,
    TestimonialCreate, TestimonialUpdate,
    EnquiryCreate, EnquiryUpdate
)
from fastapi import UploadFile, File
from cloudinary_service import upload_image
from security import get_current_user
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from subscription_service import create_trial
from subscription_service import (
    require_subscription_access,
    get_entitlement,
)
from models import AICreditWallet
from subscription_service import require_subscription_access
from feedback_routes import router as feedback_router
from fastapi import HTTPException
from sqlalchemy import func

from models import Subscription
from subscription_service import PLANS, get_user_subscription
from google_auth import router as google_auth_router
from referral_routes import router as referral_router
from admin.router import router as admin_router

from admin.feedback import router as admin_feedback_router
security = HTTPBearer()
app = FastAPI(
    title="Proofly API",
    description="Backend API for the Proofly platform",
    version="1.0.0"
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://proofly-page.vercel.app",
        "https://prooflynk.app",
        "https://www.prooflynk.app",
        "https://prooflynk-admin-dashboard.vercel.app",

        # Local React development
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:5174",
        "http://127.0.0.1:5174",
    ],
    allow_origin_regex=r"^https://[a-z0-9-]+\.prooflynk\.app$",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


app.include_router(auth_router)
app.include_router(subscription_router)
app.include_router(google_auth_router)
app.include_router(webhook_router)
app.include_router(feedback_router)
app.include_router(referral_router)
app.include_router(services_router)
app.include_router(ai_credit_router)
app.include_router(website_builder_router)
app.include_router(studio_router)
app.include_router(public_studio_router)
app.include_router(qr_router)
app.include_router(admin_router)
app.include_router(admin_feedback_router)
# Create database tables when models are added
Base.metadata.create_all(bind=engine)
password_hash = PasswordHash.recommended()

JWT_SECRET = os.getenv("JWT_SECRET")
JWT_ALGORITHM = os.getenv("JWT_ALGORITHM", "HS256")


@app.get("/")
def home():
    return {
        "message": "Welcome to Proofly API"
    }


@app.get("/api/v1/health")
def health_check(db: Session = Depends(get_db)):
    db.execute(text("SELECT 1"))

    return {
        "status": "healthy",
        "database": "connected"
    }

@app.post("/api/v1/uploads/image")
def upload_image_endpoint(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user)
):
    if not file.content_type or not file.content_type.startswith("image/"):
        raise HTTPException(
            status_code=400,
            detail="Please upload an image file"
        )

    try:
        result = upload_image(file.file)
        return result

    except Exception:
        raise HTTPException(
            status_code=500,
            detail="Image upload failed"
        )

@app.post("/api/v1/portfolio", response_model=PortfolioResponse)
def create_portfolio(
    data: PortfolioCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify that this business belongs to the logged-in user
    get_owned_business(
        db,
        data.business_id,
        current_user.id
    )

    # Get the user's latest subscription
    subscription = get_user_subscription(
        db,
        current_user.id
    )

    # Determine the portfolio limit for the current plan
    plan_code = (
        subscription.plan_code
        if subscription
        else "free_trial"
    )

    # Treat the free trial as Pro for content limits
    if plan_code == "free_trial":
        plan_code = "pro"

    plan = PLANS.get(plan_code)

    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Invalid subscription plan."
        )

    portfolio_limit = plan["limits"]["portfolio"]

    # Business plan has unlimited portfolio projects
    if portfolio_limit is not None:

        current_count = (
            db.query(func.count(PortfolioProject.id))
            .filter(
                PortfolioProject.business_id == data.business_id
            )
            .scalar()
        )

        if current_count >= portfolio_limit:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "PLAN_LIMIT_REACHED",
                    "message": (
                        f"Your {plan['name']} plan allows "
                        f"up to {portfolio_limit} portfolio projects."
                    ),
                    "limit": portfolio_limit,
                    "current": current_count,
                    "upgrade_plan": "business"
                }
            )

    # Create portfolio project
    project = PortfolioProject(**data.model_dump())

    db.add(project)
    db.commit()
    db.refresh(project)

    return project


@app.get("/api/v1/portfolio", response_model=list[PortfolioResponse])
def get_portfolio(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_business(
        db,
        business_id,
        current_user.id
    )

    return db.query(PortfolioProject).filter(
        PortfolioProject.business_id == business_id
    ).all()

@app.get(
    "/api/v1/portfolio/{project_id}",
    response_model=PortfolioResponse
)
def get_portfolio_project(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    project = get_owned_item(
        db,
        PortfolioProject,
        project_id,
        current_user.id
    )

    return project


@app.put(
    "/api/v1/portfolio/{project_id}",
    response_model=PortfolioResponse
)
def update_portfolio(
    project_id: int,
    data: PortfolioUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    project = get_owned_item(
        db,
        PortfolioProject,
        project_id,
        current_user.id
    )

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(project, key, value)

    db.commit()
    db.refresh(project)

    return project


@app.delete("/api/v1/portfolio/{project_id}")
def delete_portfolio(
    project_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    project = get_owned_item(
        db,
        PortfolioProject,
        project_id,
        current_user.id
    )

    db.delete(project)
    db.commit()

    return {"message": "Portfolio project deleted"}

@app.post("/api/v1/products")
def create_product(
    data: ProductCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify business ownership
    get_owned_business(
        db,
        data.business_id,
        current_user.id
    )

    # Get user's subscription
    subscription = get_user_subscription(
        db,
        current_user.id
    )

    plan_code = (
        subscription.plan_code
        if subscription
        else "free_trial"
    )

    # Free trial gets the same limits as Pro
    if plan_code == "free_trial":
        plan_code = "pro"

    plan = PLANS.get(plan_code)

    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Invalid subscription plan."
        )

    product_limit = plan["limits"]["products"]

    # Business plan has unlimited products
    if product_limit is not None:

        current_count = (
            db.query(func.count(Product.id))
            .filter(
                Product.business_id == data.business_id
            )
            .scalar()
        )

        if current_count >= product_limit:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "PLAN_LIMIT_REACHED",
                    "message": (
                        f"Your {plan['name']} plan allows "
                        f"up to {product_limit} products."
                    ),
                    "limit": product_limit,
                    "current": current_count,
                    "upgrade_plan": "business"
                }
            )

    # Create product
    product = Product(**data.model_dump())

    db.add(product)
    db.commit()
    db.refresh(product)

    return product


@app.get("/api/v1/products")
def get_products(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_business(db, business_id, current_user.id)

    return db.query(Product).filter(
        Product.business_id == business_id
    ).all()


@app.get("/api/v1/products/{product_id}")
def get_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    return get_owned_item(db, Product, product_id, current_user.id)


@app.put("/api/v1/products/{product_id}")
def update_product(
    product_id: int,
    data: ProductUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    product = get_owned_item(
        db, Product, product_id, current_user.id
    )

    update_data = data.model_dump(exclude_unset=True)

    for key, value in update_data.items():
        # Don't overwrite currency with null
        if key == "currency" and value is None:
            continue

        setattr(product, key, value)

    db.commit()
    db.refresh(product)

    return product


@app.delete("/api/v1/products/{product_id}")
def delete_product(
    product_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    product = get_owned_item(
        db, Product, product_id, current_user.id
    )

    db.delete(product)
    db.commit()
    return {"message": "Product deleted successfully"}


@app.post("/api/v1/testimonials")
def create_testimonial(
    data: TestimonialCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # Verify business ownership
    get_owned_business(
        db,
        data.business_id,
        current_user.id
    )

    # Get user's subscription
    subscription = get_user_subscription(
        db,
        current_user.id
    )

    plan_code = (
        subscription.plan_code
        if subscription
        else "free_trial"
    )

    # Free trial gets the same limits as Pro
    if plan_code == "free_trial":
        plan_code = "pro"

    plan = PLANS.get(plan_code)

    if not plan:
        raise HTTPException(
            status_code=400,
            detail="Invalid subscription plan."
        )

    testimonial_limit = plan["limits"]["testimonials"]

    # Business plan has unlimited testimonials
    if testimonial_limit is not None:

        current_count = (
            db.query(func.count(Testimonial.id))
            .filter(
                Testimonial.business_id == data.business_id
            )
            .scalar()
        )

        if current_count >= testimonial_limit:
            raise HTTPException(
                status_code=403,
                detail={
                    "code": "PLAN_LIMIT_REACHED",
                    "message": (
                        f"Your {plan['name']} plan allows "
                        f"up to {testimonial_limit} testimonials."
                    ),
                    "limit": testimonial_limit,
                    "current": current_count,
                    "upgrade_plan": "business"
                }
            )

    # Create testimonial
    testimonial = Testimonial(**data.model_dump())

    db.add(testimonial)
    db.commit()
    db.refresh(testimonial)

    return testimonial

@app.get("/api/v1/testimonials")
def get_testimonials(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_business(db, business_id, current_user.id)

    return db.query(Testimonial).filter(
        Testimonial.business_id == business_id
    ).all()

@app.put("/api/v1/testimonials/{testimonial_id}")
def update_testimonial(
    testimonial_id: int,
    data: TestimonialUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    testimonial = get_owned_item(
        db, Testimonial, testimonial_id, current_user.id
    )

    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(testimonial, key, value)

    db.commit()
    db.refresh(testimonial)
    return testimonial



@app.delete("/api/v1/testimonials/{testimonial_id}")
def delete_testimonial(
    testimonial_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    testimonial = get_owned_item(
        db, Testimonial, testimonial_id, current_user.id
    )

    db.delete(testimonial)
    db.commit()
    return {"message": "Testimonial deleted successfully"}

@app.post("/api/v1/enquiries")
def create_enquiry(
    data: EnquiryCreate,
    db: Session = Depends(get_db)
):
    business = db.query(Business).filter(
        Business.id == data.business_id,
        Business.is_published == True
    ).first()

    if not business:
        raise HTTPException(
            status_code=404,
            detail="Business not found"
        )

    enquiry = Enquiry(**data.model_dump())
    db.add(enquiry)
    db.commit()
    db.refresh(enquiry)
    return enquiry

@app.get("/api/v1/enquiries")
def get_enquiries(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    get_owned_business(db, business_id, current_user.id)

    return db.query(Enquiry).filter(
        Enquiry.business_id == business_id
    ).order_by(Enquiry.id.desc()).all()

@app.patch("/api/v1/enquiries/{enquiry_id}")
def update_enquiry(
    enquiry_id: int,
    data: EnquiryUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    enquiry = get_owned_item(
        db, Enquiry, enquiry_id, current_user.id
    )

    enquiry.status = data.status

    db.commit()
    db.refresh(enquiry)
    return enquiry

@app.delete("/api/v1/enquiries/{enquiry_id}")
def delete_enquiry(
    enquiry_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    enquiry = get_owned_item(
        db, Enquiry, enquiry_id, current_user.id
    )

    db.delete(enquiry)
    db.commit()
    return {"message": "Enquiry deleted successfully"}


@app.post("/api/v1/business", response_model=BusinessCreateResponse)
def create_business(
    data: BusinessCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    # 1. Check subscription access
    require_subscription_access(db, current_user.id)

    # 2. Get subscription plan limits
    entitlement = get_entitlement(db, current_user.id)
    business_limit = entitlement["limits"]["businesses"]

    # 3. Count existing businesses for this user
    current_count = (
        db.query(func.count(Business.id))
        .filter(Business.user_id == current_user.id)
        .scalar()
    )

    # 4. Enforce business creation limit
    if business_limit is not None and current_count >= business_limit:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "BUSINESS_LIMIT_REACHED",
                "message": (
                    f"Your {entitlement['plan']} plan allows "
                    f"up to {business_limit} businesses."
                ),
                "limit": business_limit,
                "current": current_count,
                "upgrade_plan": (
                    "pro" if entitlement["plan"] == "free_trial"
                    else "business"
                ),
            },
        )

    # 5. Check username availability
    existing = db.query(Business).filter(
        Business.username == data.username
    ).first()

    if existing:
        raise HTTPException(
            status_code=400,
            detail="Username already taken"
        )

    # 6. Create business
    business = Business(
        **data.model_dump(),
        user_id=current_user.id
    )

    db.add(business)
    db.commit()
    db.refresh(business)

    public_url = f"https://{business.username}.prooflynk.app"

    return {
        "business": business,
        "public_url": public_url,
    }

@app.get("/api/v1/business/me")
def get_my_business(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = db.query(Business).filter(
        Business.user_id == current_user.id
    ).first()

    if not business:
        return {"business": None}

    return {"business": business}

@app.get("/api/v1/business/{business_id}", response_model=BusinessResponse)
def get_business(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    business = get_owned_business(
        db,
        business_id,
        current_user.id
    )

    return business

def generate_unique_username(
    db: Session,
    business_name: str,
    current_business_id: int,
) -> str:
    """
    Generate an available URL slug from the business name.
    Example: The Daily Crumb -> the-daily-crumb
    """

    base_slug = business_name.lower().strip()

    base_slug = re.sub(r"[^a-z0-9]+", "-", base_slug)
    base_slug = base_slug.strip("-")

    if not base_slug:
        raise HTTPException(
            status_code=422,
            detail="Business name cannot generate a valid URL."
        )

    base_slug = base_slug[:80].rstrip("-")
    slug = base_slug
    counter = 2

    while True:
        existing = db.query(Business).filter(
            Business.username == slug,
            Business.id != current_business_id
        ).first()

        if not existing:
            return slug

        suffix = f"-{counter}"
        slug = f"{base_slug[:80 - len(suffix)]}{suffix}"
        counter += 1



@app.put(
    "/api/v1/business/{business_id}",
    response_model=BusinessResponse
)
def update_business(
    business_id: int,
    data: BusinessUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    business = get_owned_business(
        db,
        business_id,
        current_user.id,
    )

    update_data = data.model_dump(exclude_unset=True)

    # Check subscription when publishing
    if update_data.get("is_published") is True:
        require_subscription_access(
            db,
            current_user.id,
        )

    # Update business name
    if "name" in update_data:
        new_name = (update_data["name"] or "").strip()

        if not new_name:
            raise HTTPException(
                status_code=422,
                detail="Business name cannot be empty."
            )

        update_data["name"] = new_name

        # Automatically regenerate URL slug if username
        # was not explicitly supplied in the request.
        if "username" not in update_data:
            update_data["username"] = generate_unique_username(
                db=db,
                business_name=new_name,
                current_business_id=business.id,
            )

    # Handle manually supplied username
    if "username" in update_data:
        username = (update_data["username"] or "").strip().lower()

        username = re.sub(r"[^a-z0-9-]+", "-", username)
        username = re.sub(r"-+", "-", username).strip("-")

        if not username:
            raise HTTPException(
                status_code=422,
                detail="Please provide a valid username."
            )

        if len(username) > 80:
            raise HTTPException(
                status_code=422,
                detail="Username cannot exceed 80 characters."
            )

        existing = db.query(Business).filter(
            Business.username == username,
            Business.id != business.id
        ).first()

        if existing:
            raise HTTPException(
                status_code=409,
                detail="This business URL is already taken."
            )

        update_data["username"] = username

    # Apply updates to the existing business record
    for key, value in update_data.items():
        setattr(business, key, value)

    try:
        db.commit()
        db.refresh(business)

    except IntegrityError:
        db.rollback()

        raise HTTPException(
            status_code=409,
            detail="Business URL already exists. Please try another username."
        )

    return business


    
@app.get("/api/v1/business/check-username/{username}")
def check_username(
    username: str,
    db: Session = Depends(get_db)
):
    exists = db.query(Business).filter(
        Business.username == username
    ).first()

    return {"available": exists is None}

@app.get("/api/v1/pages/{username}")
def get_public_page(
    username: str,
    db: Session = Depends(get_db)
):
    business = db.query(Business).filter(
        Business.username == username,
        Business.is_published == True
    ).first()

    if not business:
        raise HTTPException(
            status_code=404,
            detail="Page not found"
        )

    # Check subscription using the business owner's user ID
    require_subscription_access(
        db=db,
        user_id=business.user_id
    )

    # Record page view after access is confirmed
    view = PageView(business_id=business.id)
    db.add(view)
    db.commit()

    portfolio = db.query(PortfolioProject).filter(
        PortfolioProject.business_id == business.id,
        PortfolioProject.is_visible == True
    ).all()

    products = db.query(Product).filter(
        Product.business_id == business.id,
        Product.is_visible == True
    ).all()

    services = db.query(Service).filter(
        Service.business_id == business.id,
        Service.is_visible == True
    ).all()

    testimonials = db.query(Testimonial).filter(
        Testimonial.business_id == business.id,
        Testimonial.is_visible == True
    ).all()

    return {
        "business": BusinessResponse.model_validate(business),
        "portfolio": [
            PortfolioResponse.model_validate(item)
            for item in portfolio
        ],
        "products": [
            ProductResponse.model_validate(item)
            for item in products
        ],
        "services": [
            ServiceResponse.model_validate(item)
            for item in services
        ],
        "testimonials": [
            TestimonialResponse.model_validate(item)
            for item in testimonials
        ]
    }

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session

from models import Business, User
from database import get_db
from security import get_current_user

@app.get("/api/v1/businesses/list")
def get_business_list(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    businesses = (
        db.query(Business)
        .filter(Business.user_id == current_user.id)
        .all()
    )

    return {
        "success": True,
        "total": len(businesses),
        "businesses": businesses
    }



from sqlalchemy import func
from models import (
    Business,
    PortfolioProject,
    Product,
    Testimonial,
    Enquiry,
    PageView
)


@app.get("/api/v1/dashboard")
def get_dashboard(
    business_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.user_id == current_user.id
    ).first()

    if not business:
        raise HTTPException(
            status_code=404,
            detail="Business not found"
        )

    portfolio_count = db.query(func.count(PortfolioProject.id)).filter(
        PortfolioProject.business_id == business_id
    ).scalar()

    product_count = db.query(func.count(Product.id)).filter(
        Product.business_id == business_id
    ).scalar()

    service_count = db.query(func.count(Service.id)).filter(
        Service.business_id == business_id
    ).scalar()

    testimonial_count = db.query(func.count(Testimonial.id)).filter(
        Testimonial.business_id == business_id
    ).scalar()

    enquiry_count = db.query(func.count(Enquiry.id)).filter(
        Enquiry.business_id == business_id
    ).scalar()

    page_view_count = db.query(func.count(PageView.id)).filter(
        PageView.business_id == business_id
    ).scalar()

    return {
        "business_name": business.name,
        "username": business.username,
        "is_published": business.is_published,
        "total_portfolio": portfolio_count,
        "total_products": product_count,
        "total_services": service_count,
        "total_testimonials": testimonial_count,
        "total_enquiries": enquiry_count,
        "total_page_views": page_view_count
    }




def create_access_token(user_id: int):
    expire = datetime.now(timezone.utc) + timedelta(days=7)

    payload = {
        "sub": str(user_id),
        "exp": expire
    }

    return jwt.encode(
        payload,
        JWT_SECRET,
        algorithm=JWT_ALGORITHM
    )




@app.post("/api/v1/auth/register")
def register(
    data: RegisterRequest,
    db: Session = Depends(get_db)
):
    existing_user = db.query(User).filter(
        User.email == data.email
    ).first()

    if existing_user:
        raise HTTPException(
            status_code=400,
            detail="Email already registered"
        )

    try:
        user = User(
            name=data.name,
            email=data.email,
            hashed_password=password_hash.hash(data.password)
        )

        db.add(user)
        db.flush()

        # Create free trial
        trial = create_trial(db, user.id)

        # Create AI wallet
        wallet = AICreditWallet(
            user_id=user.id,
            monthly_credits_balance=100,
            purchased_credits_balance=0,
            monthly_credit_allowance=100,
            billing_period_start=trial.trial_start,
            billing_period_end=trial.trial_end,
        )

        db.add(wallet)
        db.commit()
        db.refresh(user)

        token = create_access_token(user.id)

        return {
            "access_token": token,
            "token_type": "bearer",
            "user": UserResponse.model_validate(user)
        }

    except Exception:
        db.rollback()
        raise


@app.post("/api/v1/auth/login")
def login(
    data: LoginRequest,
    db: Session = Depends(get_db)
):
    user = db.query(User).filter(
        User.email == data.email
    ).first()

    if not user or not password_hash.verify(
        data.password,
        user.hashed_password
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password"
        )

    token = create_access_token(user.id)

    return {
        "access_token": token,
        "token_type": "bearer",
        "user": UserResponse.model_validate(user)
    }

@app.post("/api/v1/auth/logout")
def logout(
    credentials: HTTPAuthorizationCredentials = Depends(security),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    token = credentials.credentials

    existing = db.query(RevokedToken).filter(
        RevokedToken.token == token
    ).first()

    if not existing:
        db.add(RevokedToken(token=token))
        db.commit()

    return {"message": "Successfully logged out"}


def get_owned_business(
    db: Session,
    business_id: int,
    user_id: int
):
    business = db.query(Business).filter(
        Business.id == business_id,
        Business.user_id == user_id
    ).first()

    if not business:
        raise HTTPException(
            status_code=404,
            detail="Business not found"
        )

    return business


def get_owned_item(
    db: Session,
    model,
    item_id: int,
    user_id: int
):
    item = db.query(model).filter(
        model.id == item_id
    ).first()

    if not item:
        raise HTTPException(
            status_code=404,
            detail="Record not found"
        )

    get_owned_business(
        db,
        item.business_id,
        user_id
    )

    return item

