from .c_ast import FileAST
from .plyparser import ParseError as ParseError

class CParser:
    def __init__(
        self,
        lex_optimize: bool = True,
        lexer: type = ...,
        lextab: str = "pycparser.lextab",
        yacc_optimize: bool = True,
        yacctab: str = "pycparser.yacctab",
        yacc_debug: bool = False,
        taboutputdir: str = "",
    ) -> None: ...
    def parse(self, text: str, filename: str = "", debug: bool = False) -> FileAST: ...
