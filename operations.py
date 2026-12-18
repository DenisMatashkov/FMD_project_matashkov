"""12 операций и составные транзакции с проверками предметных правил."""
import re
from contextlib import contextmanager
from database import ROOT
from validation import RuleError, integer, iso_date, nonempty


def read_queries():
    source = (ROOT / 'queries.sql').read_text(encoding='utf-8')
    parts = re.split(r'^-- Q(\d{2}) \| (.*)$', source, flags=re.MULTILINE)
    queries = {int(parts[i]): (parts[i+1].strip(), parts[i+2].strip())
               for i in range(1, len(parts), 3)}
    if set(queries) != set(range(1, 13)):
        raise RuntimeError('Ожидаются ровно 12 SQL-операций')
    return queries


QUERIES = read_queries()
# Порядок ввода параметров для командной строки и меню.
PARAMETERS = {
    1: ('from_date', 'to_date'), 2: ('min_hours',), 3: ('stream_id',),
    4: ('student_id',), 5: (), 6: (), 7: (), 8: (), 9: (),
    10: ('course_id', 'as_of'),
    11: ('enrollment_id', 'student_id', 'stream_id', 'enrolled_on'),
    12: ('enrollment_id', 'grade', 'graded_on'),
}


def parse_params(number, values):
    fields = PARAMETERS[number]
    if len(fields) != len(values):
        raise RuleError(f'Q{number:02}: ожидаемые параметры: {", ".join(fields) or "нет"}')
    params = {}
    for field, value in zip(fields, values):
        if field in ('from_date', 'to_date', 'as_of', 'enrolled_on', 'graded_on'):
            params[field] = iso_date(value, field)
        elif field == 'grade':
            params[field] = integer(value, field, 2, 5, from_text=True)
        elif field == 'min_hours':
            params[field] = integer(value, field, 1, 10000, from_text=True)
        else:
            params[field] = nonempty(value, field)
    if number == 1 and params['from_date'] > params['to_date']:
        raise RuleError('Начало периода не может быть позже конца')
    return params


@contextmanager
def atomic(con):
    if con.in_transaction:
        raise RuntimeError('Нельзя начать вложенную транзакцию')
    con.execute('BEGIN IMMEDIATE')
    try:
        yield
        con.execute('COMMIT')
    except BaseException:
        if con.in_transaction:
            con.execute('ROLLBACK')
        raise


def _fail(stage, fail_at):
    if fail_at == stage:
        raise RuleError(f'Искусственная ошибка: {stage}')


def _check_failure_mode(fail_at):
    if fail_at not in (None, 'after_change', 'after_log'):
        raise RuleError('Неизвестный режим контрольного сбоя')


def missing_requirements(con, student_id, course_id, as_of):
    """Каждый прямой предшественник должен иметь хотя бы одну подходящую оценку."""
    return [dict(row) for row in con.execute('''
        SELECT req.required_course_id, req.min_grade
        FROM prerequisites AS req
        WHERE req.course_id = :course_id
          AND NOT EXISTS (
            SELECT 1 FROM enrollments AS e
            JOIN streams AS p ON p.stream_id = e.stream_id
            JOIN results AS r ON r.enrollment_id = e.enrollment_id
            WHERE e.student_id = :student_id AND p.course_id = req.required_course_id
              AND r.grade >= req.min_grade AND r.graded_on <= :as_of
          )
        ORDER BY req.required_course_id
    ''', {'student_id': student_id, 'course_id': course_id, 'as_of': as_of})]


def insert_enrollment(con, enrollment_id, student_id, stream_id, enrolled_on, fail_at=None):
    """Внутренний шаг: владелец транзакции — enroll_student либо импортёр."""
    if not con.in_transaction:
        raise RuntimeError('Зачисление требует активной транзакции')
    _check_failure_mode(fail_at)
    p = parse_params(11, (enrollment_id, student_id, stream_id, enrolled_on))
    if con.execute('SELECT 1 FROM students WHERE student_id=?', (p['student_id'],)).fetchone() is None:
        raise RuleError('Студент не найден')
    stream = con.execute('SELECT * FROM streams WHERE stream_id=?', (p['stream_id'],)).fetchone()
    if stream is None:
        raise RuleError('Учебный поток не найден')
    if p['enrolled_on'] > stream['starts_on']:
        raise RuleError('Зачисление после начала потока не допускается')
    if con.execute('SELECT 1 FROM enrollments WHERE enrollment_id=?', (p['enrollment_id'],)).fetchone():
        raise RuleError('Идентификатор зачисления уже существует')
    if con.execute('SELECT 1 FROM enrollments WHERE student_id=? AND stream_id=?',
                   (p['student_id'], p['stream_id'])).fetchone():
        raise RuleError('Студент уже записан в этот поток')
    occupied = con.execute('SELECT COUNT(*) FROM enrollments WHERE stream_id=?',
                           (p['stream_id'],)).fetchone()[0]
    if occupied >= stream['capacity']:
        raise RuleError('В потоке нет свободных мест')
    missing = missing_requirements(con, p['student_id'], stream['course_id'], p['enrolled_on'])
    if missing:
        raise RuleError('Не выполнены требования: ' + ', '.join(
            f"{r['required_course_id']} (оценка >= {r['min_grade']})" for r in missing))
    con.execute(QUERIES[11][1], p)
    _fail('after_change', fail_at)
    con.execute('INSERT INTO enrollment_log VALUES (?, ?, ?)',
                (p['enrollment_id'], 'ENROLLED', p['enrolled_on']))
    _fail('after_log', fail_at)


def enroll_student(con, enrollment_id, student_id, stream_id, enrolled_on, fail_at=None):
    with atomic(con):
        insert_enrollment(con, enrollment_id, student_id, stream_id, enrolled_on, fail_at)


def insert_result(con, enrollment_id, grade, graded_on, fail_at=None):
    if not con.in_transaction:
        raise RuntimeError('Регистрация результата требует активной транзакции')
    _check_failure_mode(fail_at)
    # Для программного интерфейса оценка должна быть именно int (не bool).
    integer(grade, 'grade', 2, 5)
    p = parse_params(12, (enrollment_id, grade, graded_on))
    row = con.execute('''SELECT p.ends_on FROM enrollments AS e
                         JOIN streams AS p ON p.stream_id=e.stream_id
                         WHERE e.enrollment_id=?''', (p['enrollment_id'],)).fetchone()
    if row is None:
        raise RuleError('Зачисление не найдено')
    if p['graded_on'] < row['ends_on']:
        raise RuleError('Итоговая оценка до окончания потока недопустима')
    if con.execute('SELECT 1 FROM results WHERE enrollment_id=?', (p['enrollment_id'],)).fetchone():
        raise RuleError('Итоговая оценка уже зарегистрирована')
    con.execute(QUERIES[12][1], p)
    _fail('after_change', fail_at)
    con.execute('INSERT INTO enrollment_log VALUES (?, ?, ?)',
                (p['enrollment_id'], 'RESULT_RECORDED', p['graded_on']))
    _fail('after_log', fail_at)


def record_result(con, enrollment_id, grade, graded_on, fail_at=None):
    with atomic(con):
        insert_result(con, enrollment_id, grade, graded_on, fail_at)


def execute_operation(con, number, values=(), fail_at=None):
    p = parse_params(number, values)
    if number == 11:
        enroll_student(con, **p, fail_at=fail_at)
        return None
    if number == 12:
        record_result(con, **p, fail_at=fail_at)
        return None
    if fail_at is not None:
        raise RuleError('Контрольный сбой предусмотрен только для Q11 и Q12')
    return [dict(row) for row in con.execute(QUERIES[number][1], p)]
