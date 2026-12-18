"""Соединение с SQLite, схема и снимки данных."""
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TABLES = {
    'students': ('student_id', 'full_name', 'group_code', 'email'),
    'teachers': ('teacher_id', 'full_name'),
    'courses': ('course_id', 'title', 'hours', 'discipline'),
    'streams': ('stream_id', 'course_id', 'teacher_id', 'starts_on', 'ends_on', 'capacity'),
    'prerequisites': ('course_id', 'required_course_id', 'min_grade'),
    'enrollments': ('enrollment_id', 'student_id', 'stream_id', 'enrolled_on'),
    'results': ('enrollment_id', 'grade', 'graded_on'),
    'enrollment_log': ('enrollment_id', 'event_type', 'event_on'),
}
KEYS = {table: fields[:1] for table, fields in TABLES.items()}
KEYS['prerequisites'] = ('course_id', 'required_course_id')
KEYS['enrollment_log'] = ('enrollment_id', 'event_type')


def connect(path=':memory:'):
    if sqlite3.sqlite_version_info < (3, 37, 0):
        raise RuntimeError('Требуется SQLite 3.37 или новее')
    if str(path) != ':memory:':
        Path(path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, isolation_level=None, timeout=5.0)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys = ON')
    return con


def init_schema(con):
    con.executescript((ROOT / 'schema.sql').read_text(encoding='utf-8'))


def snapshot(con):
    # Имена таблиц и столбцов берутся только из констант схемы.
    return {table: [dict(row) for row in con.execute(
        f'SELECT * FROM {table} ORDER BY {", ".join(KEYS[table])}')]
        for table in TABLES}


def counts(con):
    return {table: con.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
            for table in TABLES}
