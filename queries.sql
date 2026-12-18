-- Q01 | Отбор: зачисления за закрытый интервал дат
SELECT enrollment_id, student_id, stream_id, enrolled_on
FROM enrollments
WHERE enrolled_on BETWEEN :from_date AND :to_date
ORDER BY enrolled_on, enrollment_id;

-- Q02 | Отбор: курсы заданной минимальной продолжительности
SELECT course_id, title, hours
FROM courses
WHERE hours >= :min_hours
ORDER BY hours, course_id;

-- Q03 | Соединение: студенты выбранного потока
SELECT e.enrollment_id, s.student_id, s.full_name, c.title, p.stream_id
FROM enrollments AS e
JOIN students AS s ON s.student_id = e.student_id
JOIN streams AS p ON p.stream_id = e.stream_id
JOIN courses AS c ON c.course_id = p.course_id
WHERE p.stream_id = :stream_id
ORDER BY s.student_id, e.enrollment_id;

-- Q04 | Соединение: результаты указанного студента
SELECT r.enrollment_id, c.course_id, c.title, r.grade, r.graded_on
FROM results AS r
JOIN enrollments AS e ON e.enrollment_id = r.enrollment_id
JOIN streams AS p ON p.stream_id = e.stream_id
JOIN courses AS c ON c.course_id = p.course_id
WHERE e.student_id = :student_id
ORDER BY r.graded_on, r.enrollment_id;

-- Q05 | Соединение: все потоки, включая пустые
SELECT p.stream_id, c.title, e.enrollment_id, s.student_id, s.full_name
FROM streams AS p
JOIN courses AS c ON c.course_id = p.course_id
LEFT JOIN enrollments AS e ON e.stream_id = p.stream_id
LEFT JOIN students AS s ON s.student_id = e.student_id
ORDER BY p.stream_id, e.enrollment_id;

-- Q06 | Группировка: вместимость, занято и свободно
SELECT p.stream_id, p.capacity, COUNT(e.enrollment_id) AS occupied,
       p.capacity - COUNT(e.enrollment_id) AS available
FROM streams AS p
LEFT JOIN enrollments AS e ON e.stream_id = p.stream_id
GROUP BY p.stream_id, p.capacity
ORDER BY p.stream_id;

-- Q07 | Группировка: число зачислений по курсам
SELECT c.course_id, c.title, COUNT(e.enrollment_id) AS enrollment_count
FROM courses AS c
LEFT JOIN streams AS p ON p.course_id = c.course_id
LEFT JOIN enrollments AS e ON e.stream_id = p.stream_id
GROUP BY c.course_id, c.title
ORDER BY c.course_id;

-- Q08 | Группировка: средняя оценка только среди имеющихся результатов
SELECT c.course_id, c.title, COUNT(r.enrollment_id) AS result_count,
       AVG(r.grade) AS average_grade
FROM courses AS c
LEFT JOIN streams AS p ON p.course_id = c.course_id
LEFT JOIN enrollments AS e ON e.stream_id = p.stream_id
LEFT JOIN results AS r ON r.enrollment_id = e.enrollment_id
GROUP BY c.course_id, c.title
ORDER BY c.course_id;

-- Q09 | NOT EXISTS: студенты без зачислений
SELECT s.student_id, s.full_name
FROM students AS s
WHERE NOT EXISTS (SELECT 1 FROM enrollments AS e WHERE e.student_id = s.student_id)
ORDER BY s.student_id;

-- Q10 | Двойной NOT EXISTS: выполнены все прямые требования курса на дату
-- Свободные места и текущие записи здесь не проверяются: это вопрос об успеваемости.
SELECT s.student_id, s.full_name
FROM students AS s
WHERE EXISTS (SELECT 1 FROM courses AS c WHERE c.course_id = :course_id)
  AND NOT EXISTS (
    SELECT 1 FROM prerequisites AS req
    WHERE req.course_id = :course_id
      AND NOT EXISTS (
        SELECT 1 FROM enrollments AS e
        JOIN streams AS p ON p.stream_id = e.stream_id
        JOIN results AS r ON r.enrollment_id = e.enrollment_id
        WHERE e.student_id = s.student_id
          AND p.course_id = req.required_course_id
          AND r.grade >= req.min_grade
          AND r.graded_on <= :as_of
      )
  )
ORDER BY s.student_id;

-- Q11 | Изменение: зачисление (вызывается только внутри предметной транзакции)
INSERT INTO enrollments (enrollment_id, student_id, stream_id, enrolled_on)
VALUES (:enrollment_id, :student_id, :stream_id, :enrolled_on);

-- Q12 | Изменение: итоговая оценка (вызывается только внутри предметной транзакции)
INSERT INTO results (enrollment_id, grade, graded_on)
VALUES (:enrollment_id, :grade, :graded_on);
