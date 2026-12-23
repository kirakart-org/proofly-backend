
from datetime import datetime, timezone

from fastapi import HTTPException
from sqlalchemy.orm import Session
from sqlalchemy.exc import IntegrityError

from models import AICreditWallet, AICreditTransaction


GENERATION_COST = 10


# ---------------------------------------------------------
# WALLET BALANCE
# ---------------------------------------------------------

def get_wallet_balance(db: Session, user_id: int) -> dict:
    wallet = (
        db.query(AICreditWallet)
        .filter(AICreditWallet.user_id == user_id)
        .first()
    )

    if not wallet:
        raise HTTPException(
            status_code=404,
            detail="AI credit wallet not found",
        )

    monthly = wallet.monthly_credits_balance
    purchased = wallet.purchased_credits_balance

    return {
        "monthly_credits_balance": monthly,
        "purchased_credits_balance": purchased,
        "total_available_credits": monthly + purchased,
    }


# ---------------------------------------------------------
# DEDUCT GENERATION CREDITS
# ---------------------------------------------------------

def deduct_generation_credits(
    db: Session,
    user_id: int,
    reference_id: str,
) -> dict:

    if not reference_id or len(reference_id) > 150:
        raise HTTPException(
            status_code=400,
            detail="Invalid generation reference ID",
        )

    idempotency_key = f"generation-deduct:{reference_id}"

    try:
        # Lock wallet to prevent simultaneous spending.
        wallet = (
            db.query(AICreditWallet)
            .filter(AICreditWallet.user_id == user_id)
            .with_for_update()
            .first()
        )

        if not wallet:
            raise HTTPException(
                status_code=404,
                detail="AI credit wallet not found",
            )

        # Check whether this generation was already charged.
        existing = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == user_id,
                AICreditTransaction.idempotency_key == idempotency_key,
            )
            .first()
        )

        if existing:
            if (
                existing.transaction_type != "deduction"
                or existing.reference_id != reference_id
            ):
                raise HTTPException(
                    status_code=409,
                    detail="Generation idempotency conflict",
                )

            balance = get_wallet_balance(db, user_id)
            db.commit()

            return {
                "success": True,
                "already_processed": True,
                "reference_id": reference_id,
                "credits_deducted": GENERATION_COST,
                **balance,
            }

        available = (
            wallet.monthly_credits_balance
            + wallet.purchased_credits_balance
        )

        if available < GENERATION_COST:
            raise HTTPException(
                status_code=400,
                detail={
                    "code": "INSUFFICIENT_CREDITS",
                    "message": "Not enough AI credits",
                    "required_credits": GENERATION_COST,
                    "available_credits": available,
                },
            )

        # Spend monthly credits first.
        remaining = GENERATION_COST

        monthly_deduction = min(
            wallet.monthly_credits_balance,
            remaining,
        )

        wallet.monthly_credits_balance -= monthly_deduction
        remaining -= monthly_deduction

        # Spend purchased credits for the remaining amount.
        purchased_deduction = min(
            wallet.purchased_credits_balance,
            remaining,
        )

        wallet.purchased_credits_balance -= purchased_deduction

        # Prepare ledger entries.
        ledger_entries = []

        if monthly_deduction:
            ledger_entries.append({
                "bucket": "monthly",
                "amount": monthly_deduction,
                "balance": wallet.monthly_credits_balance,
            })

        if purchased_deduction:
            ledger_entries.append({
                "bucket": "purchased",
                "amount": purchased_deduction,
                "balance": wallet.purchased_credits_balance,
            })

        # Save ledger entries.
        # Only the first entry receives the idempotency key.
        for index, entry in enumerate(ledger_entries):
            db.add(
                AICreditTransaction(
                    user_id=user_id,
                    credit_bucket=entry["bucket"],
                    transaction_type="deduction",
                    amount=-entry["amount"],
                    balance_after=entry["balance"],
                    description="AI website generation",
                    reference_id=reference_id,
                    idempotency_key=(
                        idempotency_key if index == 0 else None
                    ),
                )
            )

        db.commit()
        db.refresh(wallet)

        return {
            "success": True,
            "already_processed": False,
            "reference_id": reference_id,
            "credits_deducted": GENERATION_COST,
            "monthly_credits_deducted": monthly_deduction,
            "purchased_credits_deducted": purchased_deduction,
            **get_wallet_balance(db, user_id),
        }

    except HTTPException:
        db.rollback()
        raise

    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="Duplicate credit transaction",
        )

    except Exception:
        db.rollback()
        raise HTTPException(
            status_code=500,
            detail="Unable to deduct AI credits",
        )


# ---------------------------------------------------------
# REFUND GENERATION CREDITS
# ---------------------------------------------------------

def refund_generation_credits(
    db: Session,
    user_id: int,
    reference_id: str,
) -> dict:

    if not reference_id or len(reference_id) > 150:
        raise HTTPException(
            status_code=400,
            detail="Invalid generation reference ID",
        )

    idempotency_key = f"generation-refund:{reference_id}"

    try:
        # Lock wallet during refund.
        wallet = (
            db.query(AICreditWallet)
            .filter(AICreditWallet.user_id == user_id)
            .with_for_update()
            .first()
        )

        if not wallet:
            raise HTTPException(
                status_code=404,
                detail="AI credit wallet not found",
            )

        # Prevent duplicate refunds.
        existing_refund = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == user_id,
                AICreditTransaction.idempotency_key == idempotency_key,
            )
            .first()
        )

        if existing_refund:
            balance = get_wallet_balance(db, user_id)
            db.commit()

            return {
                "success": True,
                "already_processed": True,
                "reference_id": reference_id,
                **balance,
            }

        # Find original deductions.
        deductions = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == user_id,
                AICreditTransaction.reference_id == reference_id,
                AICreditTransaction.transaction_type == "deduction",
            )
            .with_for_update()
            .all()
        )

        if not deductions:
            raise HTTPException(
                status_code=404,
                detail="Original credit deduction not found",
            )

        # Find deductions already refunded.
        previous_refunds = (
            db.query(AICreditTransaction)
            .filter(
                AICreditTransaction.user_id == user_id,
                AICreditTransaction.reference_id == reference_id,
                AICreditTransaction.transaction_type == "refund",
            )
            .with_for_update()
            .all()
        )

        refunded_ids = {
            int(refund.metadata_json["original_deduction_id"])
            for refund in previous_refunds
            if refund.metadata_json
            and refund.metadata_json.get("original_deduction_id")
        }

        monthly_refunded = 0
        purchased_refunded = 0

        now = datetime.now(timezone.utc)
        period_end = wallet.billing_period_end

        if period_end and period_end.tzinfo is None:
            period_end = period_end.replace(tzinfo=timezone.utc)

        # Restore each original deduction only once.
        for deduction in deductions:

            if deduction.id in refunded_ids:
                continue

            amount = abs(deduction.amount)

            if amount <= 0:
                continue

            if deduction.credit_bucket == "monthly":

                # Monthly credits are not restored after
                # the original billing period has expired.
                if period_end and period_end <= now:
                    continue

                wallet.monthly_credits_balance += amount
                monthly_refunded += amount

            elif deduction.credit_bucket == "purchased":

                # Purchased credits do not expire here.
                wallet.purchased_credits_balance += amount
                purchased_refunded += amount

            else:
                continue

            db.add(
                AICreditTransaction(
                    user_id=user_id,
                    credit_bucket=deduction.credit_bucket,
                    transaction_type="refund",
                    amount=amount,
                    balance_after=(
                        wallet.monthly_credits_balance
                        if deduction.credit_bucket == "monthly"
                        else wallet.purchased_credits_balance
                    ),
                    description="Refund for failed AI website generation",
                    reference_id=reference_id,
                    idempotency_key=(
                        idempotency_key
                        if monthly_refunded + purchased_refunded == amount
                        else None
                    ),
                    metadata_json={
                        "original_deduction_id": deduction.id,
                    },
                )
            )

        if monthly_refunded == 0 and purchased_refunded == 0:
            raise HTTPException(
                status_code=409,
                detail="No refundable credits remain",
            )

        db.commit()
        db.refresh(wallet)

        return {
            "success": True,
            "already_processed": False,
            "reference_id": reference_id,
            "monthly_credits_refunded": monthly_refunded,
            "purchased_credits_refunded": purchased_refunded,
            **get_wallet_balance(db, user_id),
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
            detail="Unable to refund AI credits",
        )
