from . import ast_nodes as ast
from .source import FunnyError


class Parser:
    comparison_ops = {"==", "!=", "<", ">", "<=", ">="}
    reserved = {"requires", "returns", "ensures", "uses", "int", "if", "else", "while", "invariant", "true", "false", "not", "and", "or", "forall", "exists", "length", "assert", "assume"}

    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    @property
    def current(self):
        return self.tokens[self.index]

    def peek(self, distance=1):
        target = self.index + distance
        if target >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[target]

    def at(self, value):
        return self.current.value == value

    def kind(self, kind):
        return self.current.kind == kind

    def advance(self):
        token = self.current
        if token.kind != "EOF":
            self.index += 1
        return token

    def match(self, value):
        if self.at(value):
            return self.advance()
        return None

    def expect(self, value, message=None):
        if not self.at(value):
            raise FunnyError(message or f"ожидалось {value!r}, получено {self.current.value!r}", self.current.position)
        return self.advance()

    def expect_kind(self, kind, message=None):
        if not self.kind(kind):
            raise FunnyError(message or f"ожидался токен {kind}, получено {self.current.value!r}", self.current.position)
        return self.advance()

    def expect_identifier(self, message=None):
        token = self.expect_kind("IDENT", message or "ожидался идентификатор")
        if token.value in self.reserved:
            raise FunnyError(f"зарезервированное слово {token.value!r} нельзя использовать как идентификатор", token.position)
        return token

    def parse(self):
        module = ast.Module(position=self.current.position)
        while not self.kind("EOF"):
            name_token = self.expect_identifier("ожидалось объявление функции или формулы")
            self.expect("(")
            params = self.parse_parameter_list()
            self.expect(")")
            if self.match("=>"):
                predicate = self.parse_predicate()
                self.expect(";")
                module.formulas.append(ast.Formula(position=name_token.position, name=name_token.value, params=params, predicate=predicate))
                continue
            requires = None
            if self.match("requires"):
                requires = self.parse_predicate()
            self.expect("returns")
            returns = self.parse_typed_variable_list()
            ensures = None
            if self.match("ensures"):
                ensures = self.parse_predicate()
            locals_list = []
            if self.match("uses"):
                locals_list = self.parse_local_variable_list()
            body = self.parse_statement()
            module.functions.append(ast.Function(position=name_token.position, name=name_token.value, params=params, returns=returns, requires=requires, ensures=ensures, locals=locals_list, body=body))
        return module

    def parse_parameter_list(self):
        if self.at(")"):
            return []
        values = [self.parse_typed_variable()]
        while self.match(","):
            values.append(self.parse_typed_variable())
        return values

    def parse_typed_variable_list(self):
        values = [self.parse_typed_variable()]
        while self.match(","):
            values.append(self.parse_typed_variable())
        return values

    def parse_typed_variable(self):
        token = self.expect_identifier("ожидалось имя переменной")
        self.expect(":")
        type_name = self.parse_type()
        return ast.VarDef(position=token.position, name=token.value, type_name=type_name)

    def parse_local_variable_list(self):
        values = [self.parse_local_variable()]
        while self.match(","):
            values.append(self.parse_local_variable())
        return values

    def parse_local_variable(self):
        token = self.expect_identifier("ожидалось имя локальной переменной")
        type_name = None
        if self.match(":"):
            type_name = self.parse_type()
        return ast.VarDef(position=token.position, name=token.value, type_name=type_name)

    def parse_type(self):
        token = self.expect("int", "поддерживаются только типы int и int[]")
        if self.match("["):
            self.expect("]")
            return "int[]"
        return "int"

    def parse_statement(self):
        if self.match("assert"):
            token = self.tokens[self.index - 1]
            predicate = self.parse_predicate()
            self.expect(";")
            return ast.AssertStmt(position=token.position, predicate=predicate)
        if self.match("assume"):
            token = self.tokens[self.index - 1]
            predicate = self.parse_predicate()
            self.expect(";")
            return ast.AssumeStmt(position=token.position, predicate=predicate)
        if self.at("{"):
            return self.parse_block()
        if self.match("if"):
            position = self.tokens[self.index - 1].position
            self.expect("(")
            condition = self.parse_condition()
            self.expect(")")
            then_branch = self.parse_statement()
            else_branch = None
            if self.match("else"):
                else_branch = self.parse_statement()
            return ast.IfStmt(position=position, condition=condition, then_branch=then_branch, else_branch=else_branch)
        if self.match("while"):
            position = self.tokens[self.index - 1].position
            self.expect("(")
            condition = self.parse_condition()
            self.expect(")")
            invariant = None
            if self.match("invariant"):
                invariant = self.parse_predicate()
            body = self.parse_statement()
            return ast.WhileStmt(position=position, condition=condition, invariant=invariant, body=body)
        return self.parse_assignment()

    def parse_block(self):
        token = self.expect("{")
        statements = []
        while not self.at("}"):
            if self.kind("EOF"):
                raise FunnyError("незакрытый блок: ожидалась '}'", token.position)
            statements.append(self.parse_statement())
        self.expect("}")
        return ast.Block(position=token.position, statements=statements)

    def parse_assignment(self):
        first = self.expect_identifier("ожидался оператор присваивания")
        names = [first.value]
        while self.match(","):
            names.append(self.expect_identifier("ожидалось имя переменной").value)
        if len(names) > 1:
            self.expect("=")
            call = self.parse_call_expression()
            self.expect(";")
            return ast.TupleAssign(position=first.position, names=names, call=call)
        if self.match("["):
            index = self.parse_expression()
            self.expect("]")
            self.expect("=")
            value = self.parse_expression()
            self.expect(";")
            return ast.ArrayAssign(position=first.position, name=first.value, index=index, value=value)
        self.expect("=")
        value = self.parse_expression()
        self.expect(";")
        return ast.Assign(position=first.position, name=first.value, value=value)

    def parse_condition(self):
        return self.parse_predicate()

    def parse_predicate(self):
        return self.parse_implication()

    def parse_implication(self):
        left = self.parse_or()
        if self.match("->"):
            right = self.parse_implication()
            return ast.LogicPredicate(position=left.position, operator="->", left=left, right=right)
        return left

    def parse_or(self):
        expression = self.parse_and()
        while self.match("or"):
            right = self.parse_and()
            expression = ast.LogicPredicate(position=expression.position, operator="or", left=expression, right=right)
        return expression

    def parse_and(self):
        expression = self.parse_not()
        while self.match("and"):
            right = self.parse_not()
            expression = ast.LogicPredicate(position=expression.position, operator="and", left=expression, right=right)
        return expression

    def parse_not(self):
        token = self.match("not")
        if token:
            return ast.NotPredicate(position=token.position, operand=self.parse_not())
        return self.parse_predicate_atom()

    def parse_predicate_atom(self):
        if self.match("true"):
            return ast.BoolLiteral(position=self.tokens[self.index - 1].position, value=True)
        if self.match("false"):
            return ast.BoolLiteral(position=self.tokens[self.index - 1].position, value=False)
        if self.at("forall") or self.at("exists"):
            token = self.advance()
            self.expect("(")
            variable = self.parse_typed_variable()
            self.expect("|")
            predicate = self.parse_predicate()
            self.expect(")")
            return ast.Quantifier(position=token.position, kind=token.value, variable=variable, predicate=predicate)
        if self.at("("):
            saved = self.index
            opening = self.advance()
            try:
                expression = self.parse_predicate()
                self.expect(")")
                return expression
            except FunnyError:
                self.index = saved
        left = self.parse_expression()
        if self.current.value in self.comparison_ops:
            operator = self.advance()
            right = self.parse_expression()
            return ast.ComparePredicate(position=operator.position, operator=operator.value, left=left, right=right)
        if isinstance(left, ast.CallExpr):
            return ast.FormulaCall(position=left.position, name=left.name, arguments=left.arguments)
        raise FunnyError("ожидалось сравнение, логическое выражение или вызов формулы", self.current.position)

    def parse_expression(self):
        return self.parse_additive()

    def parse_additive(self):
        expression = self.parse_multiplicative()
        while self.at("+") or self.at("-"):
            operator = self.advance()
            right = self.parse_multiplicative()
            expression = ast.BinaryExpr(position=operator.position, operator=operator.value, left=expression, right=right)
        return expression

    def parse_multiplicative(self):
        expression = self.parse_unary()
        while self.at("*") or self.at("/"):
            operator = self.advance()
            right = self.parse_unary()
            expression = ast.BinaryExpr(position=operator.position, operator=operator.value, left=expression, right=right)
        return expression

    def parse_unary(self):
        token = self.match("-")
        if token:
            return ast.UnaryExpr(position=token.position, operator="-", operand=self.parse_unary())
        return self.parse_primary()

    def parse_call_expression(self):
        token = self.expect_identifier("ожидалось имя функции")
        self.expect("(")
        arguments = []
        if not self.at(")"):
            arguments.append(self.parse_expression())
            while self.match(","):
                arguments.append(self.parse_expression())
        self.expect(")")
        return ast.CallExpr(position=token.position, name=token.value, arguments=arguments)

    def parse_primary(self):
        if self.kind("INT"):
            token = self.advance()
            return ast.IntLiteral(position=token.position, value=int(token.value))
        if self.match("("):
            expression = self.parse_expression()
            self.expect(")")
            return expression
        if self.kind("IDENT") and self.current.value == "length" and self.peek().value == "(":
            token = self.advance()
            self.expect("(")
            arguments = []
            if not self.at(")"):
                arguments.append(self.parse_expression())
                while self.match(","):
                    arguments.append(self.parse_expression())
            self.expect(")")
            return ast.CallExpr(position=token.position, name=token.value, arguments=arguments)
        if self.kind("IDENT"):
            token = self.expect_identifier("ожидалось имя переменной или функции")
            if self.match("("):
                arguments = []
                if not self.at(")"):
                    arguments.append(self.parse_expression())
                    while self.match(","):
                        arguments.append(self.parse_expression())
                self.expect(")")
                return ast.CallExpr(position=token.position, name=token.value, arguments=arguments)
            if self.match("["):
                index = self.parse_expression()
                self.expect("]")
                return ast.ArrayGet(position=token.position, name=token.value, index=index)
            return ast.Variable(position=token.position, name=token.value)
        raise FunnyError(f"ожидалось выражение, получено {self.current.value!r}", self.current.position)
