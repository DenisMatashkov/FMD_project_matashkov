"""Воспроизводимые вымышленные данные. Реальные люди и контакты не используются."""
import csv
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CSV_FIELDS = ('flow_code', 'module_code', 'caption', 'academic_hours', 'subject_area',
              'lecturer_code', 'lecturer_name', 'date_start', 'date_end', 'max_students')
CATALOG = {
    'C01': ('Основы Python', 36, 'programming'),
    'C02': ('Объектно-ориентированное программирование', 54, 'programming'),
    'C03': ('Базы данных и SQL', 48, 'databases'),
    'C04': ('Backend-разработка', 72, 'programming'),
    'C05': ('Компьютерные сети', 36, 'networks'),
    'C06': ('Веб-разработка', 48, 'programming'),
    'C07': ('Анализ данных', 54, 'databases'),
    'C08': ('Учебный проект', 72, 'project'),
}
TEACHERS = {'T01': 'Сергей Волков', 'T02': 'Ирина Белова', 'T03': 'Игорь Смирнов',
            'T04': 'Мария Кузнецова', 'T05': 'Олег Орлов'}
PREREQUISITES = [('C02','C01',3), ('C03','C01',3), ('C04','C02',4), ('C04','C03',3),
                 ('C06','C01',3), ('C07','C01',3), ('C07','C03',3),
                 ('C08','C04',3), ('C08','C06',3), ('C08','C07',3)]


def stream(code, course, teacher, month, capacity):
    title, hours, area = CATALOG[course]
    return dict(zip(CSV_FIELDS, (code, course, title, hours, area, teacher, TEACHERS[teacher],
                                 f'2026-{month:02}-10', f'2026-{month:02}-20', capacity)))


def student(number, name):
    return {'learnerCode': f'S{number:03}', 'displayName': name,
            'cohort': f'ГР-{(number-1)//10+1:02}',
            'contact': None if number % 3 == 0 else f'student{number:03}@example.invalid'}


def prerequisite(course, required, min_grade):
    return {'module': course, 'requiresModule': required, 'minMark': min_grade}


def registration(code, learner, flow, day):
    return {'recordCode': code, 'learner': f'S{learner:03}', 'flow': flow, 'registeredOn': day}


def result(code, grade, day):
    return {'record': code, 'mark': grade, 'assessedOn': day}


def write_dataset(directory, streams, payload):
    directory.mkdir(parents=True, exist_ok=True)
    with (directory / 'streams.csv').open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(streams)
    (directory / 'learning.json').write_text(
        json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def generate_small(directory):
    flows = [stream('P01','C01','T01',1,3), stream('P02','C02','T02',2,2),
             stream('P03','C03','T03',2,3), stream('P04','C04','T01',3,2),
             stream('P05','C05','T04',3,2)]
    students = [student(i, name) for i, name in enumerate(
        ('Анна Лебедева','Борис Соколов','Вера Миронова','Олег Новиков','Елена Морозова'),1)]
    entries = [registration('E001',1,'P01','2026-01-01'),
               registration('E002',2,'P01','2026-01-02'),
               registration('E003',3,'P01','2026-01-03'),
               registration('E004',1,'P02','2026-01-22'),
               registration('E005',2,'P02','2026-01-23'),
               registration('E006',1,'P03','2026-01-22')]
    marks = [result('E001',5,'2026-01-20'),result('E002',3,'2026-01-20'),
             result('E003',2,'2026-01-20'),result('E004',4,'2026-02-20'),
             result('E005',3,'2026-02-20'),result('E006',5,'2026-02-20')]
    write_dataset(directory, flows, {'students': students, 'prerequisites': [prerequisite(*p) for p in PREREQUISITES[:4]],
                                     'enrollments': entries, 'results': marks})


def generate_main(directory):
    flows = [stream('P01','C01','T01',1,15),stream('P02','C01','T02',1,12),
             stream('P03','C05','T04',1,12),stream('P04','C02','T02',2,8),
             stream('P05','C03','T03',2,10),stream('P06','C06','T05',2,8),
             stream('P07','C04','T01',3,5),stream('P08','C07','T03',3,5),
             stream('P09','C08','T05',4,4),stream('P10','C05','T04',4,8),
             stream('P11','C02','T02',4,7),stream('P12','C06','T05',5,8)]
    names = ('Анна Лебедева','Борис Соколов','Вера Миронова','Олег Новиков','Елена Морозова',
             'Иван Зайцев','Алина Павлова','Михаил Попов','Дарья Фролова','Павел Козлов',
             'Софья Волкова','Никита Орлов','Полина Крылова','Артём Смирнов','Марина Котова',
             'Роман Егоров','Диана Романова','Денис Киселёв','Кира Макарова','Кирилл Сергеев',
             'Виктория Иванова','Глеб Тихонов','Юлия Андреева','Алексей Белов','Ольга Гусева',
             'Илья Захаров','Анастасия Лукина','Владимир Громов','Ева Куликова','Семён Семёнов',
             'Лидия Королёва','Фёдор Никитин','Валерия Суворова','Даниил Исаев','Наталья Сидорова',
             'Григорий Кравцов','Светлана Леонова','Максим Власов','Милана Сазонова','Андрей Гаврилов')
    students = [student(i,name) for i,name in enumerate(names,1)]
    entries, marks = [], []
    plans = [
        ('P01',1,range(1,16),[5,4,4,3,5,4,3,2,4,5,3,4,5,3,4]),
        ('P02',1,range(16,26),[4,3,5,4,2,4,3,5,4,3]),
        ('P03',1,range(31,41),[5,4,3,4,5,2]),
        ('P04',2,range(1,8),[5,4,4,4,3]),
        ('P05',2,[1,2,3,4,5,6,7,9],[5,4,3,4,5]),
        ('P06',2,range(1,8),[5,4,3]),
        ('P07',3,[1,2,3],[5]),
        ('P08',3,[1,2,3,4],[]),
        ('P10',4,range(25,31),[]),
        ('P11',4,range(11,16),[]),
    ]
    for flow, month, learners, grades in plans:
        for j, learner in enumerate(learners):
            code = f'E{len(entries)+1:03}'
            entries.append(registration(code, learner, flow, f'2026-{month:02}-01'))
            if j < len(grades):
                marks.append(result(code, grades[j], f'2026-{month:02}-20'))
    assert len(entries) == 75 and len(marks) == 45
    # Повтор без изменений и конфликт с тем же идентификатором.
    flows.extend([flows[0].copy(), {**flows[0], 'max_students': 99,
                                    'lecturer_code': 'T999', 'lecturer_name': 'Ошибочная строка'}])
    students.extend([students[0].copy(), {**students[0], 'displayName': 'Противоречие'},
                     {'learnerCode':'S999','displayName':'  ','cohort':'ГР-99','contact':None}])
    reqs = [prerequisite(*p) for p in PREREQUISITES] + [prerequisite('C01','C08',3)]
    entries.append(registration('EX01',999,'P05','2026-02-01'))
    marks.append(result('E073',6,'2026-04-20'))
    write_dataset(directory, flows, {'students': students, 'prerequisites': reqs,
                                     'enrollments': entries, 'results': marks})


def generate_all(base=ROOT / 'data'):
    generate_small(base / 'small')
    generate_main(base / 'main')


if __name__ == '__main__':
    generate_all()
    print('Созданы учебные наборы data/main и data/small.')
