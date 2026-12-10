from .ir import Instruction, ModuleIR


PURE_OPS = {"CONST", "MOVE", "NEG", "BINARY", "CMP", "NOT", "AND", "OR", "IMPLIES", "TUPLE_GET"}


def wrap_int(value):
    value &= 0xFFFFFFFF
    if value >= 0x80000000:
        value -= 0x100000000
    return value


def replace(value, constants):
    if isinstance(value, str):
        return constants.get(value, value)
    if isinstance(value, tuple):
        return tuple(replace(item, constants) for item in value)
    if isinstance(value, list):
        return [replace(item, constants) for item in value]
    return value


def fold_instruction(instruction):
    op = instruction.op
    args = instruction.args
    if op == "NEG" and isinstance(args[0], int):
        return wrap_int(-args[0])
    if op == "BINARY" and isinstance(args[1], int) and isinstance(args[2], int):
        operator, left, right = args
        if operator == "+":
            return wrap_int(left + right)
        if operator == "-":
            return wrap_int(left - right)
        if operator == "*":
            return wrap_int(left * right)
        if operator == "/" and right != 0:
            quotient = abs(left) // abs(right)
            if (left < 0) != (right < 0):
                quotient = -quotient
            return wrap_int(quotient)
    if op == "CMP" and isinstance(args[1], int) and isinstance(args[2], int):
        operator, left, right = args
        result = {
            "==": left == right,
            "!=": left != right,
            "<": left < right,
            ">": left > right,
            "<=": left <= right,
            ">=": left >= right,
        }[operator]
        return 1 if result else 0
    if op == "NOT" and isinstance(args[0], int):
        return 0 if args[0] else 1
    if op == "AND" and all(isinstance(item, int) for item in args):
        return 1 if args[0] != 0 and args[1] != 0 else 0
    if op == "OR" and all(isinstance(item, int) for item in args):
        return 1 if args[0] != 0 or args[1] != 0 else 0
    if op == "IMPLIES" and all(isinstance(item, int) for item in args):
        return 1 if args[0] == 0 or args[1] != 0 else 0
    return None


def instruction_uses(instruction):
    op = instruction.op
    args = instruction.args
    if op in {"CONST", "JUMP"}:
        return []
    if op in {"MOVE", "NEG", "NOT", "LENGTH"}:
        return [args[0]]
    if op in {"BINARY", "CMP", "AND", "OR", "IMPLIES"}:
        return [args[1], args[2]] if op in {"BINARY", "CMP"} else list(args)
    if op in {"CALL", "CALL_MULTI"}:
        return list(args[1])
    if op in {"ARRAY_GET"}:
        return list(args)
    if op == "ARRAY_SET":
        return list(args)
    if op == "TUPLE_GET":
        return [args[0]]
    if op == "BRANCH":
        return [args[0]]
    if op == "RETURN":
        return list(args)
    return []


def substitute_instruction(instruction, constants):
    op = instruction.op
    if op in {"CALL", "CALL_MULTI"}:
        args = (instruction.args[0], tuple(replace(item, constants) for item in instruction.args[1]))
    elif op == "ARRAY_SET":
        args = (instruction.args[0], replace(instruction.args[1], constants), replace(instruction.args[2], constants))
    elif op in {"ARRAY_GET"}:
        args = (instruction.args[0], replace(instruction.args[1], constants))
    elif op in {"TUPLE_GET"}:
        args = (replace(instruction.args[0], constants), instruction.args[1])
    elif op == "RETURN":
        args = instruction.args
    else:
        args = tuple(replace(item, constants) for item in instruction.args)
    return Instruction(instruction.op, instruction.dest, args, instruction.target, instruction.false_target, instruction.position)


def instruction_defs(instruction):
    if instruction.dest is None:
        return set()
    return {instruction.dest}


def block_successors(block):
    if not block.instructions:
        return []
    last = block.instructions[-1]
    if last.op == "JUMP":
        return [last.target]
    if last.op == "BRANCH":
        return [last.target, last.false_target]
    return []


def eliminate_dead_assignments(function_ir):
    blocks = {block.identifier: block for block in function_ir.blocks}
    live_in = {identifier: set() for identifier in blocks}
    live_out = {identifier: set() for identifier in blocks}
    changed = True
    while changed:
        changed = False
        for identifier in reversed(list(blocks)):
            block = blocks[identifier]
            outgoing = set()
            for successor in block_successors(block):
                outgoing.update(live_in[successor])
            incoming = set(outgoing)
            for instruction in reversed(block.instructions):
                incoming.difference_update(instruction_defs(instruction))
                incoming.update(item for item in instruction_uses(instruction) if isinstance(item, str))
            if outgoing != live_out[identifier] or incoming != live_in[identifier]:
                live_out[identifier] = outgoing
                live_in[identifier] = incoming
                changed = True
    for identifier, block in blocks.items():
        live = set(live_out[identifier])
        kept = []
        for instruction in reversed(block.instructions):
            dest = instruction.dest
            pure = instruction.op in PURE_OPS and not (instruction.op == "BINARY" and instruction.args[0] == "/")
            removable_destination = dest is not None and (dest.startswith("__t") or instruction.op == "MOVE")
            removable = removable_destination and pure and dest not in live
            if removable:
                continue
            live.difference_update(instruction_defs(instruction))
            live.update(item for item in instruction_uses(instruction) if isinstance(item, str))
            kept.append(instruction)
        block.instructions = list(reversed(kept))


def optimize_function(function_ir):
    for block in function_ir.blocks:
        constants = {}
        rewritten = []
        for original in block.instructions:
            instruction = substitute_instruction(original, constants)
            op = instruction.op
            if op == "CONST":
                constants[instruction.dest] = instruction.args[0]
            elif op == "MOVE":
                source = instruction.args[0]
                if isinstance(source, int):
                    constants[instruction.dest] = source
                else:
                    constants.pop(instruction.dest, None)
            elif instruction.dest is not None:
                folded = fold_instruction(instruction)
                if folded is not None:
                    instruction = Instruction("CONST", instruction.dest, (folded,), position=instruction.position)
                    constants[instruction.dest] = folded
                else:
                    constants.pop(instruction.dest, None)
            rewritten.append(instruction)
        block.instructions = rewritten
    eliminate_dead_assignments(function_ir)
    return function_ir


def optimize(module_ir):
    for function_ir in module_ir.functions:
        optimize_function(function_ir)
    return module_ir


def module_ir_text(module_ir):
    from .ir import function_ir_text
    return "\n\n".join(function_ir_text(item) for item in module_ir.functions)
