from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException


def date_window(from_date: date | None, to_date: date | None,
                timezone_name: str = "Asia/Kolkata"):
    try:
        tz = ZoneInfo(timezone_name)
    except ZoneInfoNotFoundError:
        raise HTTPException(status_code=400, detail="Unknown timezone_name")
    local_today = datetime.now(tz).date()
    end_day = to_date or local_today
    start_day = from_date or (end_day - timedelta(days=29))
    if start_day > end_day:
        raise HTTPException(status_code=400, detail="from_date must be on or before to_date")
    if (end_day - start_day).days > 730:
        raise HTTPException(status_code=400, detail="Date range cannot exceed 731 days")
    start = datetime.combine(start_day, time.min, tzinfo=tz).astimezone(timezone.utc)
    end = datetime.combine(end_day + timedelta(days=1), time.min, tzinfo=tz).astimezone(timezone.utc)
    return start, end, start_day, end_day


def iso(value):
    return value.isoformat() if value else None
