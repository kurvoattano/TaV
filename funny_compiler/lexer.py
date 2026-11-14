from dataclasses import dataclass
from .source import FunnyError, Position


@dataclass(frozen=True)
class Token:
    kind: str
    value: str
    position: Position


class Lexer:
    multi_symbols = ("==", "!=", "<=", ">=", "->", "=>")
    single_symbols = set("(){}[],:;=+-*/<>|")

    def __init__(self, text):
        self.text = text
        self.index = 0
        self.line = 1
        self.column = 1
        self.tokens = []

    def position(self):
        return Position(self.index, self.line, self.column)

    def advance(self):
        char = self.text[self.index]
        self.index += 1
        if char == "\n":
            self.line += 1
            self.column = 1
        else:
            self.column += 1
        return char

    def skip_space(self):
        while self.index < len(self.text):
            char = self.text[self.index]
            if char.isspace():
                self.advance()
                continue
            if self.text.startswith("//", self.index):
                while self.index < len(self.text) and self.text[self.index] not in "\r\n":
                    self.advance()
                continue
            break

    def tokenize(self):
        while self.index < len(self.text):
            self.skip_space()
            if self.index >= len(self.text):
                break
            position = self.position()
            char = self.text[self.index]
            if char.isdigit():
                start = self.index
                while self.index < len(self.text) and self.text[self.index].isdigit():
                    self.advance()
                self.tokens.append(Token("INT", self.text[start:self.index], position))
                continue
            if char.isalpha() and char.isascii():
                start = self.index
                while self.index < len(self.text):
                    current = self.text[self.index]
                    if current.isascii() and current.isalnum():
                        self.advance()
                    else:
                        break
                self.tokens.append(Token("IDENT", self.text[start:self.index], position))
                continue
            matched = None
            for symbol in self.multi_symbols:
                if self.text.startswith(symbol, self.index):
                    matched = symbol
                    break
            if matched is not None:
                for _ in matched:
                    self.advance()
                self.tokens.append(Token(matched, matched, position))
                continue
            if char == "→":
                self.advance()
                self.tokens.append(Token("->", "->", position))
                continue
            if char in self.single_symbols:
                self.advance()
                self.tokens.append(Token(char, char, position))
                continue
            raise FunnyError(f"недопустимый символ {char!r}", position)
        self.tokens.append(Token("EOF", "", self.position()))
        return self.tokens
