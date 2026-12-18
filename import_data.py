"""CSV + JSON -> восемь нормализованных таблиц. Повторный импорт идемпотентен."""
import csv
import json
import sqlite3
from pathlib import Path
from database import TABLES, KEYS
from graph import from_database, has_cycle
from operations import atomic, insert_enrollment, insert_result
from seed import CSV_FIELDS
from validation import RuleError, integer, iso_date, nonempty, optional_text


def _unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise RuleError(f'Повтор JSON-поля: {key}')
        result[key] = value
    return result


def _reject_constant(value):
    raise RuleError(f'Недопустимая JSON-константа: {value}')


def read_sources(directory):
    directory = Path(directory)
    with (directory / 'streams.csv').open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, strict=True)
        if reader.fieldnames != list(CSV_FIELDS):
            raise RuleError('Неверные заголовки streams.csv')
        stream_rows = list(reader)
    payload = json.loads((directory / 'learning.json').read_text(encoding='utf-8-sig'),
                         object_pairs_hook=_unique_fields, parse_constant=_reject_constant)
    sections = ('students', 'prerequisites', 'enrollments', 'results')
    if not isinstance(payload, dict) or set(payload) != set(sections) or any(
            not isinstance(payload[k], list) for k in sections):
        raise RuleError('learning.json должен содержать четыре массива: ' + ', '.join(sections))
    return stream_rows, payload


def _fields(raw, required, optional=()):
    if not isinstance(raw, dict):
        raise RuleError('Ожидается объект записи')
    if not set(required) <= set(raw) or set(raw) - set(required) - set(optional):
        raise RuleError('Отсутствуют обязательные или присутствуют неизвестные поля')
    return raw


def _old(con, table, row):
    keys = KEYS[table]
    existing = con.execute(f'SELECT * FROM {table} WHERE ' + ' AND '.join(f'{key}=?' for key in keys),
                           tuple(row[key] for key in keys)).fetchone()
    if existing is None:
        return False
    if dict(existing) != row:
        raise RuleError(f'Конфликт значений ключа в {table}')
    return True


def _put(con, table, row):
    """Таблица и поля известны заранее, все значения параметризованы."""
    if _old(con, table, row):
        return False
    cols = TABLES[table]
    con.execute(f'INSERT INTO {table} ({", ".join(cols)}) VALUES ({", ".join("?" for _ in cols)})',
                tuple(row[col] for col in cols))
    return True


def _stream_row(con, raw):
    _fields(raw, CSV_FIELDS)
    if any(v is None for v in raw.values()):
        raise RuleError('В CSV отсутствует ячейка')
    teacher = {'teacher_id': nonempty(raw['lecturer_code'], 'lecturer_code'),
               'full_name': nonempty(raw['lecturer_name'], 'lecturer_name')}
    course = {'course_id': nonempty(raw['module_code'], 'module_code'),
              'title': nonempty(raw['caption'], 'caption'),
              'hours': integer(raw['academic_hours'], 'academic_hours', 1, 10000, from_text=True),
              'discipline': nonempty(raw['subject_area'], 'subject_area')}
    stream = {'stream_id': nonempty(raw['flow_code'], 'flow_code'),
              'course_id': course['course_id'], 'teacher_id': teacher['teacher_id'],
              'starts_on': iso_date(raw['date_start'], 'date_start'),
              'ends_on': iso_date(raw['date_end'], 'date_end'),
              'capacity': integer(raw['max_students'], 'max_students', 1, 100, from_text=True)}
    # Запись CSV создаёт до трёх связанных строк. SAVEPOINT отменяет их вместе.
    changes = [_put(con, 'teachers', teacher), _put(con, 'courses', course),
               _put(con, 'streams', stream)]
    return any(changes)


def _student(con, raw):
    _fields(raw, ('learnerCode','displayName','cohort'), ('contact',))
    return _put(con, 'students', {
        'student_id': nonempty(raw['learnerCode'], 'learnerCode'),
        'full_name': nonempty(raw['displayName'], 'displayName'),
        'group_code': nonempty(raw['cohort'], 'cohort'),
        'email': optional_text(raw.get('contact'), 'contact')})


def _prerequisite(con, raw):
    _fields(raw, ('module','requiresModule','minMark'))
    row = {'course_id': nonempty(raw['module'], 'module'),
           'required_course_id': nonempty(raw['requiresModule'], 'requiresModule'),
           'min_grade': integer(raw['minMark'], 'minMark', 3, 5)}
    changed = _put(con, 'prerequisites', row)
    if changed:
        if has_cycle(from_database(con)):
            raise RuleError('Циклическая зависимость курсов')
        if con.execute('''SELECT 1 FROM enrollments AS e JOIN streams AS p
                           ON p.stream_id=e.stream_id WHERE p.course_id=? LIMIT 1''',
                       (row['course_id'],)).fetchone():
            raise RuleError('После первого зачисления новые требования к этому курсу не добавляются')
    return changed


def _enrollment(con, raw):
    _fields(raw, ('recordCode','learner','flow','registeredOn'))
    row = {'enrollment_id': nonempty(raw['recordCode'], 'recordCode'),
           'student_id': nonempty(raw['learner'], 'learner'),
           'stream_id': nonempty(raw['flow'], 'flow'),
           'enrolled_on': iso_date(raw['registeredOn'], 'registeredOn')}
    if _old(con, 'enrollments', row):
        return False
    insert_enrollment(con, **row)
    return True


def _result(con, raw):
    _fields(raw, ('record','mark','assessedOn'))
    row = {'enrollment_id': nonempty(raw['record'], 'record'),
           'grade': integer(raw['mark'], 'mark', 2, 5),
           'graded_on': iso_date(raw['assessedOn'], 'assessedOn')}
    if _old(con, 'results', row):
        return False
    insert_result(con, **row)
    return True


def load_data(con, directory, error_path=None):
    streams, payload = read_sources(directory)  # ошибки структуры файла до BEGIN
    stats = {'inserted': 0, 'unchanged': 0, 'rejected': 0, 'errors': []}

    def process(source, section, position, raw, handler):
        con.execute('SAVEPOINT import_row')
        try:
            changed = handler(con, raw)
        except (RuleError, sqlite3.IntegrityError, KeyError) as exc:
            con.execute('ROLLBACK TO import_row')
            con.execute('RELEASE import_row')
            stats['rejected'] += 1
            stats['errors'].append({'source': source, 'section': section, 'position': position,
                                    'record': raw, 'reason': str(exc)})
        else:
            con.execute('RELEASE import_row')
            stats['inserted' if changed else 'unchanged'] += 1

    with atomic(con):
        for i, raw in enumerate(streams, 2):
            process('streams.csv', 'streams', i, raw, _stream_row)
        for section, handler in [('students', _student), ('prerequisites', _prerequisite)]:
            for i, raw in enumerate(payload[section], 1):
                process('learning.json', section, i, raw, handler)
        # События обоих массивов упорядочены по дате. В один день результаты идут
        # раньше новых зачислений. У одного потока начало строго раньше окончания.
        events = []
        for section, key, order, handler in [('results','assessedOn',0,_result),
                                              ('enrollments','registeredOn',1,_enrollment)]:
            for i, raw in enumerate(payload[section], 1):
                day = raw.get(key) if isinstance(raw, dict) else None
                normalized_day = day.strip() if isinstance(day, str) else ''
                events.append((normalized_day, order, i, section, raw, handler))
        for _, _, i, section, raw, handler in sorted(events, key=lambda e: e[:3]):
            process('learning.json', section, i, raw, handler)
    if error_path is not None:
        path = Path(error_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(stats, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')
    return stats
