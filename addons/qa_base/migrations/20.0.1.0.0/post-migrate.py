"""20.0.1.0.0 回填：把旧宽列（pressure/indentation/ratio/diameter）转成 qa_test_value 测点行。

老库有 5889 行检验明细，判定已经按新逻辑读测点值；不回填会导致历史检验单"没有测点值"。
只补缺失的（NOT EXISTS），可重复执行。
"""

LEGACY = [
    ("pressure", "cap.pressure"),
    ("indentation", "cap.indentation"),
    ("ratio", "cap.ratio"),
    ("diameter", "cap.diameter"),
]

SQL = """
INSERT INTO qa_test_value
    (line_id, measure_id, value_num, value_text, parse_state,
     create_date, write_date, create_uid, write_uid)
SELECT l.id, m.id, l.{column}, l.{column}::text, 'ok',
       NOW(), NOW(), 1, 1
  FROM qa_test_line l
  JOIN qa_measure m ON m.code = %s
 WHERE l.{column} IS NOT NULL
   AND NOT EXISTS (
        SELECT 1 FROM qa_test_value v
         WHERE v.line_id = l.id AND v.measure_id = m.id
   )
"""


# 旧判定只有 indicator（pressure/ratio/diameter/indentation），补上 measure_id
JUDGEMENT_SQL = """
UPDATE qa_judgement j
   SET measure_id = m.id
  FROM qa_measure m
 WHERE j.measure_id IS NULL
   AND j.indicator IS NOT NULL
   AND m.code = 'cap.' || j.indicator
"""


def migrate(cr, version):
    if not version:
        return
    for column, code in LEGACY:
        cr.execute(SQL.format(column=column), (code,))
    cr.execute(JUDGEMENT_SQL)
