import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from database import ROOT, connect, init_schema, snapshot, counts
from import_data import load_data
from export_data import export_and_verify, read_export, canonical
from graph import make_graph, has_cycle, reachable_requirements, shortest_path, graph_report, infer
from normalization import closure, normalization_report
from operations import execute_operation, enroll_student, record_result, QUERIES
from validation import RuleError
from benchmark import run_benchmark


class SmallDataTests(unittest.TestCase):
    def setUp(self):
        self.con = connect()
        init_schema(self.con)
        self.stats = load_data(self.con, ROOT/'data'/'small')
        self.addCleanup(self.con.close)

    def test_schema_and_initial_data(self):
        self.assertEqual(self.stats['rejected'],0)
        self.assertEqual(counts(self.con), {'students':5,'teachers':4,'courses':5,'streams':5,
                                           'prerequisites':4,'enrollments':6,'results':6,'enrollment_log':12})
        self.assertEqual(len(QUERIES),12)
        self.assertEqual(self.con.execute('PRAGMA foreign_keys').fetchone()[0],1)
        self.assertEqual(self.con.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        self.assertEqual(self.con.execute('PRAGMA foreign_key_check').fetchall(),[])

    def test_duplicate_primary_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO students VALUES ('S001','Повтор','ГР-1',NULL)")

    def test_duplicate_student_stream(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO enrollments VALUES ('X','S001','P01','2026-01-02')")

    def test_foreign_key(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO enrollments VALUES ('X','S999','P01','2026-01-02')")

    def test_check_values(self):
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("UPDATE results SET grade=6 WHERE enrollment_id='E001'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("UPDATE streams SET capacity=0 WHERE stream_id='P01'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("UPDATE enrollments SET enrolled_on='2026-02-31' WHERE enrollment_id='E001'")
        with self.assertRaises(sqlite3.IntegrityError):
            self.con.execute("INSERT INTO prerequisites VALUES ('C01','C01',3)")

    def test_q01_exact(self):
        actual=execute_operation(self.con,1,('2026-01-01','2026-01-03'))
        self.assertEqual([(r['enrollment_id'],r['student_id'],r['stream_id'],r['enrolled_on']) for r in actual],
                         [('E001','S001','P01','2026-01-01'),('E002','S002','P01','2026-01-02'),
                          ('E003','S003','P01','2026-01-03')])

    def test_q05_exact_left_join(self):
        actual=execute_operation(self.con,5)
        self.assertEqual([(r['stream_id'],r['enrollment_id'],r['student_id']) for r in actual],
                         [('P01','E001','S001'),('P01','E002','S002'),('P01','E003','S003'),
                          ('P02','E004','S001'),('P02','E005','S002'),('P03','E006','S001'),
                          ('P04',None,None),('P05',None,None)])
        self.assertIsNone(actual[-1]['full_name'])

    def test_q10_exact_and_date(self):
        self.assertEqual(execute_operation(self.con,10,('C04','2026-03-01')),
                         [{'student_id':'S001','full_name':'Анна Лебедева'}])
        self.assertEqual(execute_operation(self.con,10,('C04','2026-02-19')),[])
        self.assertEqual(len(execute_operation(self.con,10,('C01','2026-03-01'))),5)
        self.assertEqual(execute_operation(self.con,10,('C99','2026-03-01')),[])

    def test_empty_and_aggregates(self):
        self.assertEqual(execute_operation(self.con,1,('2025-01-01','2025-12-31')),[])
        occupancy=execute_operation(self.con,6)
        self.assertEqual([(r['stream_id'],r['occupied'],r['available']) for r in occupancy],
                         [('P01',3,0),('P02',2,0),('P03',1,2),('P04',0,2),('P05',0,2)])
        self.assertEqual([(r['course_id'],r['enrollment_count']) for r in execute_operation(self.con,7)],
                         [('C01',3),('C02',2),('C03',1),('C04',0),('C05',0)])
        avg=execute_operation(self.con,8)
        self.assertAlmostEqual(avg[0]['average_grade'],10/3)
        self.assertEqual(avg[3]['result_count'],0)
        self.assertIsNone(avg[3]['average_grade'])
        self.assertEqual([r['student_id'] for r in execute_operation(self.con,9)],['S004','S005'])

    def test_other_selects_and_parameters(self):
        self.assertEqual([r['course_id'] for r in execute_operation(self.con,2,('54',))],['C02','C04'])
        self.assertEqual([r['student_id'] for r in execute_operation(self.con,3,('P02',))],['S001','S002'])
        self.assertEqual([r['enrollment_id'] for r in execute_operation(self.con,4,('S001',))],['E001','E004','E006'])
        self.assertEqual(execute_operation(self.con,3,("' OR 1=1 --",)),[])
        with self.assertRaises(RuleError):
            execute_operation(self.con,1,('2026-02-01','2026-01-01'))

    def test_full_stream_rejected(self):
        before=snapshot(self.con)
        with self.assertRaisesRegex(RuleError,'свободных мест'):
            enroll_student(self.con,'E007','S004','P01','2026-01-04')
        self.assertEqual(before,snapshot(self.con))

    def test_missing_prerequisite_rejected(self):
        before=snapshot(self.con)
        with self.assertRaisesRegex(RuleError,'Не выполнены'):
            enroll_student(self.con,'E007','S002','P04','2026-03-01')
        self.assertEqual(before,snapshot(self.con))

    def test_duplicate_late_and_bad_result(self):
        before=snapshot(self.con)
        with self.assertRaisesRegex(RuleError,'уже записан'):
            enroll_student(self.con,'E007','S001','P03','2026-02-01')
        with self.assertRaisesRegex(RuleError,'после начала'):
            enroll_student(self.con,'E007','S004','P05','2026-03-11')
        with self.assertRaises(RuleError):
            record_result(self.con,'E001',True,'2026-01-20')
        self.assertEqual(before,snapshot(self.con))

    def test_successful_enrollment_and_result(self):
        execute_operation(self.con,11,('E007','S001','P04','2026-03-01'))
        self.assertEqual(self.con.execute("SELECT count(*) FROM enrollment_log WHERE enrollment_id='E007'").fetchone()[0],1)
        with self.assertRaisesRegex(RuleError,'до окончания'):
            record_result(self.con,'E007',5,'2026-03-19')
        execute_operation(self.con,12,('E007','5','2026-03-20'))
        self.assertEqual(self.con.execute("SELECT grade FROM results WHERE enrollment_id='E007'").fetchone()[0],5)
        self.assertEqual([r[0] for r in self.con.execute("SELECT event_type FROM enrollment_log WHERE enrollment_id='E007' ORDER BY event_type")],['ENROLLED','RESULT_RECORDED'])
        self.assertFalse(self.con.in_transaction)

    def test_rollback_enrollment_both_stages(self):
        for stage in ('after_change','after_log'):
            with self.subTest(stage=stage):
                before=snapshot(self.con)
                with self.assertRaisesRegex(RuleError,'Искусственная ошибка'):
                    enroll_student(self.con,'E007','S001','P04','2026-03-01',stage)
                self.assertEqual(before,snapshot(self.con))
                self.assertFalse(self.con.in_transaction)

    def test_rollback_result_both_stages(self):
        enroll_student(self.con,'E007','S004','P05','2026-03-01')
        for stage in ('after_change','after_log'):
            with self.subTest(stage=stage):
                before=snapshot(self.con)
                with self.assertRaisesRegex(RuleError,'Искусственная ошибка'):
                    record_result(self.con,'E007',4,'2026-03-20',stage)
                self.assertEqual(before,snapshot(self.con))
                self.assertFalse(self.con.in_transaction)

    def test_repeat_import(self):
        before=snapshot(self.con)
        second=load_data(self.con,ROOT/'data'/'small')
        self.assertEqual((second['inserted'],second['unchanged'],second['rejected']),(0,26,0))
        self.assertEqual(before,snapshot(self.con))

    def test_export_and_read(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'export.json'
            restored=export_and_verify(self.con,path)
            self.assertEqual(canonical(restored['tables']),canonical(snapshot(self.con)))
            self.assertIsNone(restored['tables']['students'][2]['email'])
            self.assertIs(type(restored['tables']['results'][0]['grade']),int)
            payload=json.loads(path.read_text(encoding='utf-8'))
            payload['tables']['results'][0]['grade']=True
            path.write_text(json.dumps(payload),encoding='utf-8')
            with self.assertRaises(RuleError): read_export(path)

    def test_graph_and_inference(self):
        report=graph_report(self.con,'C04')
        self.assertFalse(report['has_cycle'])
        self.assertEqual(report['reachable_requirements'],['C01','C02','C03'])
        self.assertEqual(report['paths']['C01'],['C04','C02','C01'])
        self.assertEqual(report['unreachable'],['C05'])
        facts={tuple(t) for t in report['new_facts']}
        self.assertIn(('course:C04','requires','course:C01'),facts)
        self.assertIn(('course:C03','type','Course'),facts)
        self.assertGreaterEqual(len(report['instances']),8)
        self.assertGreaterEqual(len(report['classes']),4)
        self.assertGreaterEqual(len(report['properties']),3)

    def test_cycle_and_unreachable(self):
        g=make_graph(['A','B','C','D'], [('A','B'),('B','C'),('C','A')])
        self.assertTrue(has_cycle(g))
        self.assertEqual(reachable_requirements(g,'A'),['B','C'])
        self.assertIsNone(shortest_path(g,'A','D'))
        closed,_=infer({('A','requires','B'),('B','requires','C'),('C','requires','A')})
        self.assertEqual(len(closed),9)
        self.assertIn(('A','requires','C'),closed)

    def test_normalization(self):
        self.assertEqual(closure('E'),set('ESNPCTIUD'))
        self.assertEqual(closure('P'),set('PCTIU'))
        self.assertEqual(closure('SP'),set('ESNPCTIUD'))
        self.assertFalse(closure('S')==closure('SP'))
        self.assertEqual(normalization_report(self.con)['restored_rows'],6)


class MainDataTests(unittest.TestCase):
    def test_main_import_and_repeat(self):
        con=connect(); self.addCleanup(con.close); init_schema(con)
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/'errors.json'
            stats=load_data(con, ROOT/'data'/'main', path)
            self.assertEqual((stats['inserted'],stats['unchanged'],stats['rejected']),(182,2,6))
            self.assertEqual(counts(con),{'students':40,'teachers':5,'courses':8,'streams':12,
                                         'prerequisites':10,'enrollments':75,'results':45,'enrollment_log':120})
            self.assertEqual(sum(counts(con).values()),315)
            self.assertEqual(len(json.loads(path.read_text(encoding='utf-8'))['errors']),6)
            self.assertIsNone(con.execute("SELECT 1 FROM teachers WHERE teacher_id='T999'").fetchone())
            before=snapshot(con)
            again=load_data(con,ROOT/'data'/'main')
            self.assertEqual((again['inserted'],again['unchanged'],again['rejected']),(0,184,6))
            self.assertEqual(before,snapshot(con))
            self.assertEqual(con.execute('PRAGMA foreign_key_check').fetchall(),[])
            self.assertFalse(graph_report(con,'C08')['has_cycle'])

    def test_index_comparison(self):
        result=run_benchmark(n=10000)
        self.assertTrue(result['identical_results'])
        self.assertGreater(result['matched_rows'],0)
        self.assertEqual(len(result['without_index']['times_ms']),7)
        self.assertEqual(len(result['with_index']['times_ms']),7)
        self.assertIn('ix_enrollments_date',str(result['with_index']['plan']))


if __name__ == '__main__':
    unittest.main()
