from . import c_ast as c_ast
from . import c_parser as c_parser
from .c_ast import FileAST
from .c_parser import CParser as CParser

def preprocess_file(filename: str, cpp_path: str = "cpp", cpp_args: str | list[str] = "") -> str: ...
def parse_file(
    filename: str,
    use_cpp: bool = False,
    cpp_path: str = "cpp",
    cpp_args: str | list[str] = "",
    parser: CParser | None = None,
    encoding: str | None = None,
) -> FileAST: ...
