"""Reads a JMESPath query with the parser of the AWS CLI and finds the place of every name in it."""

import warnings
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from jmespath.exceptions import (
    EmptyExpressionError,
    IncompleteExpressionError,
    LexerError,
    ParseError,
)
from jmespath.lexer import Lexer
from jmespath.parser import Parser

if TYPE_CHECKING:
    from collections.abc import Iterator

MAX_DEPTH = 250
"""How deep the parts of a query may be nested."""

HOLE = "\ufffc"
"""Stands in a text where the shell puts in something that is not known, such as a variable."""


@dataclass(frozen=True, slots=True)
class Node:
    """One part of a query.

    ``kind`` and ``children`` are those of jmespath.py: ``field``, ``subexpression``, ``projection``
    and so on. The one change: a ``slice`` has no children, its three
    numbers are its ``value``.
    """

    kind: str
    at: int
    """Where its own name or literal begins. For a part without one: where the last name or literal
    in it begins, or else the last one before it, or 0."""
    value: object = None
    """The name, the literal's value, the comparator (``eq``, ``lt``, ...) or the index."""
    children: tuple["Node", ...] = ()
    source: str = ""
    """The name or literal as it is written, with its quotes."""


class QueryError(Exception):
    """The text is not a JMESPath expression, or it is nested too deeply."""

    def __init__(self, message: str, at: int, code: str = "syntax") -> None:
        """Keep what is wrong, where (counted from 0) and the code of the finding."""
        super().__init__(message)
        self.message = message
        self.at = at
        self.code = code


def parse(query: str) -> Node:
    """Return the query as a tree. Raise ``QueryError`` exactly when jmespath.py refuses it.

    A query that is nested deeper than ``MAX_DEPTH`` is refused with the code ``too-complex``.
    """
    with warnings.catch_warnings():
        # jmespath.py warns about literals written the old way, such as `abc`.
        warnings.simplefilter("ignore")
        try:
            tokens = list(Lexer().tokenize(query))
            _limit_nesting(tokens)
            tree = Parser().parse(query).parsed
        except RecursionError:
            raise _too_deep() from None
        except (ParseError, EmptyExpressionError) as error:
            raise _syntax_error(query, error) from None
        except ValueError:
            # Python refuses to read a number with thousands of digits.
            raise QueryError("a number is too long", 0) from None
    _limit_depth(tree, "children")
    return _Builder(query, tokens).node(tree)


def has_open_hole(query: str) -> bool:
    """Whether what fills a ``HOLE`` can change more than one text or literal.

    Between single quotes it can't. In backticks it can when the literal is no JSON without it.
    """
    at = 0
    while at < len(query):
        end = at + 1
        if query[at] in "'`\"":
            end = _end(query, at)
        written = query[at:end]
        at = end
        if HOLE in written and not written.startswith("'"):
            if not written.startswith("`"):
                return True
            try:
                parse(written)
            except QueryError:
                return True
    return False


def _too_deep() -> QueryError:
    return QueryError(f"nested deeper than {MAX_DEPTH} levels", 0, "too-complex")


def _inside(value: Any, key: str | None) -> list[Any]:  # noqa: ANN401 - any JSON value
    """Return the parts one level down: of a tree by ``key``, of a JSON value without it."""
    if key is not None:
        # The three numbers of a slice stand where other parts have their children.
        return [] if value["type"] == "slice" else list(value["children"])
    if isinstance(value, dict):
        return list(value.values())
    return value if isinstance(value, list) else []


def _limit_depth(value: Any, key: str | None = None) -> None:  # noqa: ANN401 - any JSON value
    """Refuse what would be too deep for the functions that follow, which call themselves."""
    level = [value]
    for _ in range(MAX_DEPTH + 1):
        level = [below for one in level for below in _inside(one, key)]
        if not level:
            return
    raise _too_deep()


def _limit_nesting(tokens: Sequence[Mapping[str, Any]]) -> None:
    """Count brackets, and the depth of literals, before anything calls itself."""
    depth = 0
    for token in tokens:
        if token["type"] in ("lbracket", "filter", "lparen", "lbrace"):
            depth += 1
        elif token["type"] in ("rbracket", "rparen", "rbrace"):
            depth -= 1
        elif token["type"] == "literal":
            _limit_depth(token["value"])
        if depth > MAX_DEPTH:
            raise _too_deep()


def _end(query: str, start: int) -> int:
    """Return the place after the quoted text that begins at ``start``."""
    at = start + 1
    while at < len(query) and query[at] != query[start]:
        at += 2 if query[at] == "\\" else 1
    return at + 1


def _syntax_error(query: str, error: ParseError | EmptyExpressionError) -> QueryError:
    """Say in our words why jmespath.py refuses the query."""
    if isinstance(error, EmptyExpressionError):
        return QueryError("the query is empty", 0)
    if isinstance(error, LexerError):
        return QueryError(_lexer_message(str(error.lexer_value), error.message), error.lex_position)
    if isinstance(error, IncompleteExpressionError) or error.token_type == "EOF":  # noqa: S105
        return QueryError("the query ends too early", len(query))
    at = error.lex_position
    if query[at : at + 1] in ("'", '"', "`"):
        written = query[at : _end(query, at)]
    else:
        written = f"'{error.token_value}'"
    return QueryError(f"{written} does not fit here", at)


def _lexer_message(value: str, message: str) -> str:
    if message.startswith("Unclosed"):
        return f"{value[0]} is opened here and not closed"
    if value.startswith(('"', "`")):
        return f"the text in {value[0]} is not valid JSON"
    said = {"=": "a comparison is written ==", "-": "a name with - in it needs double quotes"}
    return said.get(value, f"{value} has no meaning here")


class _Builder:
    """Walks the tree of jmespath.py and the names in the text together."""

    def __init__(self, query: str, tokens: Sequence[Mapping[str, Any]]) -> None:
        self.query = query
        kinds = ("unquoted_identifier", "quoted_identifier", "literal")
        self.names: Iterator[int] = iter([t["start"] for t in tokens if t["type"] in kinds])
        self.last = 0

    def node(self, tree: Mapping[str, Any]) -> Node:
        kind = tree["type"]
        if kind == "slice":
            return Node(kind, self.last, tuple(tree["children"]))
        at, source = None, ""
        if kind in ("field", "literal", "key_val_pair", "function_expression"):
            at = self.last = next(self.names)
            source = self._source(at)
        parts = tree["children"]
        if kind == "filter_projection":
            # Written left, condition, right.
            parts = [parts[0], parts[2], parts[1]]
        children = [self.node(part) for part in parts]
        if kind == "filter_projection":
            children = [children[0], children[2], children[1]]
        at = self.last if at is None else at
        return Node(kind, at, tree.get("value"), tuple(children), source)

    def _source(self, start: int) -> str:
        if self.query[start] in "'\"`":
            return self.query[start : _end(self.query, start)]
        end = start + 1
        while end < len(self.query) and self.query[end] in Lexer.VALID_IDENTIFIER:
            end += 1
        return self.query[start:end]
