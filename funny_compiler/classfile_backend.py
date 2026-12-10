import shutil
import struct
import subprocess
from pathlib import Path


def descriptor(type_name):
    if type_name == "int":
        return "I"
    if type_name == "int[]":
        return "LImmutableIntArray;"
    if type_name == "tuple":
        return "[I"
    if type_name == "bool":
        return "I"
    raise ValueError(f"unknown type {type_name}")


def method_descriptor(function):
    parameters = "".join(descriptor(item.type_name) for item in function.params)
    if len(function.returns) == 1:
        result = descriptor(function.returns[0].type_name)
    else:
        result = "[I"
    return f"({parameters}){result}"


def u1(value):
    return struct.pack(">B", value)


def u2(value):
    return struct.pack(">H", value)


def u4(value):
    return struct.pack(">I", value)


class ConstantPool:
    def __init__(self):
        self.entries = [None]
        self.cache = {}

    def add(self, key, tag, payload):
        existing = self.cache.get(key)
        if existing is not None:
            return existing
        index = len(self.entries)
        self.entries.append((tag, payload))
        self.cache[key] = index
        return index

    def utf8(self, value):
        encoded = value.encode("utf-8")
        if len(encoded) > 65535:
            raise ValueError("строковая константа слишком длинная для JVM")
        return self.add((1, value), 1, u2(len(encoded)) + encoded)

    def integer(self, value):
        return self.add((3, value), 3, struct.pack(">i", value))

    def class_info(self, name):
        return self.add((7, name), 7, u2(self.utf8(name)))

    def name_and_type(self, name, descriptor_value):
        return self.add((12, name, descriptor_value), 12, u2(self.utf8(name)) + u2(self.utf8(descriptor_value)))

    def method_ref(self, owner, name, descriptor_value):
        class_index = self.class_info(owner)
        name_type_index = self.name_and_type(name, descriptor_value)
        return self.add((10, owner, name, descriptor_value), 10, u2(class_index) + u2(name_type_index))

    def to_bytes(self):
        output = bytearray()
        for entry in self.entries[1:]:
            tag, payload = entry
            output.extend(u1(tag))
            output.extend(payload)
        return bytes(output)


class BytecodeAssembler:
    def __init__(self, constant_pool):
        self.constant_pool = constant_pool
        self.code = bytearray()
        self.labels = {}
        self.fixups = []
        self.label_counter = 0

    def new_label(self):
        label = ("internal", self.label_counter)
        self.label_counter += 1
        return label

    def mark(self, label):
        if label in self.labels:
            raise ValueError("повторная метка в JVM bytecode")
        self.labels[label] = len(self.code)

    def insn(self, opcode):
        self.code.extend(u1(opcode))

    def int_operand(self, opcode, value):
        self.code.extend(u1(opcode))
        self.code.extend(u1(value & 0xFF))

    def var(self, opcode, index):
        if index < 0 or index > 65535:
            raise ValueError("недопустимый индекс локальной переменной JVM")
        if index <= 255:
            self.code.extend(u1(opcode))
            self.code.extend(u1(index))
        else:
            self.code.extend(u1(196))
            self.code.extend(u1(opcode))
            self.code.extend(u2(index))

    def cp_instruction(self, opcode, index, invoke=False):
        self.code.extend(u1(opcode))
        self.code.extend(u2(index))
        if invoke:
            self.code.extend(b"\x00\x00")

    def push_int(self, value):
        if -1 <= value <= 5:
            self.insn(2 if value == -1 else 3 + value)
        elif -128 <= value <= 127:
            self.int_operand(16, value)
        elif -32768 <= value <= 32767:
            self.code.extend(u1(17))
            self.code.extend(struct.pack(">h", value))
        else:
            index = self.constant_pool.integer(value)
            if index <= 255:
                self.code.extend(u1(18))
                self.code.extend(u1(index))
            else:
                self.cp_instruction(19, index)

    def branch(self, opcode, label):
        opcode_position = len(self.code)
        self.code.extend(u1(opcode))
        patch_position = len(self.code)
        self.code.extend(b"\x00\x00")
        self.fixups.append((opcode_position, patch_position, label))

    def finish(self):
        for opcode_position, patch_position, label in self.fixups:
            if label not in self.labels:
                raise ValueError(f"неопределённая метка JVM: {label}")
            offset = self.labels[label] - opcode_position
            if offset < -32768 or offset > 32767:
                raise ValueError("слишком большой переход для короткой JVM-инструкции")
            self.code[patch_position:patch_position + 2] = struct.pack(">h", offset)
        if len(self.code) > 65535:
            raise ValueError("тело функции превышает максимальный размер JVM method code")
        return bytes(self.code)


def make_slot_map(function_ir):
    function = function_ir.function
    slots = {}
    types = {}
    next_slot = 0
    for item in function.params:
        slots[item.name] = next_slot
        types[item.name] = item.type_name
        next_slot += 1
    for item in function.returns + function.locals:
        slots[item.name] = next_slot
        types[item.name] = item.type_name
        next_slot += 1
    for name, type_name in function_ir.temp_types.items():
        slots[name] = next_slot
        types[name] = type_name
        next_slot += 1
    if next_slot > 65535:
        raise ValueError("функция использует слишком много локальных переменных JVM")
    return slots, types


def emit_load(assembler, value, slots, types):
    if isinstance(value, int):
        assembler.push_int(value)
        return
    type_name = types[value]
    assembler.var(21 if type_name in {"int", "bool"} else 25, slots[value])


def emit_store(assembler, name, slots, types):
    type_name = types[name]
    assembler.var(54 if type_name in {"int", "bool"} else 58, slots[name])


def emit_init(assembler, name, slots, types, constant_pool):
    type_name = types[name]
    if type_name in {"int", "bool"}:
        assembler.insn(3)
        assembler.var(54, slots[name])
        return
    if type_name == "int[]":
        assembler.insn(3)
        assembler.int_operand(188, 10)
        assembler.cp_instruction(184, constant_pool.method_ref("ImmutableIntArray", "of", "([I)LImmutableIntArray;"), True)
        assembler.var(58, slots[name])
        return
    if type_name == "tuple":
        assembler.insn(3)
        assembler.int_operand(188, 10)
        assembler.var(58, slots[name])
        return
    raise ValueError(f"unknown local type {type_name}")


def emit_instruction(assembler, instruction, function, function_map, class_name, slots, types, constant_pool):
    op = instruction.op
    args = instruction.args
    if op == "CONST":
        assembler.push_int(args[0])
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "MOVE":
        emit_load(assembler, args[0], slots, types)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "NEG":
        emit_load(assembler, args[0], slots, types)
        assembler.insn(116)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "BINARY":
        operator, left, right = args
        emit_load(assembler, left, slots, types)
        emit_load(assembler, right, slots, types)
        opcode = {"+": 96, "-": 100, "*": 104, "/": 108}[operator]
        assembler.insn(opcode)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "CMP":
        operator, left, right = args
        branch_opcode = {"==": 159, "!=": 160, "<": 161, ">=": 162, ">": 163, "<=": 164}[operator]
        yes_label = assembler.new_label()
        end_label = assembler.new_label()
        emit_load(assembler, left, slots, types)
        emit_load(assembler, right, slots, types)
        assembler.branch(branch_opcode, yes_label)
        assembler.insn(3)
        assembler.branch(167, end_label)
        assembler.mark(yes_label)
        assembler.insn(4)
        assembler.mark(end_label)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "NOT":
        yes_label = assembler.new_label()
        end_label = assembler.new_label()
        emit_load(assembler, args[0], slots, types)
        assembler.branch(153, yes_label)
        assembler.insn(3)
        assembler.branch(167, end_label)
        assembler.mark(yes_label)
        assembler.insn(4)
        assembler.mark(end_label)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op in {"AND", "OR", "IMPLIES"}:
        if op == "IMPLIES":
            assembler.insn(4)
            emit_load(assembler, args[0], slots, types)
            assembler.insn(130)
            emit_load(assembler, args[1], slots, types)
            assembler.insn(128)
        else:
            emit_load(assembler, args[0], slots, types)
            emit_load(assembler, args[1], slots, types)
            assembler.insn(126 if op == "AND" else 128)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op in {"CALL", "CALL_MULTI"}:
        function_name, values = args
        called = function_map[function_name]
        for value in values:
            emit_load(assembler, value, slots, types)
        ref = constant_pool.method_ref(class_name, function_name, method_descriptor(called))
        assembler.cp_instruction(184, ref, True)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "ARRAY_GET":
        array, index = args
        assembler.var(25, slots[array])
        emit_load(assembler, index, slots, types)
        ref = constant_pool.method_ref("ImmutableIntArray", "get", "(I)I")
        assembler.cp_instruction(182, ref, True)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "ARRAY_SET":
        array, index, value = args
        assembler.var(25, slots[array])
        emit_load(assembler, index, slots, types)
        emit_load(assembler, value, slots, types)
        ref = constant_pool.method_ref("ImmutableIntArray", "with", "(II)LImmutableIntArray;")
        assembler.cp_instruction(182, ref, True)
        emit_store(assembler, array, slots, types)
        return
    if op == "LENGTH":
        emit_load(assembler, args[0], slots, types)
        ref = constant_pool.method_ref("ImmutableIntArray", "length", "()I")
        assembler.cp_instruction(182, ref, True)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "TUPLE_GET":
        tuple_value, index = args
        emit_load(assembler, tuple_value, slots, types)
        assembler.push_int(index)
        assembler.insn(46)
        emit_store(assembler, instruction.dest, slots, types)
        return
    if op == "JUMP":
        assembler.branch(167, ("block", instruction.target))
        return
    if op == "BRANCH":
        emit_load(assembler, args[0], slots, types)
        assembler.branch(154, ("block", instruction.target))
        assembler.branch(167, ("block", instruction.false_target))
        return
    if op == "RETURN":
        if len(function.returns) == 1:
            name = args[0]
            type_name = types[name]
            emit_load(assembler, name, slots, types)
            assembler.insn(172 if type_name in {"int", "bool"} else 176)
            return
        assembler.push_int(len(args))
        assembler.int_operand(188, 10)
        for index, name in enumerate(args):
            assembler.insn(89)
            assembler.push_int(index)
            emit_load(assembler, name, slots, types)
            assembler.insn(79)
        assembler.insn(176)
        return
    raise ValueError(f"unknown IR instruction {op}")


def emit_function(function_ir, function_map, class_name, constant_pool, code_attribute_name):
    function = function_ir.function
    slots, types = make_slot_map(function_ir)
    assembler = BytecodeAssembler(constant_pool)
    for item in function.returns + function.locals:
        emit_init(assembler, item.name, slots, types, constant_pool)
    for name in function_ir.temp_types:
        emit_init(assembler, name, slots, types, constant_pool)
    for block in function_ir.blocks:
        assembler.mark(("block", block.identifier))
        for instruction in block.instructions:
            emit_instruction(assembler, instruction, function, function_map, class_name, slots, types, constant_pool)
    code = assembler.finish()
    max_call_arguments = max((len(instruction.args[1]) for block in function_ir.blocks for instruction in block.instructions if instruction.op in {"CALL", "CALL_MULTI"}), default=0)
    max_stack = max(8, max_call_arguments)
    code_info = u2(max_stack) + u2(len(slots)) + u4(len(code)) + code + u2(0) + u2(0)
    name_index = constant_pool.utf8(function.name)
    descriptor_index = constant_pool.utf8(method_descriptor(function))
    return u2(0x0009) + u2(name_index) + u2(descriptor_index) + u2(1) + u2(code_attribute_name) + u4(len(code_info)) + code_info


def build_class(module_ir, class_name):
    constant_pool = ConstantPool()
    this_class = constant_pool.class_info(class_name)
    super_class = constant_pool.class_info("java/lang/Object")
    code_attribute_name = constant_pool.utf8("Code")
    function_map = {item.name: item.function for item in module_ir.functions}
    method_infos = [emit_function(item, function_map, class_name, constant_pool, code_attribute_name) for item in module_ir.functions]
    constant_pool_bytes = constant_pool.to_bytes()
    if len(constant_pool.entries) > 65535:
        raise ValueError("слишком большой constant pool JVM")
    output = bytearray()
    output.extend(u4(0xCAFEBABE))
    output.extend(u2(0))
    output.extend(u2(49))
    output.extend(u2(len(constant_pool.entries)))
    output.extend(constant_pool_bytes)
    output.extend(u2(0x0031))
    output.extend(u2(this_class))
    output.extend(u2(super_class))
    output.extend(u2(0))
    output.extend(u2(0))
    output.extend(u2(len(method_infos)))
    for method_info in method_infos:
        output.extend(method_info)
    output.extend(u2(0))
    return bytes(output)


def run_process(command, cwd=None):
    result = subprocess.run(command, cwd=cwd, text=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if result.returncode != 0:
        message = result.stderr.strip() or result.stdout.strip() or f"команда завершилась с кодом {result.returncode}"
        raise RuntimeError(message)
    return result


def compile_module(module_ir, project_root, output_dir, class_name=None, keep_java=False):
    output_dir = Path(output_dir).resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    class_name = class_name or "FunnyModule"
    java_keywords = {"abstract", "assert", "boolean", "break", "byte", "case", "catch", "char", "class", "const", "continue", "default", "do", "double", "else", "enum", "extends", "final", "finally", "float", "for", "goto", "if", "implements", "import", "instanceof", "int", "interface", "long", "native", "new", "package", "private", "protected", "public", "return", "short", "static", "strictfp", "super", "switch", "synchronized", "this", "throw", "throws", "transient", "try", "void", "volatile", "while", "true", "false", "null"}
    if not class_name or not (class_name[0].isalpha() or class_name[0] in "_$") or any(not (char.isalnum() or char in "_$") for char in class_name) or class_name in java_keywords:
        raise ValueError("имя класса должно быть допустимым идентификатором Java и не быть ключевым словом")
    javac = shutil.which("javac")
    jar_tool = shutil.which("jar")
    if javac is None or jar_tool is None or shutil.which("java") is None:
        raise RuntimeError("не найдены java, javac или jar; установите JDK 11 или новее")
    project_root = Path(project_root).resolve()
    runtime_source = project_root / "runtime" / "ImmutableIntArray.java"
    runner_source = project_root / "runtime" / "FunnyRunner.java"
    run_process([javac, "--release", "8", "-Xlint:-options", "-encoding", "UTF-8", "-d", str(output_dir), str(runtime_source), str(runner_source)])
    class_file = output_dir / f"{class_name}.class"
    class_file.write_bytes(build_class(module_ir, class_name))
    runtime_jar = output_dir / "funny-runtime.jar"
    run_process([jar_tool, "--create", "--file", str(runtime_jar), "-C", str(output_dir), "ImmutableIntArray.class"])
    return class_file


def invoke_function(output_dir, class_name, function_name, arguments):
    java = shutil.which("java")
    if java is None:
        raise RuntimeError("не найден java; установите JDK 11 или новее")
    output_dir = Path(output_dir).resolve()
    classpath = str(output_dir)
    command = [java, "-cp", classpath, "FunnyRunner", class_name, function_name]
    command.extend(arguments)
    return run_process(command)
