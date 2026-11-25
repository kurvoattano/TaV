from dataclasses import dataclass, field
from . import ast_nodes as ast
from .source import FunnyError


@dataclass
class Instruction:
    op: str
    dest: str | None = None
    args: tuple = ()
    target: int | None = None
    false_target: int | None = None
    position: object = None


@dataclass
class BasicBlock:
    identifier: int
    instructions: list = field(default_factory=list)

    @property
    def terminated(self):
        return bool(self.instructions) and self.instructions[-1].op in {"JUMP", "BRANCH", "RETURN"}


@dataclass
class FunctionIR:
    name: str
    function: object
    blocks: list
    temp_types: dict


@dataclass
class ModuleIR:
    module: object
    functions: list


class Lowerer:
    def __init__(self):
        self.blocks = []
        self.current = None
        self.temp_counter = 0
        self.temp_types = {}
        self.function = None

    def new_block(self):
        block = BasicBlock(len(self.blocks))
        self.blocks.append(block)
        return block

    def new_temp(self, type_name="int"):
        name = f"__t{self.temp_counter}"
        self.temp_counter += 1
        self.temp_types[name] = type_name
        return name

    def emit(self, op, dest=None, args=(), target=None, false_target=None, position=None):
        if self.current.terminated:
            raise FunnyError("внутренняя ошибка: инструкция после терминатора блока", position)
        instruction = Instruction(op, dest, tuple(args), target, false_target, position)
        self.current.instructions.append(instruction)
        return instruction

    def lower_module(self, module):
        functions = []
        for function in module.functions:
            functions.append(self.lower_function(function))
        return ModuleIR(module, functions)

    def lower_function(self, function):
        self.blocks = []
        self.temp_counter = 0
        self.temp_types = {}
        self.function = function
        self.current = self.new_block()
        self.lower_statement(function.body)
        self.emit("RETURN", args=tuple(item.name for item in function.returns), position=function.position)
        function.temp_types = dict(self.temp_types)
        return FunctionIR(function.name, function, self.blocks, dict(self.temp_types))

    def lower_statement(self, statement):
        if isinstance(statement, (ast.AssertStmt, ast.AssumeStmt)):
            return
        if isinstance(statement, ast.Block):
            for child in statement.statements:
                self.lower_statement(child)
            return
        if isinstance(statement, ast.Assign):
            value = self.lower_expression(statement.value)
            self.emit("MOVE", statement.name, (value,), position=statement.position)
            return
        if isinstance(statement, ast.ArrayAssign):
            index = self.lower_expression(statement.index)
            value = self.lower_expression(statement.value)
            self.emit("ARRAY_SET", statement.name, (statement.name, index, value), position=statement.position)
            return
        if isinstance(statement, ast.TupleAssign):
            arguments = tuple(self.lower_expression(item) for item in statement.call.arguments)
            tuple_temp = self.new_temp("tuple")
            self.emit("CALL_MULTI", tuple_temp, (statement.call.name, arguments), position=statement.position)
            signature = next(item for item in self.function_module.functions if item.name == statement.call.name)
            for index, name in enumerate(statement.names):
                type_name = signature.returns[index].type_name
                value = self.new_temp(type_name)
                self.emit("TUPLE_GET", value, (tuple_temp, index), position=statement.position)
                self.emit("MOVE", name, (value,), position=statement.position)
            return
        if isinstance(statement, ast.IfStmt):
            condition = self.lower_condition(statement.condition)
            then_block = self.new_block()
            else_block = self.new_block() if statement.else_branch is not None else None
            join_block = self.new_block()
            self.emit("BRANCH", args=(condition,), target=then_block.identifier, false_target=(else_block or join_block).identifier, position=statement.position)
            self.current = then_block
            self.lower_statement(statement.then_branch)
            if not self.current.terminated:
                self.emit("JUMP", target=join_block.identifier, position=statement.position)
            if else_block is not None:
                self.current = else_block
                self.lower_statement(statement.else_branch)
                if not self.current.terminated:
                    self.emit("JUMP", target=join_block.identifier, position=statement.position)
            self.current = join_block
            return
        if isinstance(statement, ast.WhileStmt):
            condition_block = self.new_block()
            body_block = self.new_block()
            exit_block = self.new_block()
            self.emit("JUMP", target=condition_block.identifier, position=statement.position)
            self.current = condition_block
            condition = self.lower_condition(statement.condition)
            self.emit("BRANCH", args=(condition,), target=body_block.identifier, false_target=exit_block.identifier, position=statement.position)
            self.current = body_block
            self.lower_statement(statement.body)
            if not self.current.terminated:
                self.emit("JUMP", target=condition_block.identifier, position=statement.position)
            self.current = exit_block
            return
        raise FunnyError(f"внутренняя ошибка: неизвестный оператор {type(statement).__name__}", statement.position)

    def lower_condition(self, predicate):
        if isinstance(predicate, ast.BoolLiteral):
            value = self.new_temp("bool")
            self.emit("CONST", value, (1 if predicate.value else 0,), position=predicate.position)
            return value
        if isinstance(predicate, ast.ComparePredicate):
            left = self.lower_expression(predicate.left)
            right = self.lower_expression(predicate.right)
            value = self.new_temp("bool")
            self.emit("CMP", value, (predicate.operator, left, right), position=predicate.position)
            return value
        if isinstance(predicate, ast.NotPredicate):
            operand = self.lower_condition(predicate.operand)
            value = self.new_temp("bool")
            self.emit("NOT", value, (operand,), position=predicate.position)
            return value
        if isinstance(predicate, ast.LogicPredicate):
            left = self.lower_condition(predicate.left)
            right = self.lower_condition(predicate.right)
            value = self.new_temp("bool")
            operation = {"and": "AND", "or": "OR", "->": "IMPLIES"}[predicate.operator]
            self.emit(operation, value, (left, right), position=predicate.position)
            return value
        raise FunnyError("внутренняя ошибка: недопустимое условие в исполняемом коде", predicate.position)

    def lower_expression(self, expression):
        if isinstance(expression, ast.IntLiteral):
            value = self.new_temp("int")
            self.emit("CONST", value, (expression.value,), position=expression.position)
            return value
        if isinstance(expression, ast.Variable):
            return expression.name
        if isinstance(expression, ast.UnaryExpr):
            if isinstance(expression.operand, ast.IntLiteral) and expression.operand.value == 2 ** 31:
                value = self.new_temp("int")
                self.emit("CONST", value, (-(2 ** 31),), position=expression.position)
                return value
            operand = self.lower_expression(expression.operand)
            value = self.new_temp("int")
            self.emit("NEG", value, (operand,), position=expression.position)
            return value
        if isinstance(expression, ast.BinaryExpr):
            left = self.lower_expression(expression.left)
            right = self.lower_expression(expression.right)
            value = self.new_temp("int")
            self.emit("BINARY", value, (expression.operator, left, right), position=expression.position)
            return value
        if isinstance(expression, ast.ArrayGet):
            index = self.lower_expression(expression.index)
            value = self.new_temp("int")
            self.emit("ARRAY_GET", value, (expression.name, index), position=expression.position)
            return value
        if isinstance(expression, ast.CallExpr):
            if expression.name == "length":
                array = self.lower_expression(expression.arguments[0])
                value = self.new_temp("int")
                self.emit("LENGTH", value, (array,), position=expression.position)
                return value
            arguments = tuple(self.lower_expression(item) for item in expression.arguments)
            signature = next(item for item in self.function_module.functions if item.name == expression.name)
            value = self.new_temp(signature.returns[0].type_name)
            self.emit("CALL", value, (expression.name, arguments), position=expression.position)
            return value
        raise FunnyError(f"внутренняя ошибка: неизвестное выражение {type(expression).__name__}", expression.position)

    @property
    def function_module(self):
        return self._module

    @function_module.setter
    def function_module(self, value):
        self._module = value


def lower(module):
    lowerer = Lowerer()
    lowerer.function_module = module
    return lowerer.lower_module(module)


def operand_text(value):
    return str(value) if isinstance(value, int) else value


def function_ir_text(function_ir):
    lines = [f"function {function_ir.name}"]
    for block in function_ir.blocks:
        lines.append(f"B{block.identifier}:")
        for instruction in block.instructions:
            dest = f"{instruction.dest} = " if instruction.dest is not None else ""
            if instruction.op == "CONST":
                body = f"const {instruction.args[0]}"
            elif instruction.op == "MOVE":
                body = f"mov {operand_text(instruction.args[0])}"
            elif instruction.op == "NEG":
                body = f"neg {operand_text(instruction.args[0])}"
            elif instruction.op == "BINARY":
                body = f"{instruction.args[1]} {instruction.args[0]} {instruction.args[2]}"
            elif instruction.op == "CMP":
                body = f"{instruction.args[1]} {instruction.args[0]} {instruction.args[2]}"
            elif instruction.op in {"NOT", "AND", "OR", "IMPLIES"}:
                body = f"{instruction.op.lower()} " + ", ".join(operand_text(item) for item in instruction.args)
            elif instruction.op in {"CALL", "CALL_MULTI"}:
                body = f"call {instruction.args[0]}(" + ", ".join(operand_text(item) for item in instruction.args[1]) + ")"
            elif instruction.op == "ARRAY_GET":
                body = f"{instruction.args[0]}[{operand_text(instruction.args[1])}]"
            elif instruction.op == "ARRAY_SET":
                body = f"{instruction.args[0]}[{operand_text(instruction.args[1])}] = {operand_text(instruction.args[2])}"
            elif instruction.op == "LENGTH":
                body = f"length {operand_text(instruction.args[0])}"
            elif instruction.op == "TUPLE_GET":
                body = f"{operand_text(instruction.args[0])}[{instruction.args[1]}]"
            elif instruction.op == "JUMP":
                body = f"jump B{instruction.target}"
            elif instruction.op == "BRANCH":
                body = f"branch {operand_text(instruction.args[0])} ? B{instruction.target} : B{instruction.false_target}"
            elif instruction.op == "RETURN":
                body = "return " + ", ".join(instruction.args)
            else:
                body = instruction.op.lower()
            lines.append(f"  {dest}{body}")
    return "\n".join(lines)


def cfg_text(function_ir):
    lines = [f"digraph {function_ir.name} {{", "  rankdir=TB;"]
    for block in function_ir.blocks:
        label = "\\l".join(f"{item.op}" for item in block.instructions) + "\\l"
        lines.append(f'  B{block.identifier} [shape=box,label="B{block.identifier}\\l{label}"];')
        if block.instructions:
            last = block.instructions[-1]
            if last.op == "JUMP":
                lines.append(f"  B{block.identifier} -> B{last.target};")
            elif last.op == "BRANCH":
                lines.append(f"  B{block.identifier} -> B{last.target} [label=\"true\"];")
                lines.append(f"  B{block.identifier} -> B{last.false_target} [label=\"false\"];")
    lines.append("}")
    return "\n".join(lines)


def module_cfg_text(module_ir):
    lines = ["digraph FunnyModule {", "  rankdir=TB;"]
    for function_index, function_ir in enumerate(module_ir.functions):
        prefix = f"F{function_index}_"
        lines.append(f"  subgraph cluster_{function_index} {{")
        lines.append(f"    label=\"{function_ir.name}\";")
        for block in function_ir.blocks:
            instructions = []
            for instruction in block.instructions:
                instructions.append(instruction.op)
            label = "\\l".join(instructions) + "\\l"
            lines.append(f'    {prefix}B{block.identifier} [shape=box,label="B{block.identifier}\\l{label}"];')
            if block.instructions:
                last = block.instructions[-1]
                if last.op == "JUMP":
                    lines.append(f"    {prefix}B{block.identifier} -> {prefix}B{last.target};")
                elif last.op == "BRANCH":
                    lines.append(f"    {prefix}B{block.identifier} -> {prefix}B{last.target} [label=\"true\"];")
                    lines.append(f"    {prefix}B{block.identifier} -> {prefix}B{last.false_target} [label=\"false\"];")
        lines.append("  }")
    lines.append("}")
    return "\n".join(lines)
