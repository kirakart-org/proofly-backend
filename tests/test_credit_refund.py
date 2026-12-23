
from uuid import uuid4
import sys
from pathlib import Path

# Add backend root directory to Python import path
BACKEND_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_ROOT))
from database import SessionLocal
from ai.website_builder.services.credit_service import (
    get_wallet_balance,
    deduct_generation_credits,
    refund_generation_credits,
)

db = SessionLocal()

reference_id = f"refund-test:{uuid4()}"

try:
    # 1. Capture initial balance
    before = get_wallet_balance(db, user_id=24)
    print("\nINITIAL WALLET:", before)

    # 2. Deduct 10 test credits
    deduction = deduct_generation_credits(
        db=db,
        user_id=24,
        reference_id=reference_id,
    )
    print("\nTEST DEDUCTION:", deduction)

    # 3. Refund the test credits
    refund = refund_generation_credits(
        db=db,
        user_id=24,
        reference_id=reference_id,
    )
    print("\nFIRST REFUND:", refund)

    # 4. Try the same refund again
    repeated_refund = refund_generation_credits(
        db=db,
        user_id=24,
        reference_id=reference_id,
    )
    print("\nSECOND REFUND:", repeated_refund)

    # 5. Verify final wallet balance
    after = get_wallet_balance(db, user_id=24)
    print("\nFINAL WALLET:", after)

    assert (
        before["monthly_credits_balance"]
        == after["monthly_credits_balance"]
    )

    assert (
        before["purchased_credits_balance"]
        == after["purchased_credits_balance"]
    )

    assert repeated_refund["already_processed"] is True

    print("\nSUCCESS: REFUND TEST PASSED")

except Exception as exc:
    print("\nTEST FAILED:", str(exc))
    print("REFERENCE ID:", reference_id)
    raise

finally:
    db.close()
