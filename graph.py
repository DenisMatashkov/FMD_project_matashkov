"""Граф требований и небольшая продукционная модель понятий."""
from collections import deque
from validation import RuleError


def make_graph(vertices, edges):
    graph = {vertex: set() for vertex in vertices}
    for course, required in edges:
        if course not in graph or required not in graph:
            raise RuleError('Ребро ссылается на отсутствующую вершину')
        graph[course].add(required)
    return graph


def from_database(con):
    vertices = [row[0] for row in con.execute('SELECT course_id FROM courses')]
    edges = [tuple(row) for row in con.execute('SELECT course_id, required_course_id FROM prerequisites')]
    return make_graph(vertices, edges)


def shortest_path(graph, start, target):
    """BFS: путь от курса к его требованию; None, если вершина недостижима."""
    if start not in graph or target not in graph:
        raise RuleError('Неизвестный курс')
    parent = {start: None}
    queue = deque([start])
    while queue:
        vertex = queue.popleft()
        if vertex == target:
            path = []
            while vertex is not None:
                path.append(vertex)
                vertex = parent[vertex]
            return list(reversed(path))
        for neighbor in sorted(graph[vertex]):
            if neighbor not in parent:
                parent[neighbor] = vertex
                queue.append(neighbor)
    return None


def reachable_requirements(graph, course):
    if course not in graph:
        raise RuleError('Неизвестный курс')
    seen = {course}
    queue = deque([course])
    while queue:
        for neighbor in sorted(graph[queue.popleft()]):
            if neighbor not in seen:
                seen.add(neighbor)
                queue.append(neighbor)
    return sorted(seen - {course})


def has_cycle(graph):
    """Алгоритм Кана: остающиеся после топологического удаления вершины образуют цикл или зависят от него."""
    indegree = {v: 0 for v in graph}
    for neighbors in graph.values():
        for v in neighbors:
            indegree[v] += 1
    queue = deque(v for v, degree in indegree.items() if degree == 0)
    removed = 0
    while queue:
        v = queue.popleft()
        removed += 1
        for w in graph[v]:
            indegree[w] -= 1
            if indegree[w] == 0:
                queue.append(w)
    return removed != len(graph)


# Явные предметные классы и свойства. type / subclass_of — служебные предикаты.
CLASSES = ('Course', 'ITCourse', 'ProgrammingCourse', 'DatabaseCourse',
           'NetworkCourse', 'ProjectCourse', 'Teacher', 'Stream')
PROPERTIES = ('requires', 'teaches_stream', 'stream_of')
DISCIPLINE_CLASS = {'programming': 'ProgrammingCourse', 'databases': 'DatabaseCourse',
                    'networks': 'NetworkCourse', 'project': 'ProjectCourse'}


def initial_facts(con):
    facts = {('ITCourse', 'subclass_of', 'Course')}
    facts.update((cls, 'subclass_of', 'ITCourse') for cls in DISCIPLINE_CLASS.values())
    instances = set()
    for row in con.execute('SELECT course_id, discipline FROM courses'):
        entity = 'course:' + row['course_id']
        instances.add(entity)
        facts.add((entity, 'type', DISCIPLINE_CLASS[row['discipline']]))
    for row in con.execute('SELECT teacher_id FROM teachers'):
        entity = 'teacher:' + row[0]
        instances.add(entity)
        facts.add((entity, 'type', 'Teacher'))
    for row in con.execute('SELECT stream_id, course_id, teacher_id FROM streams'):
        entity = 'stream:' + row['stream_id']
        instances.add(entity)
        facts.update({(entity, 'type', 'Stream'),
                      ('teacher:' + row['teacher_id'], 'teaches_stream', entity),
                      (entity, 'stream_of', 'course:' + row['course_id'])})
    for row in con.execute('SELECT course_id, required_course_id FROM prerequisites'):
        facts.add(('course:' + row[0], 'requires', 'course:' + row[1]))
    return facts, instances


def infer(facts):
    """Два правила до неподвижной точки, без добавления новых идентификаторов.

    R1: type(x, A) & subclass_of(A, B) -> type(x, B).
    R2: requires(x, y) & requires(y, z) -> requires(x, z).
    Отсутствие тройки не означает её отрицание (открытый мир).
    """
    known = set(facts)
    passes = 0
    while True:
        extra = set()
        subclasses = {}
        requirements = {}
        for subject, predicate, obj in known:
            if predicate == 'subclass_of':
                subclasses.setdefault(subject, set()).add(obj)
            elif predicate == 'requires':
                requirements.setdefault(subject, set()).add(obj)
        for subject, predicate, obj in known:
            if predicate == 'type':
                extra.update((subject, 'type', parent) for parent in subclasses.get(obj, ()))
            elif predicate == 'requires':
                extra.update((subject, 'requires', ancestor) for ancestor in requirements.get(obj, ()))
        extra -= known
        if not extra:
            return known, passes
        known.update(extra)
        passes += 1


def graph_report(con, course_id):
    graph = from_database(con)
    requirements = reachable_requirements(graph, course_id)
    facts, instances = initial_facts(con)
    derived, passes = infer(facts)
    return {
        'selected_course': course_id,
        'edge_meaning': 'курс -> непосредственно требуемый курс',
        'vertices': sorted(graph),
        'edges': [[v, w] for v in sorted(graph) for w in sorted(graph[v])],
        'has_cycle': has_cycle(graph),
        'direct_requirements': sorted(graph[course_id]),
        'reachable_requirements': requirements,
        'paths': {v: shortest_path(graph, course_id, v) for v in requirements},
        'unreachable': sorted(set(graph) - set(requirements) - {course_id}),
        'classes': list(CLASSES), 'properties': list(PROPERTIES),
        'instances': sorted(instances),
        'rules': ['type(x,A) & subclass_of(A,B) -> type(x,B)',
                  'requires(x,y) & requires(y,z) -> requires(x,z)'],
        'initial_facts': sorted(facts), 'new_facts': sorted(derived - facts),
        'successful_passes': passes,
        'semantics': 'Выводимые требования не заменяют прямые пороги оценок в транзакции. Отсутствие факта не означает его отрицания.'
    }
