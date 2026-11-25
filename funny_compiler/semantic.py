from . import ast_nodes as ast
from .source import FunnyError


INT_MIN = -(2 ** 31)
INT_MAX = 2 ** 31 - 1


class SemanticAnalyzer:
    def __init__(self, module):
        self.module = module
        self.functions = {}
        self.formulas = {}
        self.parameter_names = {}
        self.pending_invariants = {}

    def fail(self, message, node):
        raise FunnyError(message, getattr(node, "position", None))

    def analyze(self):
        names = set()
        for formula in self.module.formulas:
            if formula.name in names:
                self.fail(f"повторное объявление имени {formula.name!r}", formula)
            names.add(formula.name)
            self.formulas[formula.name] = formula
        for function in self.module.functions:
            if function.name in names:
                self.fail(f"повторное объявление имени {function.name!r}", function)
            names.add(function.name)
            self.functions[function.name] = function
        for formula in self.module.formulas:
            self.analyze_formula(formula)
        for function in self.module.functions:
            self.analyze_function(function)
        return self.module

    def validate_unique_definitions(self, definitions, owner):
        names = set()
        for definition in definitions:
            if definition.name in names:
                self.fail(f"имя {definition.name!r} объявлено повторно", definition)
            names.add(definition.name)
            if definition.type_name not in ("int", "int[]"):
                self.fail(f"неизвестный тип переменной {definition.type_name!r}", definition)
        return names

    def analyze_formula(self, formula):
        self.validate_unique_definitions(formula.params, formula)
        scope = {item.name: item.type_name for item in formula.params}
        self.check_predicate(formula.predicate, scope, set(scope), True, True)

    def analyze_function(self, function):
        parameter_names = self.validate_unique_definitions(function.params, function)
        return_names = self.validate_unique_definitions(function.returns, function)
        if len(function.returns) > 1 and any(item.type_name != "int" for item in function.returns):
            self.fail("множественный возврат через int[] поддерживает только значения типа int", function)
        local_names = set()
        for definition in function.locals:
            if definition.name in local_names:
                self.fail(f"имя локальной переменной {definition.name!r} объявлено повторно", definition)
            local_names.add(definition.name)
            if definition.type_name not in (None, "int", "int[]"):
                self.fail(f"неизвестный тип переменной {definition.type_name!r}", definition)
        overlap = parameter_names & return_names | parameter_names & local_names | return_names & local_names
        if overlap:
            self.fail(f"имя {sorted(overlap)[0]!r} повторно используется в функции", function)
        types = {}
        for item in function.params + function.returns + function.locals:
            types[item.name] = item.type_name
        function.local_types = {item.name: item.type_name for item in function.locals}
        if function.requires is not None:
            self.check_predicate(function.requires, types, parameter_names, True, True)
        if function.ensures is not None:
            self.check_predicate(function.ensures, types, parameter_names | return_names, True, True)
        invariants = []
        self.analyze_statement(function.body, types, parameter_names, invariants)
        for name, type_name in types.items():
            if type_name is None:
                definition = next((item for item in function.locals if item.name == name), function)
                self.fail(f"не удалось вывести тип локальной переменной {name!r}: нет присваивания", definition)
        for invariant in invariants:
            self.check_predicate(invariant, types, set(types), True, True)
        for item in function.locals:
            item.type_name = types[item.name]
        function.local_types = {item.name: types[item.name] for item in function.locals}
        function.local_types.update({item.name: item.type_name for item in function.returns})

    def analyze_statement(self, statement, types, parameters, invariants):
        if isinstance(statement, (ast.AssertStmt, ast.AssumeStmt)):
            self.check_predicate(statement.predicate, types, set(types), True, True)
            return
        if isinstance(statement, ast.Block):
            for child in statement.statements:
                self.analyze_statement(child, types, parameters, invariants)
            return
        if isinstance(statement, ast.Assign):
            if statement.name not in types:
                self.fail(f"неизвестная переменная {statement.name!r}", statement)
            if statement.name in parameters:
                self.fail(f"нельзя изменять параметр {statement.name!r}", statement)
            value_type = self.check_expression(statement.value, types, set(types))
            current_type = types[statement.name]
            if current_type is None:
                types[statement.name] = value_type
            elif current_type != value_type:
                self.fail(f"несовместимое присваивание: переменная {statement.name!r} имеет тип {current_type}, получен {value_type}", statement)
            return
        if isinstance(statement, ast.ArrayAssign):
            if statement.name not in types:
                self.fail(f"неизвестная переменная {statement.name!r}", statement)
            if statement.name in parameters:
                self.fail(f"нельзя изменять массив-параметр {statement.name!r}", statement)
            current_type = types[statement.name]
            if current_type is None:
                types[statement.name] = "int[]"
            elif current_type != "int[]":
                self.fail(f"индексная запись требует int[], переменная {statement.name!r} имеет тип {current_type}", statement)
            index_type = self.check_expression(statement.index, types, set(types))
            value_type = self.check_expression(statement.value, types, set(types))
            if index_type != "int":
                self.fail("индекс массива должен иметь тип int", statement.index)
            if value_type != "int":
                self.fail("элемент массива должен иметь тип int", statement.value)
            return
        if isinstance(statement, ast.TupleAssign):
            for name in statement.names:
                if name not in types:
                    self.fail(f"неизвестная переменная {name!r}", statement)
                if name in parameters:
                    self.fail(f"нельзя изменять параметр {name!r}", statement)
            if len(set(statement.names)) != len(statement.names):
                self.fail("в кортеже присваивания имена должны быть различными", statement)
            signature = self.functions.get(statement.call.name)
            if signature is None:
                self.fail(f"неизвестная функция {statement.call.name!r}", statement.call)
            self.check_call_arguments(statement.call.arguments, signature.params, types, set(types), statement.call)
            if len(signature.returns) < 2:
                self.fail("кортежное присваивание требует функцию с несколькими результатами", statement)
            if len(statement.names) != len(signature.returns):
                self.fail(f"функция {statement.call.name!r} возвращает {len(signature.returns)} значений, получено {len(statement.names)} переменных", statement)
            for name, output in zip(statement.names, signature.returns):
                current_type = types[name]
                if current_type is None:
                    types[name] = output.type_name
                elif current_type != output.type_name:
                    self.fail(f"переменная {name!r} имеет тип {current_type}, а функция возвращает {output.type_name}", statement)
            return
        if isinstance(statement, ast.IfStmt):
            self.check_predicate(statement.condition, types, set(types), False, False)
            self.analyze_statement(statement.then_branch, types, parameters, invariants)
            if statement.else_branch is not None:
                self.analyze_statement(statement.else_branch, types, parameters, invariants)
            return
        if isinstance(statement, ast.WhileStmt):
            self.check_predicate(statement.condition, types, set(types), False, False)
            if statement.invariant is not None:
                invariants.append(statement.invariant)
            self.analyze_statement(statement.body, types, parameters, invariants)
            return
        self.fail(f"неподдерживаемый оператор {type(statement).__name__}", statement)

    def check_call_arguments(self, arguments, parameters, types, visible, node):
        if len(arguments) != len(parameters):
            self.fail(f"ожидалось аргументов: {len(parameters)}, получено: {len(arguments)}", node)
        for argument, parameter in zip(arguments, parameters):
            actual = self.check_expression(argument, types, visible)
            if actual != parameter.type_name:
                self.fail(f"аргумент {parameter.name!r} имеет тип {actual}, ожидался {parameter.type_name}", argument)

    def check_expression(self, expression, types, visible):
        if isinstance(expression, ast.IntLiteral):
            if expression.value < INT_MIN or expression.value > INT_MAX:
                self.fail("целочисленная константа выходит за диапазон 32-битного int", expression)
            expression.inferred_type = "int"
            return "int"
        if isinstance(expression, ast.Variable):
            if expression.name not in visible or expression.name not in types:
                self.fail(f"переменная {expression.name!r} недоступна в этой области", expression)
            type_name = types[expression.name]
            if type_name is None:
                self.fail(f"тип переменной {expression.name!r} ещё не выведен", expression)
            expression.inferred_type = type_name
            return type_name
        if isinstance(expression, ast.UnaryExpr):
            if isinstance(expression.operand, ast.IntLiteral) and expression.operand.value == 2 ** 31:
                expression.operand.inferred_type = "int"
                expression.inferred_type = "int"
                return "int"
            operand_type = self.check_expression(expression.operand, types, visible)
            if operand_type != "int":
                self.fail("унарный минус применим только к int", expression)
            expression.inferred_type = "int"
            return "int"
        if isinstance(expression, ast.BinaryExpr):
            left_type = self.check_expression(expression.left, types, visible)
            right_type = self.check_expression(expression.right, types, visible)
            if left_type != "int" or right_type != "int":
                self.fail("арифметические операции требуют операнды типа int", expression)
            expression.inferred_type = "int"
            return "int"
        if isinstance(expression, ast.ArrayGet):
            if expression.name not in visible or expression.name not in types:
                self.fail(f"массив {expression.name!r} недоступен в этой области", expression)
            array_type = types[expression.name]
            if array_type is None:
                self.fail(f"тип массива {expression.name!r} ещё не выведен", expression)
            if array_type != "int[]":
                self.fail(f"индексное чтение требует int[], получен {array_type}", expression)
            index_type = self.check_expression(expression.index, types, visible)
            if index_type != "int":
                self.fail("индекс массива должен иметь тип int", expression.index)
            expression.inferred_type = "int"
            return "int"
        if isinstance(expression, ast.CallExpr):
            if expression.name == "length":
                if len(expression.arguments) != 1:
                    self.fail("length принимает ровно один аргумент", expression)
                argument_type = self.check_expression(expression.arguments[0], types, visible)
                if argument_type != "int[]":
                    self.fail(f"length ожидает int[], получен {argument_type}", expression.arguments[0])
                expression.inferred_type = "int"
                return "int"
            function = self.functions.get(expression.name)
            if function is None:
                self.fail(f"неизвестная функция {expression.name!r}", expression)
            self.check_call_arguments(expression.arguments, function.params, types, visible, expression)
            if len(function.returns) != 1:
                self.fail(f"функция {expression.name!r} возвращает несколько значений и не может использоваться в выражении", expression)
            expression.inferred_type = function.returns[0].type_name
            return expression.inferred_type
        self.fail(f"неподдерживаемое выражение {type(expression).__name__}", expression)

    def check_predicate(self, predicate, types, visible, allow_formulas, allow_quantifiers):
        if isinstance(predicate, ast.BoolLiteral):
            return "bool"
        if isinstance(predicate, ast.ComparePredicate):
            left_type = self.check_expression(predicate.left, types, visible)
            right_type = self.check_expression(predicate.right, types, visible)
            if left_type != "int" or right_type != "int":
                self.fail("сравнение требует два операнда типа int", predicate)
            return "bool"
        if isinstance(predicate, ast.LogicPredicate):
            self.check_predicate(predicate.left, types, visible, allow_formulas, allow_quantifiers)
            self.check_predicate(predicate.right, types, visible, allow_formulas, allow_quantifiers)
            return "bool"
        if isinstance(predicate, ast.NotPredicate):
            self.check_predicate(predicate.operand, types, visible, allow_formulas, allow_quantifiers)
            return "bool"
        if isinstance(predicate, ast.FormulaCall):
            if not allow_formulas:
                self.fail("формулы разрешены только в контрактах и инвариантах", predicate)
            formula = self.formulas.get(predicate.name)
            if formula is None:
                self.fail(f"неизвестная формула {predicate.name!r}", predicate)
            self.check_call_arguments(predicate.arguments, formula.params, types, visible, predicate)
            return "bool"
        if isinstance(predicate, ast.Quantifier):
            if not allow_quantifiers:
                self.fail("кванторы разрешены только в контрактах и инвариантах", predicate)
            if predicate.variable.name in visible:
                self.fail(f"имя кванторной переменной {predicate.variable.name!r} уже используется в области", predicate.variable)
            nested_types = dict(types)
            nested_types[predicate.variable.name] = predicate.variable.type_name
            nested_visible = set(visible) | {predicate.variable.name}
            self.check_predicate(predicate.predicate, nested_types, nested_visible, allow_formulas, allow_quantifiers)
            return "bool"
        self.fail(f"неподдерживаемый предикат {type(predicate).__name__}", predicate)
