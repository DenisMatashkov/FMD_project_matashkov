"""Проверки типов и значений до передачи данных в SQLite."""
from datetime import date


class RuleError(ValueError):
    """Нарушено правило предметной области или формат значения."""


def nonempty(value, field):
    if not isinstance(value, str) or not value.strip():
        raise RuleError(f'{field}: ожидается непустая строка')
    return value.strip()


def optional_text(value, field):
    if value is None or value == '':
        return None
    if not isinstance(value, str):
        raise RuleError(f'{field}: ожидается строка или null')
    return value.strip() or None


def integer(value, field, low, high, *, from_text=False):
    if from_text and isinstance(value, str):
        try:
            value = int(value.strip())
        except ValueError as exc:
            raise RuleError(f'{field}: ожидается целое число') from exc
    if type(value) is not int or not low <= value <= high:
        raise RuleError(f'{field}: целое число от {low} до {high}')
    return value


def iso_date(value, field):
    value = nonempty(value, field)
    try:
        parsed = date.fromisoformat(value)
    except ValueError as exc:
        raise RuleError(f'{field}: неверная календарная дата') from exc
    if parsed.isoformat() != value:
        raise RuleError(f'{field}: ожидается формат ГГГГ-ММ-ДД')
    return value
