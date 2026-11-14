from dataclasses import dataclass


@dataclass(frozen=True)
class Position:
    offset: int
    line: int
    column: int


class FunnyError(Exception):
    def __init__(self, message, position=None, path=None):
        super().__init__(message)
        self.message = message
        self.position = position
        self.path = path

    def format(self):
        location = self.path or "<input>"
        if self.position is not None:
            location = f"{location}:{self.position.line}:{self.position.column}"
        return f"{location}: error: {self.message}"
