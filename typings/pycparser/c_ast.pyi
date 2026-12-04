"""Stubs of the pycparser AST (generated from pycparser/_c_ast.cfg)."""

from typing import IO, Any, Iterator

from .plyparser import Coord

class Node:
    coord: Coord | None
    def children(self) -> tuple[tuple[str, Node], ...]: ...
    def __iter__(self) -> Iterator[Node]: ...
    def show(
        self, buf: IO[str] = ..., offset: int = ..., attrnames: bool = ..., nodenames: bool = ..., showcoord: bool = ...
    ) -> None: ...

class NodeVisitor:
    def visit(self, node: Node) -> Any: ...
    def generic_visit(self, node: Node) -> Any: ...

class ArrayDecl(Node):
    type: Any
    dim: Any
    dim_quals: list[Any]
    def __init__(self, type: Any, dim: Any, dim_quals: list[Any], coord: Coord | None = None) -> None: ...

class ArrayRef(Node):
    name: Any
    subscript: Any
    def __init__(self, name: Any, subscript: Any, coord: Coord | None = None) -> None: ...

class Assignment(Node):
    op: str
    lvalue: Any
    rvalue: Any
    def __init__(self, op: str, lvalue: Any, rvalue: Any, coord: Coord | None = None) -> None: ...

class Alignas(Node):
    alignment: Any
    def __init__(self, alignment: Any, coord: Coord | None = None) -> None: ...

class BinaryOp(Node):
    op: str
    left: Any
    right: Any
    def __init__(self, op: str, left: Any, right: Any, coord: Coord | None = None) -> None: ...

class Break(Node):
    def __init__(self, coord: Coord | None = None) -> None: ...

class Case(Node):
    expr: Any
    stmts: list[Any]
    def __init__(self, expr: Any, stmts: list[Any], coord: Coord | None = None) -> None: ...

class Cast(Node):
    to_type: Any
    expr: Any
    def __init__(self, to_type: Any, expr: Any, coord: Coord | None = None) -> None: ...

class Compound(Node):
    block_items: list[Any]
    def __init__(self, block_items: list[Any], coord: Coord | None = None) -> None: ...

class CompoundLiteral(Node):
    type: Any
    init: Any
    def __init__(self, type: Any, init: Any, coord: Coord | None = None) -> None: ...

class Constant(Node):
    type: str
    value: str
    def __init__(self, type: str, value: str, coord: Coord | None = None) -> None: ...

class Continue(Node):
    def __init__(self, coord: Coord | None = None) -> None: ...

class Decl(Node):
    name: str | None
    quals: list[Any]
    align: list[Any]
    storage: list[Any]
    funcspec: list[Any]
    type: Any
    init: Any
    bitsize: Any
    def __init__(
        self,
        name: str | None,
        quals: list[Any],
        align: list[Any],
        storage: list[Any],
        funcspec: list[Any],
        type: Any,
        init: Any,
        bitsize: Any,
        coord: Coord | None = None,
    ) -> None: ...

class DeclList(Node):
    decls: list[Any]
    def __init__(self, decls: list[Any], coord: Coord | None = None) -> None: ...

class Default(Node):
    stmts: list[Any]
    def __init__(self, stmts: list[Any], coord: Coord | None = None) -> None: ...

class DoWhile(Node):
    cond: Any
    stmt: Any
    def __init__(self, cond: Any, stmt: Any, coord: Coord | None = None) -> None: ...

class EllipsisParam(Node):
    def __init__(self, coord: Coord | None = None) -> None: ...

class EmptyStatement(Node):
    def __init__(self, coord: Coord | None = None) -> None: ...

class Enum(Node):
    name: str | None
    values: Any
    def __init__(self, name: str | None, values: Any, coord: Coord | None = None) -> None: ...

class Enumerator(Node):
    name: str
    value: Any
    def __init__(self, name: str, value: Any, coord: Coord | None = None) -> None: ...

class EnumeratorList(Node):
    enumerators: list[Any]
    def __init__(self, enumerators: list[Any], coord: Coord | None = None) -> None: ...

class ExprList(Node):
    exprs: list[Any]
    def __init__(self, exprs: list[Any], coord: Coord | None = None) -> None: ...

class FileAST(Node):
    ext: list[Any]
    def __init__(self, ext: list[Any], coord: Coord | None = None) -> None: ...

class For(Node):
    init: Any
    cond: Any
    next: Any
    stmt: Any
    def __init__(self, init: Any, cond: Any, next: Any, stmt: Any, coord: Coord | None = None) -> None: ...

class FuncCall(Node):
    name: Any
    args: Any
    def __init__(self, name: Any, args: Any, coord: Coord | None = None) -> None: ...

class FuncDecl(Node):
    args: Any
    type: Any
    def __init__(self, args: Any, type: Any, coord: Coord | None = None) -> None: ...

class FuncDef(Node):
    decl: Any
    param_decls: list[Any]
    body: Any
    def __init__(self, decl: Any, param_decls: list[Any], body: Any, coord: Coord | None = None) -> None: ...

class Goto(Node):
    name: str
    def __init__(self, name: str, coord: Coord | None = None) -> None: ...

class ID(Node):
    name: str
    def __init__(self, name: str, coord: Coord | None = None) -> None: ...

class IdentifierType(Node):
    names: list[Any]
    def __init__(self, names: list[Any], coord: Coord | None = None) -> None: ...

class If(Node):
    cond: Any
    iftrue: Any
    iffalse: Any
    def __init__(self, cond: Any, iftrue: Any, iffalse: Any, coord: Coord | None = None) -> None: ...

class InitList(Node):
    exprs: list[Any]
    def __init__(self, exprs: list[Any], coord: Coord | None = None) -> None: ...

class Label(Node):
    name: str
    stmt: Any
    def __init__(self, name: str, stmt: Any, coord: Coord | None = None) -> None: ...

class NamedInitializer(Node):
    name: list[Any]
    expr: Any
    def __init__(self, name: list[Any], expr: Any, coord: Coord | None = None) -> None: ...

class ParamList(Node):
    params: list[Any]
    def __init__(self, params: list[Any], coord: Coord | None = None) -> None: ...

class PtrDecl(Node):
    quals: list[Any]
    type: Any
    def __init__(self, quals: list[Any], type: Any, coord: Coord | None = None) -> None: ...

class Return(Node):
    expr: Any
    def __init__(self, expr: Any, coord: Coord | None = None) -> None: ...

class StaticAssert(Node):
    cond: Any
    message: Any
    def __init__(self, cond: Any, message: Any, coord: Coord | None = None) -> None: ...

class Struct(Node):
    name: str | None
    decls: list[Any]
    def __init__(self, name: str | None, decls: list[Any], coord: Coord | None = None) -> None: ...

class StructRef(Node):
    name: Any
    type: str
    field: Any
    def __init__(self, name: Any, type: str, field: Any, coord: Coord | None = None) -> None: ...

class Switch(Node):
    cond: Any
    stmt: Any
    def __init__(self, cond: Any, stmt: Any, coord: Coord | None = None) -> None: ...

class TernaryOp(Node):
    cond: Any
    iftrue: Any
    iffalse: Any
    def __init__(self, cond: Any, iftrue: Any, iffalse: Any, coord: Coord | None = None) -> None: ...

class TypeDecl(Node):
    declname: str | None
    quals: list[Any]
    align: list[Any]
    type: Any
    def __init__(
        self, declname: str | None, quals: list[Any], align: list[Any], type: Any, coord: Coord | None = None
    ) -> None: ...

class Typedef(Node):
    name: str | None
    quals: list[Any]
    storage: list[Any]
    type: Any
    def __init__(
        self, name: str | None, quals: list[Any], storage: list[Any], type: Any, coord: Coord | None = None
    ) -> None: ...

class Typename(Node):
    name: str | None
    quals: list[Any]
    align: list[Any]
    type: Any
    def __init__(
        self, name: str | None, quals: list[Any], align: list[Any], type: Any, coord: Coord | None = None
    ) -> None: ...

class UnaryOp(Node):
    op: str
    expr: Any
    def __init__(self, op: str, expr: Any, coord: Coord | None = None) -> None: ...

class Union(Node):
    name: str | None
    decls: list[Any]
    def __init__(self, name: str | None, decls: list[Any], coord: Coord | None = None) -> None: ...

class While(Node):
    cond: Any
    stmt: Any
    def __init__(self, cond: Any, stmt: Any, coord: Coord | None = None) -> None: ...

class Pragma(Node):
    string: str
    def __init__(self, string: str, coord: Coord | None = None) -> None: ...
