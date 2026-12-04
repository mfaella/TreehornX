class Coord:
    file: str
    line: int
    column: int | None
    def __init__(self, file: str, line: int, column: int | None = None) -> None: ...

class ParseError(Exception): ...
