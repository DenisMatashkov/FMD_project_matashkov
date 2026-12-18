"""JSON-выгрузка и обратное чтение с сохранением значений и типов."""
import json
from pathlib import Path
from database import TABLES, snapshot
from validation import RuleError


def canonical(value):
    # Сравнение JSON-представления различает число, логическое значение и строку.
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def write_export(con, path):
    payload = {'schema_version': 1, 'tables': snapshot(con)}
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    return payload


def read_export(path):
    from import_data import _unique_fields, _reject_constant
    payload = json.loads(Path(path).read_text(encoding='utf-8'),
                         object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
    if (not isinstance(payload, dict) or set(payload) != {'schema_version','tables'}
            or type(payload['schema_version']) is not int or payload['schema_version'] != 1):
        raise RuleError('Неподдерживаемая версия выгрузки')
    tables = payload['tables']
    if not isinstance(tables, dict) or set(tables) != set(TABLES):
        raise RuleError('Неверный состав таблиц выгрузки')
    ints = {'hours', 'capacity', 'min_grade', 'grade'}
    for table, rows in tables.items():
        if not isinstance(rows, list):
            raise RuleError(f'{table}: ожидается массив строк')
        for row in rows:
            if not isinstance(row, dict) or set(row) != set(TABLES[table]):
                raise RuleError(f'{table}: неверные поля строки')
            for field, value in row.items():
                if field in ints and type(value) is not int:
                    raise RuleError(f'{field}: ожидается целое число')
                if field not in ints and not isinstance(value, str) and not (field == 'email' and value is None):
                    raise RuleError(f'{field}: неверный тип')
    return payload


def export_and_verify(con, path):
    payload = write_export(con, path)
    restored = read_export(path)
    if canonical(payload) != canonical(restored):
        raise AssertionError('Обратное чтение не восстановило данные и типы')
    return restored
