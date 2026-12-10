"""Validation for registration fields."""
import re
from datetime import date, datetime


def valid_name(value):
    return len(value) <= 50 and bool(re.fullmatch(r'[А-Яа-яЁё]+(?:[ -][А-Яа-яЁё]+)+', value))


def valid_birthday(value):
    if not re.fullmatch(r'\d{2}\.\d{2}\.\d{4}', value):
        return False
    try:
        return date(1925, 1, 1) <= datetime.strptime(value, '%d.%m.%Y').date() <= date.today()
    except ValueError:
        return False


def valid_group(value):
    return bool(re.fullmatch(r'[А-Яа-яЁё0-9-]{1,14}', value))


def valid_number(value):
    return bool(re.fullmatch(r'[А-Яа-яЁёA-Za-z0-9-]{6,8}', value))
