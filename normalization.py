"""Проверяемый пример замыканий и декомпозиции исходного избыточного фрагмента."""
from collections import Counter

# E — зачисление, S — студент, N — имя студента, P — поток,
# C — курс, T — название курса, I — преподаватель, U — имя преподавателя,
# D — дата зачисления. (S,P) также является возможным ключом.
FDS = [(set('E'), set('SPD')), (set('SP'), set('E')), (set('S'), set('N')),
       (set('P'), set('CI')), (set('C'), set('T')), (set('I'), set('U'))]


def closure(attributes, dependencies=FDS):
    known = set(attributes)
    while True:
        previous = known.copy()
        for left, right in dependencies:
            if left <= known:
                known.update(right)
        if known == previous:
            return known


def normalization_report(con):
    columns = 'ESN PCTIUD'.replace(' ', '')
    rows = [tuple(row) for row in con.execute('''
        SELECT e.enrollment_id,e.student_id,s.full_name,e.stream_id,p.course_id,
               c.title,p.teacher_id,t.full_name,e.enrolled_on
        FROM enrollments e JOIN students s ON s.student_id=e.student_id
        JOIN streams p ON p.stream_id=e.stream_id
        JOIN courses c ON c.course_id=p.course_id
        JOIN teachers t ON t.teacher_id=p.teacher_id
        ORDER BY e.enrollment_id
    ''')]
    def projection(fields):
        return {tuple(row[columns.index(a)] for a in fields) for row in rows}
    students = dict(projection('SN'))
    courses = dict(projection('CT'))
    teachers = dict(projection('IU'))
    streams = {p: (c,i) for p,c,i in projection('PCI')}
    restored = []
    for e,s,p,d in projection('ESPD'):
        c,i = streams[p]
        restored.append((e,s,students[s],p,c,courses[c],i,teachers[i],d))
    if Counter(rows) != Counter(restored):
        raise AssertionError('В контрольной декомпозиции потеряны или добавлены кортежи')
    return {
        'relation': list(columns),
        'dependencies': [{'left': sorted(l), 'right': sorted(r)} for l,r in FDS],
        'closures': {a: sorted(closure(a)) for a in ('E','P','SP')},
        'candidate_keys': ['E','SP'],
        'decomposition': ['SN','CT','IU','PCI','ESPD'],
        'shared_keys': ['S','C','I','P'],
        'original_rows': len(rows), 'restored_rows': len(restored),
        'equal_multisets': True,
    }
