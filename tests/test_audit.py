import json
import pathlib
import subprocess
import sys
import tempfile
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
SCRIPT = ROOT / ".agents/skills/config-drift-audit/scripts/audit.py"


class Audit(unittest.TestCase):
    def audit(self, a, b, overrides=None, declared=True, raw=False):
        with tempfile.TemporaryDirectory() as folder:
            files = []
            for n, obj in enumerate((a,b,overrides)):
                if n == 2 and obj is None:
                    continue
                path = pathlib.Path(folder) / str(n)
                path.write_text(obj if raw else json.dumps(obj), encoding="utf-8")
                files.append(path)
            before = [p.read_bytes() for p in files]
            cmd = [sys.executable, str(SCRIPT), str(files[0]), str(files[1])]
            if declared: cmd.append("--expected-baseline")
            if overrides is not None: cmd.extend(["--overrides",str(files[2])])
            run = subprocess.run(cmd,capture_output=True,text=True,timeout=10)
            self.assertEqual(before, [p.read_bytes() for p in files])
            self.assertEqual(run.stderr, "")
            return run.returncode, json.loads(run.stdout), run.stdout

    def invalid(self,a,b,overrides=None,raw=False):
        code,report,_=self.audit(a,b,overrides,raw=raw)
        self.assertEqual(code,2)
        self.assertEqual(report["classification"],"invalid_input")

    def test_equal(self):
        self.assertEqual(self.audit({"a":1},{"a":1})[0],0)

    def test_unexpected(self):
        code,r,_=self.audit({},{"a":{"child":1}})
        self.assertEqual(code,1)
        self.assertEqual(r["differences"]["unexpected"],[{"path":"/a","actual_type":"object"}])

    def test_missing(self):
        code,r,_=self.audit({"a":[1]}, {})
        self.assertEqual(code,1)
        self.assertEqual(r["differences"]["missing"],[{"path":"/a","expected_type":"array"}])

    def test_nested_change_no_values(self):
        code,r,raw=self.audit({"a":{"secret":"VALUE_OLD_987"}},{"a":{"secret":"VALUE_NEW_987"}})
        self.assertEqual(code,1)
        self.assertEqual(r["differences"]["changed"],[{"path":"/a/secret","type":"string"}])
        self.assertNotIn("VALUE_OLD_987",raw)
        self.assertNotIn("VALUE_NEW_987",raw)

    def test_false_not_integer(self):
        code,r,_=self.audit({"a":False},{"a":0})
        self.assertEqual(code,1)
        self.assertEqual(r["counts"]["type_drift"],1)

    def test_int_not_decimal(self):
        self.assertEqual(self.audit('{"a":1}','{"a":1.0}',raw=True)[1]["counts"]["type_drift"],1)

    def test_decimal_precision(self):
        self.assertEqual(self.audit('{"a":0.12345678901234567890}','{"a":0.12345678901234567891}',raw=True)[1]["counts"]["changed"],1)

    def test_decimal_equal(self):
        self.assertEqual(self.audit('{"a":1.00}','{"a":1e0}',raw=True)[0],0)

    def test_array_positional(self):
        code,r,_=self.audit({"a":[1,2]},{"a":[2,1,3]})
        self.assertEqual(code,1)
        self.assertEqual(r["counts"]["changed"],2)
        self.assertEqual(r["counts"]["unexpected"],1)

    def test_override(self):
        code,r,_=self.audit({"a":1},{"a":2},["/a"])
        self.assertEqual(code,0)
        self.assertEqual(r["counts"]["intentional_override"],1)

    def test_override_type_drift(self):
        code,r,_=self.audit({"a":1},{"a":"2"},["/a"])
        self.assertEqual(code,1)
        self.assertEqual(r["counts"]["type_drift"],1)
        self.assertEqual(r["counts"]["unused_override"],1)

    def test_override_missing(self):
        code,r,_=self.audit({"a":1},{},["/a"])
        self.assertEqual(code,1)
        self.assertEqual(r["counts"]["missing"],1)

    def test_override_unused(self):
        code,r,_=self.audit({"a":1},{"a":1},["/a"])
        self.assertEqual(code,0)
        self.assertEqual(r["counts"]["unused_override"],1)

    def test_override_exact(self):
        code,r,_=self.audit({"a":1,"ab":1},{"a":2,"ab":2},["/a"])
        self.assertEqual(code,1)
        self.assertEqual(r["counts"]["changed"],1)

    def test_escaped_pointer(self):
        code,r,_=self.audit({"~a/b":1},{"~a/b":2},["/~0a~1b"])
        self.assertEqual(code,0)
        self.assertEqual(r["differences"]["intentional_override"][0]["path"],"/~0a~1b")

    def test_array_override(self):
        self.assertEqual(self.audit({"a":[1]},{"a":[2]},["/a/0"])[0],0)

    def test_array_leading_zero(self):
        self.invalid({"a":[1]},{"a":[2]},["/a/00"])

    def test_object_numeric_key_exact(self):
        self.assertEqual(self.audit({"00":1},{"00":2},["/00"])[0],0)

    def test_bad_escape(self):
        self.invalid({"a~2":1},{"a~2":2},["/a~2"])

    def test_dotdot(self):
        self.invalid({"..":1},{"..":2},["/.."])

    def test_dot(self):
        self.invalid({".":1},{".":2},["/."])

    def test_empty_segment(self):
        self.invalid({"":1},{"":2},["/"])

    def test_root_override(self):
        self.invalid({"a":1},{"a":2},[""])

    def test_container_override(self):
        self.invalid({"a":{"b":1}},{"a":{"b":2}},["/a"])

    def test_duplicate_override(self):
        self.invalid({"a":1},{"a":2},["/a","/a"])

    def test_unresolved_override(self):
        self.invalid({"a":1},{"b":2},["/b"])

    def test_override_scalar_traversal(self):
        self.invalid({"a":1},{"a":2},["/a/b"])

    def test_bad_override_shape(self):
        self.invalid({"a":1},{"a":2},{"a":1})

    def test_bad_override_type(self):
        self.invalid({"a":1},{"a":2},[1])

    def test_missing_declaration(self):
        self.assertEqual(self.audit({}, {}, declared=False)[0],3)

    def test_duplicate_json_key(self):
        self.invalid('{"SECRET_DUP_1":1,"SECRET_DUP_1":2}','{}',raw=True)
        self.assertNotIn("SECRET_DUP_1",self.audit('{"SECRET_DUP_1":1,"SECRET_DUP_1":2}','{}',raw=True)[2])

    def test_invalid_json(self):
        self.assertNotIn("SECRET_BROKEN", self.audit('{"a":"SECRET_BROKEN','{}',raw=True)[2])

    def test_nonfinite_nan(self):
        self.invalid('{"a":NaN}','{}',raw=True)

    def test_nonfinite_inf(self):
        self.invalid('{"a":Infinity}','{}',raw=True)

    def test_decimal_exponent_bound(self):
        self.invalid('{"a":1e9999}','{}',raw=True)

    def test_huge_integer_bound(self):
        self.invalid('{"a":' + '9'*129 + '}','{}',raw=True)

    def test_root_not_object(self):
        self.invalid([],{})

    def test_oversize(self):
        self.invalid(" "*1000001,"{}",raw=True)

    def test_depth(self):
        self.invalid('{"a":'+'['*49+'0'+']'*49+'}',"{}",raw=True)

    def test_key_limit(self):
        self.invalid({"a"*161:1},{})

    def test_bad_surrogate(self):
        self.invalid('{"a":"\\ud800"}','{}',raw=True)

    def test_order(self):
        self.assertEqual(self.audit({"z":1,"a":1},{"z":2,"a":2})[2],self.audit({"a":1,"z":1},{"a":2,"z":2})[2])

    def test_sample(self):
        files=[ROOT/"examples"/name for name in ("expected.json","candidate.json","overrides.json")]
        code,r,raw=self.audit(*(p.read_text() for p in files),raw=True)
        self.assertEqual(code,1)
        self.assertEqual(r["counts"],{"missing":1,"unexpected":2,"changed":1,"type_drift":1,"intentional_override":1,"unused_override":1})
        self.assertEqual(raw,(ROOT/"examples/report.json").read_text())


if __name__=="__main__":
    unittest.main()
