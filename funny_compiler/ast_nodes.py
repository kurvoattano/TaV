from dataclasses import dataclass, field
from .source import Position


@dataclass
class Node:
    position: Position | None = None


@dataclass
class Module(Node):
    functions: list = field(default_factory=list)
    formulas: list = field(default_factory=list)


@dataclass
class VarDef(Node):
    name: str = ""
    type_name: str | None = None


@dataclass
class Function(Node):
    name: str = ""
    params: list = field(default_factory=list)
    returns: list = field(default_factory=list)
    requires: object = None
    ensures: object = None
    locals: list = field(default_factory=list)
    body: object = None
    local_types: dict = field(default_factory=dict)
    temp_types: dict = field(default_factory=dict)


@dataclass
class Formula(Node):
    name: str = ""
    params: list = field(default_factory=list)
    predicate: object = None


@dataclass
class IntLiteral(Node):
    value: int = 0
    inferred_type: str = "int"


@dataclass
class BoolLiteral(Node):
    value: bool = False
    inferred_type: str = "bool"


@dataclass
class Variable(Node):
    name: str = ""
    inferred_type: str | None = None


@dataclass
class UnaryExpr(Node):
    operator: str = ""
    operand: object = None
    inferred_type: str | None = None


@dataclass
class BinaryExpr(Node):
    operator: str = ""
    left: object = None
    right: object = None
    inferred_type: str | None = None


@dataclass
class CallExpr(Node):
    name: str = ""
    arguments: list = field(default_factory=list)
    inferred_type: str | None = None


@dataclass
class ArrayGet(Node):
    name: str = ""
    index: object = None
    inferred_type: str = "int"


@dataclass
class ComparePredicate(Node):
    operator: str = ""
    left: object = None
    right: object = None
    inferred_type: str = "bool"


@dataclass
class LogicPredicate(Node):
    operator: str = ""
    left: object = None
    right: object = None
    inferred_type: str = "bool"


@dataclass
class NotPredicate(Node):
    operand: object = None
    inferred_type: str = "bool"


@dataclass
class FormulaCall(Node):
    name: str = ""
    arguments: list = field(default_factory=list)
    inferred_type: str = "bool"


@dataclass
class Quantifier(Node):
    kind: str = "forall"
    variable: VarDef | None = None
    predicate: object = None
    inferred_type: str = "bool"


@dataclass
class Block(Node):
    statements: list = field(default_factory=list)


@dataclass
class Assign(Node):
    name: str = ""
    value: object = None


@dataclass
class ArrayAssign(Node):
    name: str = ""
    index: object = None
    value: object = None


@dataclass
class TupleAssign(Node):
    names: list = field(default_factory=list)
    call: CallExpr | None = None


@dataclass
class IfStmt(Node):
    condition: object = None
    then_branch: object = None
    else_branch: object = None


@dataclass
class WhileStmt(Node):
    condition: object = None
    invariant: object = None
    body: object = None


@dataclass
class AssertStmt(Node):
    predicate: object = None


@dataclass
class AssumeStmt(Node):
    predicate: object = None
