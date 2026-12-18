-- Основная БД: 8 отношений в 3НФ. SQLite >= 3.37.
CREATE TABLE IF NOT EXISTS students (
    student_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(student_id)) > 0),
    full_name  TEXT NOT NULL CHECK(length(trim(full_name)) > 0),
    group_code TEXT NOT NULL CHECK(length(trim(group_code)) > 0),
    email TEXT UNIQUE CHECK(email IS NULL OR length(trim(email)) > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS teachers (
    teacher_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(teacher_id)) > 0),
    full_name TEXT NOT NULL CHECK(length(trim(full_name)) > 0)
) STRICT;

CREATE TABLE IF NOT EXISTS courses (
    course_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(course_id)) > 0),
    title TEXT NOT NULL UNIQUE CHECK(length(trim(title)) > 0),
    hours INTEGER NOT NULL CHECK(hours BETWEEN 1 AND 10000),
    discipline TEXT NOT NULL CHECK(discipline IN
        ('programming', 'databases', 'networks', 'project'))
) STRICT;

CREATE TABLE IF NOT EXISTS streams (
    stream_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(stream_id)) > 0),
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    teacher_id TEXT NOT NULL REFERENCES teachers(teacher_id),
    starts_on TEXT NOT NULL CHECK(length(starts_on)=10 AND date(starts_on, '+0 days') IS starts_on),
    ends_on TEXT NOT NULL CHECK(length(ends_on)=10 AND date(ends_on, '+0 days') IS ends_on),
    capacity INTEGER NOT NULL CHECK(capacity BETWEEN 1 AND 100),
    CHECK(starts_on < ends_on)
) STRICT;

CREATE TABLE IF NOT EXISTS prerequisites (
    course_id TEXT NOT NULL REFERENCES courses(course_id),
    required_course_id TEXT NOT NULL REFERENCES courses(course_id),
    min_grade INTEGER NOT NULL CHECK(min_grade BETWEEN 3 AND 5),
    PRIMARY KEY(course_id, required_course_id),
    CHECK(course_id <> required_course_id)
) STRICT;

CREATE TABLE IF NOT EXISTS enrollments (
    enrollment_id TEXT PRIMARY KEY NOT NULL CHECK(length(trim(enrollment_id)) > 0),
    student_id TEXT NOT NULL REFERENCES students(student_id),
    stream_id TEXT NOT NULL REFERENCES streams(stream_id),
    enrolled_on TEXT NOT NULL CHECK(length(enrolled_on)=10 AND date(enrolled_on, '+0 days') IS enrolled_on),
    UNIQUE(student_id, stream_id)
) STRICT;

CREATE TABLE IF NOT EXISTS results (
    enrollment_id TEXT PRIMARY KEY NOT NULL REFERENCES enrollments(enrollment_id),
    grade INTEGER NOT NULL CHECK(grade BETWEEN 2 AND 5),
    graded_on TEXT NOT NULL CHECK(length(graded_on)=10 AND date(graded_on, '+0 days') IS graded_on)
) STRICT;

CREATE TABLE IF NOT EXISTS enrollment_log (
    enrollment_id TEXT NOT NULL REFERENCES enrollments(enrollment_id),
    event_type TEXT NOT NULL CHECK(event_type IN ('ENROLLED', 'RESULT_RECORDED')),
    event_on TEXT NOT NULL CHECK(length(event_on)=10 AND date(event_on, '+0 days') IS event_on),
    PRIMARY KEY(enrollment_id, event_type)
) STRICT;

-- Покрывающий индекс для Q01 не требуется для корректности данных.
CREATE INDEX IF NOT EXISTS ix_enrollments_date
    ON enrollments(enrolled_on, enrollment_id, student_id, stream_id);
