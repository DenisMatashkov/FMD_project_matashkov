"""Сравнение одного и того же Q01 с индексом и без него на отдельной БД."""
import json
from datetime import date, timedelta
from pathlib import Path
from statistics import median
from time import perf_counter_ns
import sqlite3
import sys
from database import connect, init_schema
from operations import QUERIES, atomic


def _dataset(con, n):
    # По 100 записей на поток (последний может быть неполным).
    # Создаются также справочники и журнал; основная база не изменяется.
    start = date(2025,1,1)
    with atomic(con):
        con.executemany('INSERT INTO students VALUES (?,?,?,?)',
                        [(f'B{i:04}',f'Тестовый студент {i}','BENCH',None) for i in range(100)])
        con.execute("INSERT INTO teachers VALUES ('BT','Тестовый преподаватель')")
        con.execute("INSERT INTO courses VALUES ('BC','Курс для измерения',36,'programming')")
        con.executemany('INSERT INTO streams VALUES (?,?,?,?,?,?)',
                        [(f'BP{i:05}','BC','BT','2027-01-10','2027-01-20',100)
                         for i in range((n+99)//100)])
        enrollments = [(f'BE{i:06}', f'B{i%100:04}', f'BP{i//100:05}',
                        (start+timedelta(days=i%730)).isoformat()) for i in range(n)]
        con.executemany('INSERT INTO enrollments VALUES (?,?,?,?)', enrollments)
        con.executemany("INSERT INTO enrollment_log VALUES (?,'ENROLLED',?)",
                        [(e[0], e[3]) for e in enrollments])


def run_benchmark(path=None, n=20000):
    if type(n) is not int or not 10000 <= n <= 100000:
        raise ValueError('Размер экспериментальной таблицы: 10 000–100 000 строк')
    con = connect()
    try:
        init_schema(con)
        con.execute('DROP INDEX ix_enrollments_date')
        _dataset(con, n)
        sql = QUERIES[1][1]
        params = {'from_date':'2025-03-15','to_date':'2025-03-15'}

        def measure():
            plan = [tuple(r) for r in con.execute('EXPLAIN QUERY PLAN '+sql, params)]
            warm = [tuple(r) for r in con.execute(sql, params).fetchall()]
            times = []
            for _ in range(7):
                start = perf_counter_ns()
                rows = con.execute(sql, params).fetchall()
                elapsed = perf_counter_ns()-start
                if [tuple(r) for r in rows] != warm:
                    raise AssertionError('Ответ изменился между запусками')
                times.append(elapsed/1_000_000)
            return {'plan': plan, 'times_ms': times, 'median_ms': median(times),
                    'result_count': len(warm)}, warm

        no_index, before = measure()
        con.execute('CREATE INDEX ix_enrollments_date ON enrollments(enrolled_on,enrollment_id,student_id,stream_id)')
        indexed, after = measure()
        if before != after or not before:
            raise AssertionError('Результаты до и после индекса должны совпадать и быть непустыми')
        result = {'python': sys.version.split()[0], 'sqlite': sqlite3.sqlite_version,
                  'rows_in_enrollments': n, 'query': 'Q01', 'parameters': params,
                  'index': 'ix_enrollments_date(enrolled_on, enrollment_id, student_id, stream_id)',
                  'without_index': no_index, 'with_index': indexed, 'identical_results': True,
                  'matched_rows': len(before),
                  'speedup': no_index['median_ms']/indexed['median_ms'] if indexed['median_ms'] else None}
        if path is not None:
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
        return result
    finally:
        con.close()
