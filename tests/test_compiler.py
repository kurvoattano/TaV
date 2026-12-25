import tempfile
import unittest
from pathlib import Path

from funny_compiler.lexer import Lexer
from funny_compiler.parser import Parser
from funny_compiler.semantic import SemanticAnalyzer
from funny_compiler.ir import lower
from funny_compiler.optimizer import optimize
from funny_compiler.classfile_backend import compile_module
from funny_compiler.java_backend import invoke_function
from funny_compiler.source import FunnyError


ROOT = Path(__file__).resolve().parents[1]


class CompilerTests(unittest.TestCase):
    def compile_text(self, text, directory):
        module = Parser(Lexer(text).tokenize()).parse()
        SemanticAnalyzer(module).analyze()
        module_ir = optimize(lower(module))
        return compile_module(module_ir, ROOT, directory, "TestModule")

    def run_function(self, directory, name, *arguments):
        return invoke_function(directory, "TestModule", name, list(arguments)).stdout.strip()

    def test_arithmetic_and_loop(self):
        text = """
        add(a: int, b: int) returns result: int {
            result = a + b;
        }
        fact(n: int) returns result: int uses i: int, acc: int {
            i = 1;
            acc = 1;
            while (i <= n) {
                acc = acc * i;
                i = i + 1;
            }
            result = acc;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "add", "i:7", "i:5"), "12")
            self.assertEqual(self.run_function(directory, "fact", "i:6"), "720")

    def test_multiple_returns(self):
        text = """
        pair(x: int) returns a: int, b: int {
            a = x + 1;
            b = x + 2;
        }
        sumPair(x: int) returns result: int uses a: int, b: int {
            a, b = pair(x);
            result = a + b;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "pair", "i:8"), "[9, 10]")
            self.assertEqual(self.run_function(directory, "sumPair", "i:8"), "19")

    def test_immutable_array_update(self):
        text = """
        grow() returns a: int[] {
            a[0] = 42;
            a[3] = 17;
        }
        update(source: int[]) returns result: int[] {
            result = source;
            result[1] = 9;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "grow"), "[42, 0, 0, 17]")
            self.assertEqual(self.run_function(directory, "update", "a:4,5"), "[4, 9]")

    def test_semantic_errors(self):
        text = """
        bad(a: int) returns result: int {
            a = 3;
            result = a;
        }
        """
        module = Parser(Lexer(text).tokenize()).parse()
        with self.assertRaises(FunnyError):
            SemanticAnalyzer(module).analyze()

    def test_recursion_and_reserved_java_method_name(self):
        text = """
        factorial(n: int) returns result: int {
            if (n <= 1) {
                result = 1;
            } else {
                result = n * factorial(n - 1);
            }
        }
        class(value: int) returns result: int {
            result = value + 1;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "factorial", "i:7"), "5040")
            self.assertEqual(self.run_function(directory, "class", "i:8"), "9")

    def test_constant_return_and_division_exception(self):
        text = """
        constant() returns result: int {
            result = 17;
        }
        divide(a: int, b: int) returns result: int {
            result = a / b;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            self.compile_text(text, directory)
            self.assertEqual(self.run_function(directory, "constant"), "17")
            with self.assertRaises(RuntimeError):
                self.run_function(directory, "divide", "i:1", "i:0")

    def test_array_bounds_and_parameter_immutability(self):
        text = """
        read(source: int[]) returns result: int {
            result = source[3];
        }
        negative() returns result: int[] {
            result[-1] = 4;
        }
        modify(source: int[]) returns result: int[] {
            source[0] = 3;
            result = source;
        }
        """
        module = Parser(Lexer(text).tokenize()).parse()
        with self.assertRaises(FunnyError):
            SemanticAnalyzer(module).analyze()
        valid = """
        read(source: int[]) returns result: int {
            result = source[3];
        }
        negative() returns result: int[] {
            result[-1] = 4;
        }
        """
        with tempfile.TemporaryDirectory() as directory:
            module = Parser(Lexer(valid).tokenize()).parse()
            SemanticAnalyzer(module).analyze()
            module_ir = optimize(lower(module))
            compile_module(module_ir, ROOT, directory, "TestModule")
            with self.assertRaises(RuntimeError):
                self.run_function(directory, "read", "a:1,2")
            with self.assertRaises(RuntimeError):
                self.run_function(directory, "negative")

    def test_parser_rejects_reserved_words_as_identifiers(self):
        text = """
        if(x: int) returns result: int {
            result = x;
        }
        """
        with self.assertRaises(FunnyError):
            Parser(Lexer(text).tokenize()).parse()

    def test_contract_syntax(self):
        text = (ROOT / "examples" / "contracts.funny").read_text(encoding="utf-8")
        module = Parser(Lexer(text).tokenize()).parse()
        SemanticAnalyzer(module).analyze()
        self.assertEqual(len(module.formulas), 1)


if __name__ == "__main__":
    unittest.main()
