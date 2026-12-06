from pydantic import BaseModel
from typing import Optional

from typing import Optional, Literal
from pydantic import BaseModel

class PortfolioCreate(BaseModel):
    title: str
    description: Optional[str] = None
    category: Optional[str] = None
    image_url: Optional[str] = None
    project_url: Optional[str] = None
    business_id: int


class PortfolioUpdate(BaseModel):
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    image_url: Optional[str] = None
    project_url: Optional[str] = None
    is_visible: Optional[bool] = None


class PortfolioResponse(BaseModel):
    id: int
    business_id: int
    title: str
    description: Optional[str]
    category: Optional[str]
    image_url: Optional[str]
    project_url: Optional[str]
    is_visible: bool

    model_config = {"from_attributes": True}


class ProductCreate(BaseModel):
    business_id: int
    name: str
    description: Optional[str] = None
    category: Optional[str] = None
    price: Optional[float] = None

    currency: Literal[
        "INR",
        "USD",
        "AED",
        "GBP",
        "EUR",
        "SGD",
        "LKR"
    ] = "INR"

    image_url: Optional[str] = None
    contact_url: Optional[str] = None

class ProductUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None
    price: Optional[float] = None
    image_url: Optional[str] = None
    contact_url: Optional[str] = None
    currency: Optional[
        Literal["INR", "USD", "AED", "GBP", "EUR", "SGD", "LKR"]
    ] = None
    is_visible: Optional[bool] = None


class ProductResponse(ProductCreate):
    id: int
    is_visible: bool

    model_config = {"from_attributes": True}


from pydantic import BaseModel, Field
from typing import Optional


class TestimonialCreate(BaseModel):
    business_id: int
    customer_name: str
    feedback: str
    rating: int = Field(default=5, ge=1, le=5)
    photo_url: Optional[str] = None


class TestimonialUpdate(BaseModel):
    customer_name: Optional[str] = None
    feedback: Optional[str] = None
    rating: Optional[int] = Field(default=None, ge=1, le=5)
    photo_url: Optional[str] = None
    is_visible: Optional[bool] = None


class TestimonialResponse(TestimonialCreate):
    id: int
    is_visible: bool

    model_config = {"from_attributes": True}


from pydantic import BaseModel, EmailStr
from typing import Optional

class EnquiryUpdate(BaseModel):
    status: str

    
class EnquiryCreate(BaseModel):
    business_id: int
    name: str
    email: EmailStr
    phone: Optional[str] = None
    message: str


class EnquiryStatusUpdate(BaseModel):
    status: str


class EnquiryResponse(BaseModel):
    id: int
    business_id: int
    name: str
    email: str
    phone: Optional[str]
    message: str
    status: str

    model_config = {"from_attributes": True}

from pydantic import BaseModel
from typing import Optional


class BusinessCreate(BaseModel):
    name: str
    username: str
    bio: Optional[str] = None
    category: Optional[str] = None
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    social_links: dict = {}
    theme: str = "violet"


class BusinessUpdate(BaseModel):
    name: Optional[str] = None
    username: Optional[str] = None
    bio: Optional[str] = None
    category: Optional[str] = None
    logo_url: Optional[str] = None
    cover_url: Optional[str] = None
    email: Optional[str] = None
    phone: Optional[str] = None
    address: Optional[str] = None
    social_links: Optional[dict] = None
    theme: Optional[str] = None
    is_published: Optional[bool] = None


class BusinessResponse(BusinessCreate):
    id: int
    is_published: bool

    model_config = {"from_attributes": True}


class BusinessCreateResponse(BaseModel):
    business: BusinessResponse
    public_url: str

# Add these schemas to schemas.py. Keep your existing UserResponse schema.
from pydantic import BaseModel, EmailStr, Field, field_validator


class RegisterRequest(BaseModel):
    name: str = Field(min_length=2, max_length=150)
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    referral_code: str | None = None

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if len(value) < 2:
            raise ValueError("Name must contain at least 2 characters")
        return value

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()

    @field_validator("password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password cannot be blank")
        if len(value) < 8:
            raise ValueError("Password must be at least 8 characters")
        return value

    @field_validator("referral_code")
    @classmethod
    def normalize_referral_code(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.strip().upper()
        return code or None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class RefreshResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ForgotPasswordRequest(BaseModel):
    email: EmailStr

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value: EmailStr) -> str:
        return str(value).strip().lower()


class ResetPasswordRequest(BaseModel):
    token: str = Field(min_length=20, max_length=200)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password cannot be blank")
        return value


class ChangePasswordRequest(BaseModel):
    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)

    @field_validator("new_password")
    @classmethod
    def validate_password(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Password cannot be blank")
        return value



class UserResponse(BaseModel):
    id: int
    name: str
    email: EmailStr

    model_config = {"from_attributes": True}


from pydantic import BaseModel, Field
from typing import Optional


class CheckoutRequest(BaseModel):
    plan_code: str = Field(pattern="^(pro|business)$")


class VerifyPaymentRequest(BaseModel):
    razorpay_payment_id: str
    razorpay_subscription_id: str
    razorpay_signature: str


class CancelSubscriptionRequest(BaseModel):
    cancel_at_cycle_end: bool = True


class SubscriptionResponse(BaseModel):
    plan_code: str
    status: str

    trial_end: Optional[str] = None
    current_start: Optional[str] = None
    current_end: Optional[str] = None

    cancel_at_cycle_end: bool = False
    razorpay_subscription_id: Optional[str] = None


class PaymentHistoryItem(BaseModel):
    razorpay_payment_id: str
    amount: float
    currency: str
    status: str
    created_at: Optional[str] = None


from pydantic import BaseModel

class CheckoutAbandonRequest(BaseModel):
    razorpay_subscription_id: str



from typing import Literal
from pydantic import BaseModel, Field, EmailStr, model_validator


class FeedbackCreate(BaseModel):
    category: Literal[
        "feature_request",
        "bug_report",
        "improvement",
        "user_experience",
        "other",
    ]

    rating: int | None = Field(default=None, ge=1, le=5)

    message: str = Field(min_length=1, max_length=1000)

    email: EmailStr | None = None

    contact_permission: bool = False

    @model_validator(mode="after")
    def validate_contact_permission(self):
        if self.contact_permission and not self.email:
            raise ValueError(
                "Email is required if you agree to be contacted"
            )

        self.message = self.message.strip()

        if not self.message:
            raise ValueError("Feedback message cannot be empty")

        return self


class FeedbackResponse(BaseModel):
    id: int
    message: str
    status: str

from pydantic import BaseModel, Field, ConfigDict
from typing import Optional, Literal
from decimal import Decimal


class ServiceCreate(BaseModel):
    business_id: int

    type: Literal["service", "product"] = "service"

    name: str = Field(
        min_length=2,
        max_length=150,
    )

    description: Optional[str] = None

    price: Decimal = Field(
        ge=0,
        max_digits=12,
        decimal_places=2,
    )

    currency: Literal[
        "INR",
        "USD",
        "AED",
        "GBP",
        "EUR",
        "SGD",
        "LKR",
    ] = "INR"

    image_url: Optional[str] = None


class ServiceUpdate(BaseModel):
    type: Optional[Literal["service", "product"]] = None

    name: Optional[str] = Field(
        default=None,
        min_length=2,
        max_length=150,
    )

    description: Optional[str] = None
    price: Optional[Decimal] = Field(default=None, ge=0)

    currency: Optional[
        Literal["INR", "USD", "AED", "GBP", "EUR", "SGD", "LKR"]
    ] = None

    image_url: Optional[str] = None
    is_visible: Optional[bool] = None


class ServiceResponse(ServiceCreate):
    id: int
    is_visible: bool

    model_config = ConfigDict(from_attributes=True)


from pydantic import BaseModel, Field


class AICreditDeductRequest(BaseModel):
    credits: int = Field(gt=0)
    description: str = Field(
        default="AI credit usage",
        max_length=255
    )
    reference_id: str | None = Field(
        default=None,
        max_length=150
    )
    idempotency_key: str = Field(
        min_length=1,
        max_length=150
    )


class AICreditRefundRequest(BaseModel):
    reference_id: str = Field(min_length=1, max_length=150)
    idempotency_key: str = Field(min_length=1, max_length=150)
    description: str = Field(
        default="Refund for failed AI generation",
        max_length=255
    )
