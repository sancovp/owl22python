"""One definition of a file read from its source: a function in no class, and either kind picked by its line."""
import ast

import pytest

from owl22python import MethodPiece, TemplatedClass, Unwritable
from owl22python import source as text

SOURCE = '''import functools
import os


def twice(value: int = 2) -> int:
    """Double it."""
    return value * 2


@functools.lru_cache(maxsize=None)
def twice(value):
    return value + value


if os.sep:
    def inside_if(a, /, b, *, c=1):
        return a, b, c

    class Held:
        """In an if."""

        def f(self):
            return "if"

try:
    async def inside_try():
        return 1

    class Held:
        def f(self):
            return "try"
except ImportError:
    pass

with open(os.devnull):
    def inside_with():
        text = """kept
  as it is"""
        return text

for one in range(1):
    def inside_for(): return 1

while False:
    def inside_while():
        # said above the return
        return None


class Outer:
    def method(self, x):
        def nested():
            return x
        return nested
'''

TREE = ast.parse(SOURCE)


def nodes(*kinds):
    return [node for node in ast.walk(TREE) if isinstance(node, kinds)]


def test_every_function_is_read_by_its_line_and_writes_the_same_tree():
    for node in nodes(ast.FunctionDef, ast.AsyncFunctionDef):
        piece = MethodPiece.from_python(SOURCE, node.name, line=node.lineno)
        assert ast.dump(ast.parse(piece.render()).body[0]) == ast.dump(node), node.name


def test_a_function_in_no_class_comes_back_without_self():
    assert MethodPiece.from_python(SOURCE, "twice").parameters == ["value: int = 2"]
    assert MethodPiece.from_python(SOURCE, "inside_with", line=36).parameters == []
    assert MethodPiece.from_python(SOURCE, "inside_with", line=36).function()() == "kept\n  as it is"


def test_the_line_is_the_def_keyword_s_not_the_decorator_s():
    assert MethodPiece.from_python(SOURCE, "twice", line=11).decorators == ["functools.lru_cache(maxsize=None)"]
    with pytest.raises(ValueError, match="no function twice on line 10"):
        MethodPiece.from_python(SOURCE, "twice", line=10)


def test_a_line_alone_picks_the_definition():
    assert MethodPiece.from_python(SOURCE, line=26).name == "inside_try"
    assert TemplatedClass.from_python(SOURCE, line=29).class_name == "Held"


def test_classes_of_one_name_are_told_apart_by_their_lines():
    said = [TemplatedClass.from_python(SOURCE, "Held", line=node.lineno).to_class()().f()
            for node in nodes(ast.ClassDef) if node.name == "Held"]
    assert said == ["if", "try"]


def test_without_a_line_only_the_file_s_top_is_read():
    assert TemplatedClass.from_python(SOURCE).class_name == "Outer"
    with pytest.raises(ValueError, match="no class Held"):
        TemplatedClass.from_python(SOURCE, "Held")
    with pytest.raises(ValueError, match="no function inside_if"):
        MethodPiece.from_python(SOURCE, "inside_if")


def test_what_does_not_match_is_refused():
    with pytest.raises(ValueError, match="^the source has no class Held on line 5$"):
        TemplatedClass.from_python(SOURCE, "Held", line=5)
    with pytest.raises(ValueError, match="^the source has no function once on line 5$"):
        MethodPiece.from_python(SOURCE, "once", line=5)
    with pytest.raises(ValueError, match="^the source has no function on line 19$"):
        MethodPiece.from_python(SOURCE, line=19)
    with pytest.raises(SyntaxError):
        MethodPiece.from_python("def (", "f")


def test_a_file_is_read_once_however_many_definitions_are_taken_from_it(monkeypatch):
    source = SOURCE + "\n# read by no other test\n"
    parse, whole = ast.parse, []

    def counted(text, *args, **kwargs):
        whole.append(text == source)
        return parse(text, *args, **kwargs)

    def split_again(*args, **kwargs):
        raise AssertionError("the file's lines were split again for one statement")

    monkeypatch.setattr(ast, "parse", counted)
    monkeypatch.setattr(ast, "get_source_segment", split_again)
    for node in parse(source).body * 3:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            kind = TemplatedClass if isinstance(node, ast.ClassDef) else MethodPiece
            kind.from_python(source, node.name, line=node.lineno)
    # once for the statements, once to find the lines that begin inside its strings
    assert sum(whole) <= 2


@pytest.mark.parametrize("ending", ["\n", "\r\n", "\r"])
def test_a_part_is_cut_from_its_file_as_python_cuts_it(ending):
    written = 'x = "é ü"; y = (x,\n     "日本")\n\x0c\ndef f(a="ñ", b=[1,\n  2]) -> "é": return a'.replace("\n", ending)
    for node in ast.walk(ast.parse(written)):
        if getattr(node, "end_lineno", None) is not None:
            assert text.segment(node, written) == ast.get_source_segment(written, node), ast.dump(node)


def test_a_miss_at_the_top_does_not_say_the_file_has_none():
    with pytest.raises(ValueError, match="^the source has no function inside_if at its top level$"):
        MethodPiece.from_python(SOURCE, "inside_if")
    with pytest.raises(ValueError, match="^the source has no class Held at its top level$"):
        TemplatedClass.from_python(SOURCE, "Held")


def unlined(node):
    """A statement as Python reads it, without what only layout decides: a docstring's margins, and `pass`."""
    for part in ast.walk(node):
        body = getattr(part, "body", None)
        if isinstance(body, list):
            if isinstance(part, (ast.ClassDef, ast.FunctionDef)) and ast.get_docstring(part, clean=False) is not None:
                body[0].value.value = "\n".join(line.strip() for line in body[0].value.value.split("\n")).strip()
            part.body = [one for one in body if not isinstance(one, ast.Pass)]
    return ast.dump(node)


SHARED_LINES = {
    "two statements": "class C:\n    a = 1; b = 2\n    def f(self): pass\n",
    "body on the class line": "class C: a = 1; b: int = 2\n",
    "two fields": "class C:\n    x: int = 1; y: int = 2\n",
    "one field on the class line": "class C: x: int = 1\n",
    "docstring then semicolon": 'class C:\n    """Said."""; a = 1\n',
    "docstring and body on the class line": 'class C: """Said."""; a = 1; b = 2\n',
    "a method beside its own statements": "class C:\n    y = 0\n    def f(self): x = 1; return x\n",
    "comment above and after": "# over C\nclass C: a = 1; b = 2  # after\n",
    "a statement that goes on after sharing": "class C:\n    a = 1; b = [\n        2]; c = '''x\n    y'''\n",
    "if with a shared line": "class C:\n    if 1: pass; a = 2\n",
    "method docstring then semicolon": 'class C:\n    def f(self):\n        """Said."""; x = 1\n        if x:\n'
                                       '            return 2\n        return 3\n',
    "wide letters before a semicolon": 'class C: a = "é日"; b = "ü"\n',
}


@pytest.mark.parametrize("source", SHARED_LINES.values(), ids=SHARED_LINES)
def test_statements_that_share_a_line_are_written_back_as_the_source_says_them(source):
    node = next(one for one in ast.parse(source).body if isinstance(one, ast.ClassDef))
    written = TemplatedClass.from_python(source, "C", line=node.lineno).to_python()
    back = next(one for one in ast.parse(written).body if isinstance(one, ast.ClassDef))
    back.bases = [base for base in back.bases if getattr(base, "id", "") != "TemplatedObject"]
    assert unlined(back) == unlined(node), written
    assert written.count("#") == source.count("#"), written


def test_a_function_s_shared_lines_are_read_once():
    for source in ("def f(): x = 1; return x\n", "def f():\n    a = 1; b = 2\n    return a\n",
                   'def f():\n    """Said."""; x = 1\n    for one in (x,):\n        x += one\n    return x\n'):
        piece = MethodPiece.from_python(source, "f", line=1)
        assert unlined(ast.parse(piece.render()).body[0]) == unlined(ast.parse(source).body[0])


def test_a_statement_that_would_be_read_wrongly_is_refused(monkeypatch):
    monkeypatch.setattr(text, "_moved_out", lambda *args: "something_else = 1")
    with pytest.raises(Unwritable, match="line 2"):
        TemplatedClass.from_python("class C:\n    a = 1\n", "C", line=1)
    with pytest.raises(Unwritable, match="line 2"):
        MethodPiece.from_python("def f():\n    return 1\n", "f", line=1)
