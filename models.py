from sqlalchemy import Column, Integer, String, Text, Boolean
from sqlalchemy import ForeignKey
from sqlalchemy.orm import relationship
# models.py imports
from sqlalchemy import UniqueConstraint
from sqlalchemy import (
    Column,
    Integer,
    String,
    Boolean,
    DateTime,
    ForeignKey,
    Numeric,
    JSON,
    Text,
    func,
)
from database import Base
from database import Base


class PortfolioProject(Base):
    __tablename__ = "portfolio_projects"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    title = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(100), nullable=True)
    image_url = Column(String(500), nullable=True)
    project_url = Column(String(500), nullable=True)

    is_visible = Column(Boolean, default=True)


from sqlalchemy import Float


class Product(Base):
    __tablename__ = "products"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)
    category = Column(String(100), nullable=True)

    price = Column(Float, nullable=True)
    currency = Column(String(3), nullable=False, default="INR")

    image_url = Column(String(500), nullable=True)
    contact_url = Column(String(500), nullable=True)

    is_visible = Column(Boolean, default=True)


class Testimonial(Base):
    __tablename__ = "testimonials"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    customer_name = Column(String(150), nullable=False)
    feedback = Column(Text, nullable=False)
    rating = Column(Integer, default=5)
    photo_url = Column(String(500), nullable=True)

    is_visible = Column(Boolean, default=True)

class Enquiry(Base):
    __tablename__ = "enquiries"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    name = Column(String(150), nullable=False)
    email = Column(String(255), nullable=False)
    phone = Column(String(30), nullable=True)
    message = Column(Text, nullable=False)

    status = Column(String(20), default="new")


from sqlalchemy import JSON


class Business(Base):
    __tablename__ = "businesses"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    name = Column(String(150), nullable=False)
    username = Column(String(100), unique=True, index=True, nullable=False)

    bio = Column(Text, nullable=True)
    category = Column(String(100), nullable=True)

    logo_url = Column(String(500), nullable=True)
    cover_url = Column(String(500), nullable=True)

    email = Column(String(255), nullable=True)
    phone = Column(String(30), nullable=True)
    address = Column(String(255), nullable=True)

    social_links = Column(JSON, default=dict)
    theme = Column(String(50), default="violet")

    is_published = Column(Boolean, default=False)
    published_at = Column(DateTime(timezone=True), nullable=True)
    qr_identifier = Column(String(32), unique=True, index=True, nullable=True)

    # Relationship with User
    user = relationship("User", back_populates="businesses")


from sqlalchemy import DateTime
from sqlalchemy.sql import func


class PageView(Base):
    __tablename__ = "page_views"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    viewed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False
    )

from sqlalchemy import DateTime
from sqlalchemy.sql import func
from sqlalchemy import Column, String


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    email = Column(String(255), unique=True, index=True, nullable=False)
    referral_code = Column(String(20), unique=True, nullable=True, index=True)

    hashed_password = Column(String(255), nullable=True)
    google_sub = Column(String(255), unique=True, nullable=True, index=True)
    auth_provider = Column(String(30), nullable=False, default="email")

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

    # One user can own multiple businesses
    businesses = relationship(
        "Business",
        back_populates="user",
        cascade="all, delete-orphan"
    )
    
from sqlalchemy import Column, Integer, String, DateTime, func

class RevokedToken(Base):
    __tablename__ = "revoked_tokens"

    id = Column(Integer, primary_key=True, index=True)
    token = Column(String, unique=True, nullable=False)
    revoked_at = Column(
        DateTime(timezone=True),
        server_default=func.now()
    )

class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    plan_code = Column(String(30), nullable=False)
    status = Column(String(30), nullable=False, default="trialing")
    referral_bonus_days = Column(Integer, nullable=False, default=0)

    razorpay_subscription_id = Column(
        String(100),
        unique=True,
        nullable=True,
        index=True,
    )

    trial_start = Column(DateTime(timezone=True), nullable=True)
    trial_end = Column(DateTime(timezone=True), nullable=True)

    current_start = Column(DateTime(timezone=True), nullable=True)
    current_end = Column(DateTime(timezone=True), nullable=True)

    cancel_at_cycle_end = Column(Boolean, default=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

class SubscriptionPayment(Base):
    __tablename__ = "subscription_payments"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    subscription_id = Column(
        Integer,
        ForeignKey("subscriptions.id"),
        nullable=False,
        index=True,
    )

    razorpay_payment_id = Column(
        String(100),
        unique=True,
        nullable=False,
        index=True,
    )

    amount = Column(Numeric(10, 2), nullable=False)
    currency = Column(String(10), default="INR")
    status = Column(String(30), nullable=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class RazorpayWebhookEvent(Base):
    __tablename__ = "razorpay_webhook_events"

    id = Column(Integer, primary_key=True, index=True)

    event_id = Column(
        String(150),
        unique=True,
        nullable=False,
        index=True,
    )

    event_type = Column(String(100), nullable=False)

    payload = Column(JSON, nullable=True)

    processed_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


from sqlalchemy import Column, String, Integer, DateTime, ForeignKey, Text
from sqlalchemy.sql import func
from database import Base


class AuthSession(Base):
    __tablename__ = "auth_sessions"

    id = Column(String(36), primary_key=True)  # UUID string
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    refresh_token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    last_used_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    revoked_at = Column(DateTime(timezone=True), nullable=True, index=True)
    user_agent = Column(Text, nullable=True)
    ip_address = Column(String(64), nullable=True)


class AuthActionToken(Base):
    __tablename__ = "auth_action_tokens"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    purpose = Column(String(30), nullable=False, index=True)  # password_reset
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    expires_at = Column(DateTime(timezone=True), nullable=False, index=True)
    used_at = Column(DateTime(timezone=True), nullable=True)


from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text
from sqlalchemy.sql import func
from database import Base


class Feedback(Base):
    __tablename__ = "feedback"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id"),
        nullable=False,
        index=True,
    )

    category = Column(String(50), nullable=False)
    rating = Column(Integer, nullable=True)
    message = Column(Text, nullable=False)
    email = Column(String(255), nullable=True)
    contact_permission = Column(Boolean, nullable=False, default=False)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )


class Referral(Base):
    __tablename__ = "referrals"

    id = Column(Integer, primary_key=True, index=True)

    referrer_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    referred_user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="SET NULL"),
        nullable=True,
    )

    status = Column(String(20), nullable=False, default="pending")

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    qualified_at = Column(DateTime(timezone=True), nullable=True)


class ReferralReward(Base):
    __tablename__ = "referral_rewards"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    milestone_count = Column(Integer, nullable=False)
    reward_days = Column(Integer, nullable=False, default=30)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "milestone_count",
            name="uq_referral_reward_milestone",
        ),
    )


class Service(Base):
    __tablename__ = "services"

    id = Column(Integer, primary_key=True, index=True)

    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    type = Column(
        String(20),
        nullable=False,
        default="service",
    )

    name = Column(String(150), nullable=False)
    description = Column(Text, nullable=True)

    price = Column(Numeric(12, 2), nullable=False, default=0)
    currency = Column(String(3), nullable=False, default="INR")

    image_url = Column(String(500), nullable=True)

    is_visible = Column(Boolean, nullable=False, default=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )



class AICreditWallet(Base):
    __tablename__ = "ai_credit_wallets"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )

    # Monthly subscription credits
    monthly_credits_balance = Column(
        Integer,
        nullable=False,
        default=0,
    )

    # Separately purchased credits
    purchased_credits_balance = Column(
        Integer,
        nullable=False,
        default=0,
    )

    # Monthly allowance based on the current plan
    monthly_credit_allowance = Column(
        Integer,
        nullable=False,
        default=0,
    )

    billing_period_start = Column(DateTime(timezone=True), nullable=True)
    billing_period_end = Column(DateTime(timezone=True), nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AICreditTransaction(Base):
    __tablename__ = "ai_credit_transactions"

    id = Column(Integer, primary_key=True, index=True)

    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # monthly or purchased
    credit_bucket = Column(String(20), nullable=False)

    # allocation, deduction, refund, purchase, expiry, adjustment
    transaction_type = Column(String(30), nullable=False)

    # Positive = credits added; negative = credits deducted
    amount = Column(Integer, nullable=False)

    # Balance of the relevant bucket after this transaction
    balance_after = Column(Integer, nullable=False)

    description = Column(String(255), nullable=True)

    # Optional reference to an AI request, payment, or subscription event
    reference_id = Column(String(150), nullable=True)

    # Prevents duplicate processing of the same event
    idempotency_key = Column(String(150), unique=True, nullable=True)

    metadata_json = Column(JSON, nullable=True)

    created_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )


from sqlalchemy import Index


class StudioWebsiteDocument(Base):
    """Canonical Studio draft plus an independent published snapshot for one business."""

    __tablename__ = "studio_website_documents"

    id = Column(Integer, primary_key=True, index=True)
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,
        index=True,
    )
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    schema_version = Column(Integer, nullable=False, default=1)
    draft_studio_data = Column(JSON, nullable=False)
    draft_revision = Column(Integer, nullable=False, default=1)
    draft_updated_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    source_session_id = Column(Integer, ForeignKey("ai_website_sessions.id", ondelete="SET NULL"), nullable=True)
    generation_id = Column(String(64), nullable=True)
    published_studio_data = Column(JSON, nullable=True)
    published_schema_version = Column(Integer, nullable=True)
    published_revision = Column(Integer, nullable=True)
    published_at = Column(DateTime(timezone=True), nullable=True)
    published_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AIWebsiteSession(Base):
    __tablename__ = "ai_website_sessions"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    business_id = Column(
        Integer,
        ForeignKey("businesses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    status = Column(String(30), nullable=False, default="created")
    current_step = Column(String(100), nullable=True)

    website_json = Column(JSON, nullable=True)
    version = Column(Integer, nullable=False, default=1)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )


class AIWebsiteMessage(Base):
    __tablename__ = "ai_website_messages"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("ai_website_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    message_metadata = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class AIWebsiteEvent(Base):
    __tablename__ = "ai_website_events"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(
        Integer,
        ForeignKey("ai_website_sessions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    event_type = Column(String(100), nullable=False)
    payload = Column(JSON, nullable=True)

    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    __table_args__ = (
        Index("ix_ai_website_events_session_id_id", "session_id", "id"),
    )
