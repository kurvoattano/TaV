import argparse
import json
import re
import sys
from pathlib import Path

from . import __version__
from .ir import lower, module_cfg_text
from .classfile_backend import compile_module
from .java_backend import invoke_function
from .lexer import Lexer
from .optimizer import optimize, module_ir_text
from .parser import Parser
from .semantic import SemanticAnalyzer
from .source import FunnyError


def class_name_from_path(path):
    stem = Path(path).stem
    cleaned = re.sub(r"[^A-Za-z0-9_$]", "_", stem)
    java_keywords = {"abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class", "const", "continue", "default", "do", "double", "else", "enum", "extends", "final", "finally", "float", "for", "goto", "if", "implements", "import", "instanceof", "int", "interface", "long", "native", "new", "package", "private", "protected", "public", "return", "short", "static", "strictfp", "super", "switch", "synchronized", "this", "throw", "throws", "transient", "try", "void", "volatile", "while", "true", "false", "null"}
    if not cleaned or not (cleaned[0].isalpha() or cleaned[0] in "_$") or cleaned in java_keywords:
        cleaned = "Funny_" + cleaned
    return cleaned


def load_module(source_path):
    path = Path(source_path)
    text = path.read_text(encoding="utf-8")
    try:
        tokens = Lexer(text).tokenize()
        module = Parser(tokens).parse()
        SemanticAnalyzer(module).analyze()
        return module
    except FunnyError as error:
        error.path = str(path)
        raise


def save_frontend_outputs(module, args):
    if args.emit_tokens:
        text = Path(args.source).read_text(encoding="utf-8")
        tokens = Lexer(text).tokenize()
        rendered = "\n".join(f"{token.position.line}:{token.position.column}\t{token.kind}\t{token.value}" for token in tokens)
        Path(args.emit_tokens).write_text(rendered + "\n", encoding="utf-8")
    if args.emit_ast:
        from dataclasses import asdict, is_dataclass

        def convert(value):
            if is_dataclass(value):
                result = {}
                for key, item in asdict(value).items():
                    if key == "position":
                        continue
                    result[key] = convert(item)
                return result
            if isinstance(value, list):
                return [convert(item) for item in value]
            if isinstance(value, dict):
                return {key: convert(item) for key, item in value.items()}
            return value

        Path(args.emit_ast).write_text(json.dumps(convert(module), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def prepare_ir(module, disable_optimization):
    module_ir = lower(module)
    if not disable_optimization:
        optimize(module_ir)
    return module_ir


def command_check(args):
    module = load_module(args.source)
    save_frontend_outputs(module, args)
    module_ir = prepare_ir(module, args.no_opt)
    if args.emit_ir:
        Path(args.emit_ir).write_text(module_ir_text(module_ir) + "\n", encoding="utf-8")
    if args.emit_cfg:
        Path(args.emit_cfg).write_text(module_cfg_text(module_ir) + "\n", encoding="utf-8")
    print(f"OK: {len(module.functions)} функций, {len(module.formulas)} формул")
    return module, module_ir


def command_compile(args):
    module, module_ir = command_check(args)
    output_dir = Path(args.out)
    name = args.class_name or class_name_from_path(args.source)
    project_root = Path(__file__).resolve().parent.parent
    class_file = compile_module(module_ir, project_root, output_dir, name)
    print(f"Скомпилировано: {class_file}")
    print(f"Runtime: {output_dir.resolve() / 'funny-runtime.jar'}")
    return name


def command_run(args):
    name = command_compile(args)
    result = invoke_function(args.out, name, args.function, args.args)
    if result.stdout:
        print(result.stdout, end="")
    if result.stderr:
        print(result.stderr, file=sys.stderr, end="")


def build_parser():
    parser = argparse.ArgumentParser(prog="funnyc", description="Компилятор Funny в JVM class-файлы")
    parser.add_argument("--version", action="version", version=f"funnyc {__version__}")
    subparsers = parser.add_subparsers(dest="command", required=True)

    def add_common(command):
        command.add_argument("source", help="исходный файл .funny")
        command.add_argument("--emit-tokens", metavar="FILE")
        command.add_argument("--emit-ast", metavar="FILE")
        command.add_argument("--emit-ir", metavar="FILE")
        command.add_argument("--emit-cfg", metavar="FILE")
        command.add_argument("--no-opt", action="store_true", help="отключить оптимизации TAC")

    check = subparsers.add_parser("check", help="лексический, синтаксический и семантический анализ")
    add_common(check)
    check.set_defaults(handler=command_check)

    compile_parser = subparsers.add_parser("compile", help="собрать JVM class-файл")
    add_common(compile_parser)
    compile_parser.add_argument("--out", default="build")
    compile_parser.add_argument("--class-name")
    compile_parser.set_defaults(handler=command_compile)

    run = subparsers.add_parser("run", help="скомпилировать и вызвать функцию")
    add_common(run)
    run.add_argument("--out", default="build")
    run.add_argument("--class-name")
    run.add_argument("--function", required=True)
    run.add_argument("--args", nargs="*", default=[])
    run.set_defaults(handler=command_run)
    return parser


def main(argv=None):
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.handler(args)
        return 0
    except FunnyError as error:
        print(error.format(), file=sys.stderr)
        return 1
    except (RuntimeError, ValueError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
