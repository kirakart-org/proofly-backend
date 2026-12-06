
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from database import get_db
from models import AICreditWallet, User
from auth_routes import get_current_user  # Adjust this import to your project

from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError

from models import AICreditTransaction
from schemas import AICreditDeductRequest
from schemas import AICreditRefundRequest
router = APIRouter(
    prefix="/api/v1/ai-credits",
    tags=["AI Credits"],
)


@router.get("/wallet")
def get_ai_credit_wallet(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    wallet = (
        db.query(AICreditWallet)
        .filter(AICreditWallet.user_id == current_user.id)
        .first()
    )

    if not wallet:
        raise HTTPException(
            status_code=404,
            detail="AI credit wallet not found",
        )

    total_available = (
        wallet.monthly_credits_balance
        + wallet.purchased_credits_balance
    )

    return {
        "user_id": current_user.id,
        "monthly_credits_balance": wallet.monthly_credits_balance,
        "purchased_credits_balance": wallet.purchased_credits_balance,
        "total_available_credits": total_available,
        "monthly_credit_allowance": wallet.monthly_credit_allowance,
        "billing_period_start": wallet.billing_period_start,
        "billing_period_end": wallet.billing_period_end,
    }

@router.post("/deduct")
def deduct_ai_credits(
    data: AICreditDeductRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        # 1. Check whether this request was already processed
        existing_transaction = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == current_user.id,
                AICreditTransaction.idempotency_key == data.idempotency_key,
            )
            .first()
        )

        if existing_transaction:
            wallet = (
                db.query(AICreditWallet)
                .filter(AICreditWallet.user_id == current_user.id)
                .first()
            )

            if not wallet:
                raise HTTPException(
                    status_code=404,
                    detail="AI credit wallet not found",
                )

            return {
                "success": True,
                "already_processed": True,
                "message": "This deduction was already processed",
                "total_available_credits": (
                    wallet.monthly_credits_balance
                    + wallet.purchased_credits_balance
                ),
            }

        # 2. Lock the wallet row to prevent concurrent overspending
        wallet = (
            db.query(AICreditWallet)
            .filter(AICreditWallet.user_id == current_user.id)
            .with_for_update()
            .first()
        )

        if not wallet:
            raise HTTPException(
                status_code=404,
                detail="AI credit wallet not found",
            )

        total_available = (
            wallet.monthly_credits_balance
            + wallet.purchased_credits_balance
        )

        # 3. Check available balance
        if total_available < data.credits:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "INSUFFICIENT_CREDITS",
                    "message": "Not enough AI credits",
                    "required_credits": data.credits,
                    "available_credits": total_available,
                },
            )

        remaining = data.credits
        ledger_entries = []

        # 4. Deduct monthly credits first
        monthly_deduction = min(
            wallet.monthly_credits_balance,
            remaining,
        )

        if monthly_deduction > 0:
            wallet.monthly_credits_balance -= monthly_deduction
            remaining -= monthly_deduction

            ledger_entries.append({
                "credit_bucket": "monthly",
                "amount": -monthly_deduction,
                "balance_after": wallet.monthly_credits_balance,
            })

        # 5. Deduct purchased credits if needed
        purchased_deduction = min(
            wallet.purchased_credits_balance,
            remaining,
        )

        if purchased_deduction > 0:
            wallet.purchased_credits_balance -= purchased_deduction

            ledger_entries.append({
                "credit_bucket": "purchased",
                "amount": -purchased_deduction,
                "balance_after": wallet.purchased_credits_balance,
            })

        # 6. Record ledger entries.
        # The idempotency key is stored on the first entry only,
        # because the database column is unique.
        for index, entry in enumerate(ledger_entries):
            transaction = AICreditTransaction(
                user_id=current_user.id,
                credit_bucket=entry["credit_bucket"],
                transaction_type="deduction",
                amount=entry["amount"],
                balance_after=entry["balance_after"],
                description=data.description,
                reference_id=data.reference_id,
                idempotency_key=(
                    data.idempotency_key if index == 0 else None
                ),
            )
            db.add(transaction)

        db.commit()
        db.refresh(wallet)

        return {
            "success": True,
            "already_processed": False,
            "message": "AI credits deducted successfully",
            "credits_requested": data.credits,
            "monthly_credits_deducted": monthly_deduction,
            "purchased_credits_deducted": purchased_deduction,
            "monthly_credits_balance": wallet.monthly_credits_balance,
            "purchased_credits_balance": wallet.purchased_credits_balance,
            "total_available_credits": (
                wallet.monthly_credits_balance
                + wallet.purchased_credits_balance
            ),
        }

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate credit transaction or database conflict",
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to process AI credit deduction",
        )



from datetime import datetime, timezone

@router.post("/refund")
def refund_ai_credits(
    data: AICreditRefundRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    try:
        # Lock the wallet first. This serializes refunds for this user.
        wallet = (
            db.query(AICreditWallet)
            .filter(AICreditWallet.user_id == current_user.id)
            .with_for_update()
            .first()
        )

        if not wallet:
            raise HTTPException(
                status_code=404,
                detail="AI credit wallet not found",
            )

        # Check duplicate refund after obtaining the wallet lock.
        existing_refund = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == current_user.id,
                AICreditTransaction.idempotency_key == data.idempotency_key,
            )
            .first()
        )

        if existing_refund:
            db.rollback()
            raise HTTPException(
                status_code=409,
                detail="This refund has already been processed",
            )

        # Lock original deductions.
        deductions = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == current_user.id,
                AICreditTransaction.reference_id == data.reference_id,
                AICreditTransaction.transaction_type == "deduction",
            )
            .with_for_update()
            .all()
        )

        if not deductions:
            raise HTTPException(
                status_code=404,
                detail="Original deduction not found",
            )

        # Find all previous refunds for this operation.
        previous_refunds = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == current_user.id,
                AICreditTransaction.reference_id == data.reference_id,
                AICreditTransaction.transaction_type == "refund",
            )
            .all()
        )

        refunded_ids = set()

        for refund in previous_refunds:
            metadata = refund.metadata_json or {}
            deduction_id = metadata.get("original_deduction_id")

            if deduction_id is not None:
                refunded_ids.add(deduction_id)

        monthly_refund = 0
        purchased_refund = 0
        now = datetime.now(timezone.utc)

        for deduction in deductions:
            if deduction.id in refunded_ids:
                continue

            refund_amount = abs(deduction.amount)

            # Monthly credits should not be restored after
            # their billing period has expired.
            if deduction.credit_bucket == "monthly":
                period_end = wallet.billing_period_end

                if period_end is not None:
                    if period_end.tzinfo is None:
                        period_end = period_end.replace(
                            tzinfo=timezone.utc
                        )

                    if period_end <= now:
                        continue

                wallet.monthly_credits_balance += refund_amount
                monthly_refund += refund_amount

                bucket = "monthly"

            elif deduction.credit_bucket == "purchased":
                wallet.purchased_credits_balance += refund_amount
                purchased_refund += refund_amount

                bucket = "purchased"

            else:
                continue

            db.add(
                AICreditTransaction(
                    user_id=current_user.id,
                    credit_bucket=bucket,
                    transaction_type="refund",
                    amount=refund_amount,
                    balance_after=(
                        wallet.monthly_credits_balance
                        if bucket == "monthly"
                        else wallet.purchased_credits_balance
                    ),
                    description=data.description,
                    reference_id=data.reference_id,
                    idempotency_key=(
                        data.idempotency_key
                        if monthly_refund + purchased_refund == refund_amount
                        else None
                    ),
                    metadata_json={
                        "original_deduction_id": deduction.id
                    },
                )
            )

        if monthly_refund == 0 and purchased_refund == 0:
            raise HTTPException(
                status_code=409,
                detail="No refundable credits remain or monthly credits have expired",
            )

        db.commit()
        db.refresh(wallet)

        return {
            "success": True,
            "message": "AI credits refunded successfully",
            "reference_id": data.reference_id,
            "monthly_credits_refunded": monthly_refund,
            "purchased_credits_refunded": purchased_refund,
            "monthly_credits_balance": wallet.monthly_credits_balance,
            "purchased_credits_balance": wallet.purchased_credits_balance,
            "total_available_credits": (
                wallet.monthly_credits_balance
                + wallet.purchased_credits_balance
            ),
        }

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate refund transaction",
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to process AI credit refund",
        )
