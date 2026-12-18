"""Консольная программа «Запись на учебные курсы». Python 3.13/3.14 + SQLite."""
import argparse
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from database import ROOT, connect, init_schema, counts
from operations import QUERIES, PARAMETERS, execute_operation
from import_data import load_data
from export_data import export_and_verify
from graph import graph_report
from normalization import normalization_report
from benchmark import run_benchmark
from validation import RuleError

RESULTS = ROOT / 'results'
FIELD_LABELS = {
    'from_date':'Начало периода (ГГГГ-ММ-ДД)', 'to_date':'Конец периода (ГГГГ-ММ-ДД)',
    'min_hours':'Минимум часов', 'stream_id':'Код потока', 'student_id':'Код студента',
    'course_id':'Код курса', 'as_of':'Дата проверки (ГГГГ-ММ-ДД)',
    'enrollment_id':'Код зачисления', 'enrolled_on':'Дата зачисления (ГГГГ-ММ-ДД)',
    'grade':'Оценка (2–5)', 'graded_on':'Дата оценки (ГГГГ-ММ-ДД)',
}


def _write_json(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)+'\n', encoding='utf-8')


def _format(value):
    if value is None:
        return 'NULL'
    if isinstance(value, float):
        return f'{value:.2f}'
    return str(value)


def print_rows(rows):
    if rows is None:
        print('Операция успешно завершена. Изменения и событие сохранены.')
    elif not rows:
        print('Нет строк, удовлетворяющих условию.')
    else:
        columns = list(rows[0])
        values = [[_format(row[col]) for col in columns] for row in rows]
        widths = [max(len(col), max(len(row[i]) for row in values)) for i,col in enumerate(columns)]
        def line(row):
            return ' | '.join(v.ljust(w) for v,w in zip(row,widths))
        print(line(columns))
        print('-+-'.join('-'*w for w in widths))
        for row in values:
            print(line(row))
        print(f'Строк результата: {len(rows)}')


def show_status(con):
    total = counts(con)
    print(f'Python {sys.version.split()[0]}; SQLite {sqlite3.sqlite_version}')
    print_rows([{'table':table,'rows':n} for table,n in total.items()])
    print(f'Всего строк основной базы: {sum(total.values())}')


def load_action(con, source, error_path):
    stats = load_data(con, source, error_path)
    print('Загрузка завершена.')
    print(f"Новых исходных записей: {stats['inserted']}; совпадающих: {stats['unchanged']}; ошибочных: {stats['rejected']}")
    print(f'Журнал загрузки: {error_path}')
    show_status(con)


def graph_action(con, course, output):
    report=graph_report(con,course)
    _write_json(output,report)
    print(f'Курс: {course}')
    print('Прямые требования:', ', '.join(report['direct_requirements']) or 'нет')
    print('Все достижимые требования:', ', '.join(report['reachable_requirements']) or 'нет')
    for key,path in report['paths'].items():
        print(f'  {key}: '+ ' -> '.join(path))
    print('Цикл:', 'есть' if report['has_cycle'] else 'нет')
    print('Недостижимые курсы:', ', '.join(report['unreachable']) or 'нет')
    print(f"Классы: {len(report['classes'])}; свойства: {len(report['properties'])}; экземпляры: {len(report['instances'])}")
    print(f"Исходные факты: {len(report['initial_facts'])}; выведенные: {len(report['new_facts'])}")
    for fact in report['new_facts'][:8]:
        print('  ', ' | '.join(fact))
    print(f'Полный отчёт по графу: {output}')


def normalize_action(con, output):
    report=normalization_report(con)
    _write_json(output,report)
    for attribute,value in report['closures'].items():
        print(f'Замыкание {{{attribute}}}+ = '+'{'+', '.join(value)+'}')
    print(f"Исходных и восстановленных строк: {report['original_rows']}, {report['restored_rows']}")
    print(f'Результат: {output}')


def benchmark_action(output, n):
    report=run_benchmark(output,n)
    for label,key in [('Без индекса','without_index'),('С индексом','with_index')]:
        part=report[key]
        print(f'{label}: медиана {part["median_ms"]:.6f} мс')
        print('  План:', '; '.join(str(row[-1]) for row in part['plan']))
    print(f"Совпадающих строк: {report['matched_rows']}; экспериментальных строк: {n}")
    print(f'Полные планы и 7+7 замеров: {output}')


def menu(con):
    print('Запись на учебные курсы')
    while True:
        print('\nL — загрузить основной набор | S — состояние базы | E — выгрузка JSON')
        print('G — граф | N — нормализация | B — исследование индекса | 0 — выход')
        for number,(title,_) in QUERIES.items():
            print(f'{number:2} — {title}')
        try:
            command=input('Выберите действие: ').strip().lower()
        except EOFError:
            return
        if command=='0':
            return
        try:
            if command=='l':
                load_action(con,ROOT/'data'/'main',RESULTS/'main_errors.json')
            elif command=='s':
                show_status(con)
            elif command=='e':
                export_and_verify(con,RESULTS/'export.json')
                print(f'Выгрузка и обратное чтение: OK. {RESULTS / "export.json"}')
            elif command=='g':
                graph_action(con,input('Код курса [C04]: ').strip() or 'C04',RESULTS/'graph.json')
            elif command=='n':
                normalize_action(con,RESULTS/'normalization.json')
            elif command=='b':
                benchmark_action(RESULTS/'index.json',20000)
            elif command.isdigit() and int(command) in QUERIES:
                number=int(command)
                values=[input(FIELD_LABELS[field]+': ') for field in PARAMETERS[number]]
                print_rows(execute_operation(con,number,values))
            else:
                print('Неизвестная команда.')
        except EOFError:
            return
        except (ValueError, sqlite3.Error, OSError, RuntimeError) as exc:
            print('Ошибка:',exc)


def parser():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db',type=Path,default=RESULTS/'courses.db',help='Файл базы данных')
    sub=p.add_subparsers(dest='command')
    sub.add_parser('menu',help='Интерактивное меню (также по умолчанию)')
    load=sub.add_parser('load',help='Создание схемы и импорт CSV/JSON')
    load.add_argument('--dataset',choices=('main','small'),default='main')
    load.add_argument('--source',type=Path,help='Каталог с streams.csv и learning.json вместо data/<dataset>')
    load.add_argument('--errors',type=Path,help='Путь к JSON-журналу загрузки')
    sub.add_parser('status',help='Количество строк и версии')
    query=sub.add_parser('query',help='Выполнить операцию Q01–Q12')
    query.add_argument('number',type=int,choices=range(1,13))
    query.add_argument('values',nargs='*',help='Параметры запроса в порядке из README')
    query.add_argument('--fail-at',choices=('after_change','after_log'),help='Контрольный сбой для Q11/Q12')
    export=sub.add_parser('export',help='Выгрузка в JSON и проверка обратного чтения')
    export.add_argument('--output',type=Path,default=RESULTS/'export.json')
    graph=sub.add_parser('graph',help='Граф требований и логический вывод')
    graph.add_argument('course_id',nargs='?',default='C04')
    graph.add_argument('--output',type=Path,default=RESULTS/'graph.json')
    norm=sub.add_parser('normalize',help='Замыкания и проверка декомпозиции')
    norm.add_argument('--output',type=Path,default=RESULTS/'normalization.json')
    bench=sub.add_parser('benchmark',help='Сравнение индекса на отдельной БД в памяти')
    bench.add_argument('--rows',type=int,default=20000)
    bench.add_argument('--output',type=Path,default=RESULTS/'index.json')
    return p


def main(argv=None):
    args=parser().parse_args(argv)
    try:
        if args.command=='benchmark':
            benchmark_action(args.output,args.rows)
            return 0
        with closing(connect(args.db)) as con:
            init_schema(con)
            match args.command:
                case None | 'menu': menu(con)
                case 'load': load_action(con,args.source or ROOT/'data'/args.dataset,
                                         args.errors or RESULTS/f'{args.dataset}_errors.json')
                case 'status': show_status(con)
                case 'query': print_rows(execute_operation(con,args.number,args.values,args.fail_at))
                case 'export':
                    export_and_verify(con,args.output)
                    print(f'Выгрузка и обратное чтение: OK. {args.output}')
                case 'graph': graph_action(con,args.course_id,args.output)
                case 'normalize': normalize_action(con,args.output)
        return 0
    except (ValueError, sqlite3.Error, OSError, RuntimeError) as exc:
        print('Ошибка:',exc,file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print('\nПрограмма остановлена.',file=sys.stderr)
        return 130


if __name__=='__main__':
    raise SystemExit(main())
