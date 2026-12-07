from datetime import date, timedelta
from dateutil.easter import easter
from dateutil.relativedelta import relativedelta


def italian_holiday(day):
    fixed = {(1,1),(1,6),(4,25),(5,1),(6,2),(8,15),(11,1),(12,8),(12,25),(12,26)}
    return ((day.month,day.day) in fixed or day == easter(day.year)+timedelta(days=1)
            or (day.year >= 2026 and (day.month,day.day)==(10,4)))


def gdpr_deadline(received, months, extra_holiday=None):
    """Reg. 1182/71, art. 3: corresponding date, clamped month-end, next working day."""
    day = received + relativedelta(months=months)
    while day.weekday()>=5 or italian_holiday(day) or day==extra_holiday:
        day += timedelta(days=1)
    return day


def tub_deadline(received):
    """Operational 90-calendar-day cap; the receipt day is excluded."""
    return received + timedelta(days=90)
