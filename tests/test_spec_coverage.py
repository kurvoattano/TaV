import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from funny_compiler import ast_nodes as ast
from funny_compiler.classfile_backend import compile_module
from funny_compiler.ir import lower, module_cfg_text
from funny_compiler.java_backend import invoke_function
from funny_compiler.lexer import Lexer
from funny_compiler.optimizer import optimize, module_ir_text
from funny_compiler.parser import Parser
from funny_compiler.semantic import SemanticAnalyzer
from funny_compiler.source import FunnyError

ROOT = Path(__file__).resolve().parents[1]


class SpecCoverageTests(unittest.TestCase):
    def prepare(self, text):
        module = Parser(Lexer(text).tokenize()).parse()
        SemanticAnalyzer(module).analyze()
        return module

    def compile_text(self, text, directory, optimized=True, class_name="SpecModule"):
        module = self.prepare(text)
        module_ir = lower(module)
        if optimized:
            optimize(module_ir)
        compile_module(module_ir, ROOT, directory, class_name)
        return module, module_ir

    def run_function(self, directory, function, *arguments, class_name="SpecModule"):
        return invoke_function(directory, class_name, function, list(arguments)).stdout.strip()

    def test_tokens_ast_tac_and_cfg_artifacts(self):
        text = """
        sum(a: int, b: int) returns result: int {
            result = a + b;
        }
        """
        tokens = Lexer(text).tokenize()
        module = Parser(tokens).parse()
        SemanticAnalyzer(module).analyze()
        module_ir = lower(module)
        cfg = module_cfg_text(module_ir)
        tac = module_ir_text(module_ir)
        self.assertEqual(module.functions[0].name, "sum")
        self.assertIn("IDENT", [item.kind for item in tokens])
        self.assertIn("function sum", tac)
        self.assertIn("digraph FunnyModule", cfg)
        self.assertIn("B0", cfg)

    def test_boolean_operators_execute_correctly(self):
        text = """
        logicAnd(a: int, b: int) returns result: int {
            if (a > 0 and b > 0) { result = 1; } else { result = 0; }
        }
        logicOr(a: int, b: int) returns result: int {
            if (a > 0 or b > 0) { result = 1; } else { result = 0; }
        }
        logicNot(a: int) returns result: int {
            if (not (a > 0)) { result = 1; } else { result = 0; }
        }
        logicImplies(a: int, b: int) returns result: int {
            if (a > 0 -> b > 0) { result = 1; } else { result = 0; }
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "logicAnd", "i:1", "i:2"), "1")
            self.assertEqual(self.run_function(directory, "logicAnd", "i:1", "i:0"), "0")
            self.assertEqual(self.run_function(directory, "logicOr", "i:-1", "i:2"), "1")
            self.assertEqual(self.run_function(directory, "logicOr", "i:-1", "i:0"), "0")
            self.assertEqual(self.run_function(directory, "logicNot", "i:-1"), "1")
            self.assertEqual(self.run_function(directory, "logicNot", "i:1"), "0")
            self.assertEqual(self.run_function(directory, "logicImplies", "i:1", "i:0"), "0")
            self.assertEqual(self.run_function(directory, "logicImplies", "i:0", "i:0"), "1")
            self.assertEqual(self.run_function(directory, "logicImplies", "i:1", "i:1"), "1")

    def test_array_empty_length_copy_and_extension(self):
        text = """
        empty() returns result: int[] { }
        lengthOf(source: int[]) returns result: int { result = length(source); }
        copyUpdate() returns result: int uses a: int[], b: int[] {
            a[0] = 1;
            b = a;
            b[0] = 2;
            result = a[0] * 10 + b[0];
        }
        extend() returns result: int uses a: int[] {
            a[3] = 17;
            result = length(a) * 100 + a[0] * 10 + a[3];
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "empty"), "[]")
            self.assertEqual(self.run_function(directory, "lengthOf", "a:"), "0")
            self.assertEqual(self.run_function(directory, "lengthOf", "a:4,5,6"), "3")
            self.assertEqual(self.run_function(directory, "copyUpdate"), "12")
            self.assertEqual(self.run_function(directory, "extend"), "417")

    def test_int_boundaries_and_constant_pool_ldc(self):
        declarations = ["smallPoolConstant() returns result: int { result = 1000000000; }"]
        for index in range(270):
            declarations.append(f"filler{index:03d}() returns result: int {{ result = {index}; }}")
        declarations.extend([
            "largeConstant() returns result: int { result = 1000000000; }",
            "overflow() returns result: int { result = 2147483647 + 1; }",
            "minimum() returns result: int { result = -2147483648; }",
            "negativeDivision() returns result: int { result = -7 / 3; }",
        ])
        text = "\n".join(declarations)
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "smallPoolConstant"), "1000000000")
            self.assertEqual(self.run_function(directory, "largeConstant"), "1000000000")
            for function in ("smallPoolConstant", "largeConstant"):
                strict = subprocess.run(
                    ["java", "-Xverify:all", "-cp", directory, "FunnyRunner", "SpecModule", function],
                    text=True,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                )
                self.assertEqual(strict.returncode, 0, strict.stderr)
                self.assertEqual(strict.stdout.strip(), "1000000000")
            self.assertEqual(self.run_function(directory, "overflow"), "-2147483648")
            self.assertEqual(self.run_function(directory, "minimum"), "-2147483648")
            self.assertEqual(self.run_function(directory, "negativeDivision"), "-2")

    def test_optimized_and_unoptimized_programs_match(self):
        text = """
        calculate(a: int) returns result: int uses unused: int {
            unused = 100000 + 200000;
            result = (a * 3) + (4 * 5);
        }
        """
        with tempfile.TemporaryDirectory() as optimized_dir, tempfile.TemporaryDirectory() as plain_dir:
            _, optimized_ir = self.compile_text(text, optimized_dir, optimized=True)
            _, plain_ir = self.compile_text(text, plain_dir, optimized=False)
            optimized_text = module_ir_text(optimized_ir)
            plain_text = module_ir_text(plain_ir)
            self.assertLess(len(optimized_text), len(plain_text))
            self.assertEqual(self.run_function(optimized_dir, "calculate", "i:7"), "41")
            self.assertEqual(self.run_function(plain_dir, "calculate", "i:7"), "41")

    def test_contracts_formulas_and_quantifiers(self):
        text = """
        positive(x: int) => x > 0;
        nonnegative(x: int) => forall(k: int | k >= 0 -> k >= 0);
        identity(x: int) requires positive(x) returns result: int ensures result >= x {
            result = x;
        }
        """
        module = self.prepare(text)
        self.assertEqual(len(module.formulas), 2)
        self.assertEqual(len(module.functions), 1)

    def test_negative_semantic_cases(self):
        cases = [
            "f(a: int) returns r: int { missing = 1; r = a; }",
            "f(a: int) returns r: int { a = 1; r = a; }",
            "f(a: int[]) returns r: int[] { a[0] = 1; r = a; }",
            "one(a: int) returns r: int { r = a; } two() returns r: int { r = one(); }",
            "pair() returns a: int, b: int { a = 1; b = 2; } use() returns r: int uses x: int { x = pair(); r = x; }",
            "f(a: int) returns r: int { r = a + true; }",
            "f(a: int) returns r: int { r = unknown(a); }",
            "f(a: int) returns r: int { r = length(a); }",
            "one(a: int) returns r: int { r = a; } bad() returns r: int uses x: int { x = one(true); r = x; }",
            "triple() returns a: int, b: int, c: int { a = 1; b = 2; c = 3; } bad() returns r: int uses x: int, y: int { x, y = triple(); r = x + y; }",
            "f(a: int) returns r: int { r = a; } f(a: int) returns s: int { s = a; }",
        ]
        for text in cases:
            with self.subTest(text=text):
                with self.assertRaises(FunnyError):
                    self.prepare(text)

    def test_jvm_class_abi(self):
        text = """
        add(a: int, b: int) returns result: int { result = a + b; }
        pair(x: int) returns first: int, second: int { first = x; second = x + 1; }
        values() returns result: int[] { result[0] = 3; }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            result = subprocess.run(
                ["javap", "-classpath", directory, "-p", "-s", "SpecModule"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("public final class SpecModule", result.stdout)
            self.assertIn("public static int add(int, int)", result.stdout)
            self.assertIn("public static int[] pair(int)", result.stdout)
            self.assertIn("public static ImmutableIntArray values()", result.stdout)
            strict = subprocess.run(
                ["java", "-Xverify:all", "-cp", directory, "FunnyRunner", "SpecModule", "add", "i:7", "i:5"],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(strict.returncode, 0, strict.stderr)
            self.assertEqual(strict.stdout.strip(), "12")
            jar_contents = subprocess.run(
                ["jar", "tf", str(Path(directory) / "funny-runtime.jar")],
                text=True,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            self.assertEqual(jar_contents.returncode, 0, jar_contents.stderr)
            self.assertIn("ImmutableIntArray.class", jar_contents.stdout)

    def test_all_comparisons_and_mutual_recursion(self):
        text = """
        compare(a: int, b: int) returns result: int {
            if (a == b) { result = result + 1; }
            if (a != b) { result = result + 10; }
            if (a < b) { result = result + 100; }
            if (a > b) { result = result + 1000; }
            if (a <= b) { result = result + 10000; }
            if (a >= b) { result = result + 100000; }
        }
        even(n: int) returns result: int {
            if (n == 0) { result = 1; } else { result = odd(n - 1); }
        }
        odd(n: int) returns result: int {
            if (n == 0) { result = 0; } else { result = even(n - 1); }
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "compare", "i:2", "i:3"), "10110")
            self.assertEqual(self.run_function(directory, "compare", "i:4", "i:4"), "110001")
            self.assertEqual(self.run_function(directory, "even", "i:12"), "1")
            self.assertEqual(self.run_function(directory, "odd", "i:9"), "1")

    def test_three_value_tuple_and_inferred_array_local(self):
        text = """
        triple(x: int) returns a: int, b: int, c: int {
            a = x;
            b = x + 1;
            c = x + 2;
        }
        sumTriple(x: int) returns result: int uses a: int, b: int, c: int {
            a, b, c = triple(x);
            result = a + b + c;
        }
        inferredArray() returns result: int[] uses values {
            values[0] = 10;
            values[2] = 30;
            result = values;
        }
        inferredScalar(x: int) returns result: int uses temporary {
            temporary = x + 1;
            result = temporary;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "triple", "i:5"), "[5, 6, 7]")
            self.assertEqual(self.run_function(directory, "sumTriple", "i:5"), "18")
            self.assertEqual(self.run_function(directory, "inferredArray"), "[10, 0, 30]")
            self.assertEqual(self.run_function(directory, "inferredScalar", "i:41"), "42")

    def test_syntax_and_position_diagnostics(self):
        with self.assertRaises(FunnyError):
            Parser(Lexer("f() returns result: int { result = 1 }").tokenize()).parse()
        with self.assertRaises(FunnyError):
            Lexer("f() returns result: int { result = @; }").tokenize()
        with self.assertRaises(FunnyError) as context:
            self.prepare("f() returns result: int {\n    result = missing;\n}")
        self.assertIn(":2:", context.exception.format())

    def test_assert_and_assume_statements(self):
        text = """
        positive(x: int) => x > 0;
        checked(x: int) returns result: int {
            assert positive(x);
            assume x >= 0;
            result = x + 1;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            module, module_ir = self.compile_text(text, directory)
            self.assertEqual(len(module.functions), 1)
            self.assertEqual(self.run_function(directory, "checked", "i:7"), "8")
            self.assertEqual(self.run_function(directory, "checked", "i:-7"), "-6")
            tac = module_ir_text(module_ir)
            self.assertIn("function checked", tac)
            self.assertNotIn("ASSERT", tac)
            self.assertNotIn("ASSUME", tac)
        invalid = "f(x: int) returns result: int { assert missing > 0; result = x; }"
        with self.assertRaises(FunnyError):
            self.prepare(invalid)

    def test_out_of_range_integer_literal_is_rejected(self):
        text = "f() returns result: int { result = 2147483648; }"
        with self.assertRaises(FunnyError):
            self.prepare(text)

    def test_wide_local_variable_slots(self):
        local_names = [f"v{index}: int" for index in range(260)]
        text = f"""
        wideLocal(x: int) returns result: int uses {', '.join(local_names)} {{
            v259 = x + 1;
            result = v259;
        }}
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "wideLocal", "i:41"), "42")

    def test_frontend_golden_tokens_ast_and_array_lowering(self):
        text = "copy(source: int[]) returns result: int[] { result = source; result[2] = 9; }"
        tokens = Lexer(text).tokenize()
        self.assertEqual(
            [(item.kind, item.value) for item in tokens],
            [
                ("IDENT", "copy"), ("(", "("), ("IDENT", "source"), (":", ":"),
                ("IDENT", "int"), ("[", "["), ("]", "]"), (")", ")"),
                ("IDENT", "returns"), ("IDENT", "result"), (":", ":"),
                ("IDENT", "int"), ("[", "["), ("]", "]"), ("{", "{"),
                ("IDENT", "result"), ("=", "="), ("IDENT", "source"), (";", ";"),
                ("IDENT", "result"), ("[", "["), ("INT", "2"), ("]", "]"),
                ("=", "="), ("INT", "9"), (";", ";"), ("}", "}"), ("EOF", ""),
            ],
        )
        module = Parser(tokens).parse()
        SemanticAnalyzer(module).analyze()
        function = module.functions[0]
        self.assertEqual(function.name, "copy")
        self.assertEqual([(item.name, item.type_name) for item in function.params], [("source", "int[]")])
        self.assertEqual([(item.name, item.type_name) for item in function.returns], [("result", "int[]")])
        self.assertIsInstance(function.body, ast.Block)
        self.assertEqual(len(function.body.statements), 2)
        self.assertIsInstance(function.body.statements[0], ast.Assign)
        self.assertIsInstance(function.body.statements[0].value, ast.Variable)
        self.assertIsInstance(function.body.statements[1], ast.ArrayAssign)
        self.assertEqual(function.body.statements[1].name, "result")
        module_ir = lower(module)
        operations = [instruction.op for block in module_ir.functions[0].blocks for instruction in block.instructions]
        self.assertIn("MOVE", operations)
        self.assertIn("ARRAY_SET", operations)
        update = next(instruction for block in module_ir.functions[0].blocks for instruction in block.instructions if instruction.op == "ARRAY_SET")
        self.assertEqual(update.dest, "result")
        self.assertEqual(update.args[0], "result")

    def test_contract_examples_compile_and_execute(self):
        text = (ROOT / "examples" / "contracts.funny").read_text(encoding="utf-8")
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "absolute", "i:7"), "7")
            self.assertEqual(self.run_function(directory, "absolute", "i:-7"), "7")
            self.assertEqual(self.run_function(directory, "sumTo", "i:5"), "15")
            self.assertEqual(self.run_function(directory, "sumTo", "i:0"), "0")

    def test_exact_jvm_runtime_exception_types(self):
        text = """
        divide(a: int, b: int) returns result: int {
            result = a / b;
        }
        read(source: int[]) returns result: int {
            result = source[3];
        }
        negativeWrite() returns result: int[] {
            result[-1] = 4;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            cases = [
                ("divide", ["i:1", "i:0"], "java.lang.ArithmeticException"),
                ("read", ["a:1,2"], "java.lang.ArrayIndexOutOfBoundsException"),
                ("negativeWrite", [], "java.lang.ArrayIndexOutOfBoundsException"),
            ]
            for function, arguments, exception_name in cases:
                with self.subTest(function=function):
                    with self.assertRaises(RuntimeError) as context:
                        self.run_function(directory, function, *arguments)
                    self.assertIn(exception_name, str(context.exception))

    def test_explicit_array_locals_start_empty(self):
        text = """
        localLength() returns result: int uses values: int[] {
            result = length(values);
        }
        emptyReturn() returns result: int[] {
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "localLength"), "0")
            self.assertEqual(self.run_function(directory, "emptyReturn"), "[]")

    def test_cfg_contains_branch_and_loop_edges(self):
        text = """
        count(n: int) returns result: int uses i: int, total: int {
            i = 0;
            total = 0;
            while (i < n) {
                if (i < 2) {
                    total = total + 1;
                } else {
                    total = total + 2;
                }
                i = i + 1;
            }
            result = total;
        }
        """
        module = self.prepare(text)
        module_ir = lower(module)
        cfg = module_cfg_text(module_ir)
        operations = [instruction.op for block in module_ir.functions[0].blocks for instruction in block.instructions]
        self.assertGreaterEqual(operations.count("BRANCH"), 2)
        self.assertGreaterEqual(operations.count("JUMP"), 2)
        self.assertIn("[label=\"true\"]", cfg)
        self.assertIn("[label=\"false\"]", cfg)
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "count", "i:4"), "6")

    def test_optimizer_removes_dead_code_and_preserves_division_traps(self):
        text = """
        calculate(x: int) returns result: int uses unused: int {
            unused = 100 + 200;
            result = x * 2;
        }
        propagate() returns result: int uses first: int, second: int {
            first = 5;
            second = first;
            result = second + 3;
        }
        divideByZero() returns result: int uses unused: int {
            unused = 1 / 0;
            result = 5;
        }
        """
        module = self.prepare(text)
        optimized_ir = optimize(lower(module))
        optimized_text = module_ir_text(optimized_ir)
        self.assertNotIn("unused", optimized_text)
        self.assertIn("result = mov 8", optimized_text)
        self.assertIn("= 1 / 0", optimized_text)
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "calculate", "i:21"), "42")
            self.assertEqual(self.run_function(directory, "propagate"), "8")
            with self.assertRaises(RuntimeError) as context:
                self.run_function(directory, "divideByZero")
            self.assertIn("java.lang.ArithmeticException", str(context.exception))


if __name__ == "__main__":
    unittest.main()
