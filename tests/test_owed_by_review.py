"""What a review of this version found missing before it was released, held."""
import datetime
import types

import pytest

from owl22python import MethodPiece, Ontology, TemplatedClass, Unwritable, add_class, python22owl, read_class
from owl22python import source as text


def test_code_given_as_text_that_reads_what_nothing_brings_in_is_refused_by_name():
    made = TemplatedClass(class_name="C", methods=[{"name": "f", "func": "return datetime.date.today()"}])
    with pytest.raises(Unwritable, match="datetime"):
        made.to_class()
    assert made.to_class({"datetime": datetime})().f() == datetime.date.today()
    made.imports = ["import datetime"]
    assert made.to_class()().f() == datetime.date.today()


def test_a_name_a_method_makes_for_itself_is_not_missed():
    code = "import os\ntotal = 0\nfor each in [len(os.sep)]:\n    total += each\nreturn [one for one in (total, __name__)][0]"
    assert TemplatedClass(class_name="C", methods=[{"name": "f", "func": code}]).to_class()().f() == 1


NESTED = '''class Tool:
    """A tool."""

    arguments: dict = {
        "thought": {
            "type": str,
            "text": """kept
  as it is""",
        },
    }

    def f(self, given={
        "a": 1,
    }):
        return given
'''


def test_python_comes_back_equal_to_the_letter_however_often():
    once = TemplatedClass.from_python(NESTED).to_python()
    assert TemplatedClass.from_python(once).to_python() == once
    assert NESTED.split("def f")[0].rstrip() in once


def test_a_class_with_no_source_is_refused_as_such():
    lost = types.new_class("Lost")
    lost.__module__ = "no.such.module"
    for made in (int, lost):
        with pytest.raises(Unwritable, match=made.__name__):
            TemplatedClass.from_class(made)
    with pytest.raises(Unwritable):
        python22owl(int)


def test_a_class_an_ontology_does_not_state_is_not_made_up():
    ontology = Ontology()
    add_class(ontology, TemplatedClass(class_name="Owl"))
    assert read_class(ontology, "Owl").class_name == "Owl"
    with pytest.raises(ValueError, match="states no class Owk"):
        read_class(ontology, "Owk")


def test_spaces_on_an_empty_line_are_not_code():
    source = 'class C:\n    def f(self):\n        a = """x\n        \n"""\n            \n        return a\n'
    written = TemplatedClass.from_python(source).to_python()
    assert '"""x\n        \n"""\n\n        return a' in written
    assert TemplatedClass.from_python(written).to_python() == written


NESTED_DOCSTRINGS = {
    "a tab inside a line": 'class C:\n    class I:\n        """Says.\n\n        name\ttype\n        """\n        x = 1\n',
    "a line joined by a backslash": 'class C:\n    class I:\n        """One sentence \\\n        that goes on."""\n',
}


@pytest.mark.parametrize("source", NESTED_DOCSTRINGS.values(), ids=NESTED_DOCSTRINGS)
def test_a_nested_docstring_whose_spaces_move_with_its_margin_is_read(source):
    assert TemplatedClass.from_python(source, "C").to_python() == source


DEEP = {
    "300 elif": "class C:\n    def f(self, x):\n        if x == 0:\n            return 0\n" + "".join(
        f"        elif x == {each}:\n            return {each}\n" for each in range(1, 300)),
    "a sum of 1200 terms": "class C:\n    a = " + " + ".join(["1"] * 1200) + "\n",
    "600 chained calls": "class C:\n    a = x" + ".f()" * 600 + "\n",
    "a number of 5000 digits": "class C:\n    a = 0x" + "f" * 5000 + "\n",
}


@pytest.mark.parametrize("source", DEEP.values(), ids=DEEP)
def test_a_statement_however_deep_or_long_is_read(source):
    assert TemplatedClass.from_python(source, "C").render() == source.rstrip()


COMMENTS_BESIDE = {
    "after a semicolon": ("class C:\n    a = 1;  # why\n", "class C:\n    a = 1;  # why\n"),
    "after two statements": ("class C:\n    a = 1; b = 2;  # why\n", "class C:\n    a = 1\n    b = 2  # why\n"),
    "a field last": ("class C:\n    a = 1; b: int = 2  # why\n", "class C:\n    a = 1\n    # why\n    b: int = 2\n"),
    "a field on the class line": ("class C: b: int = 2  # why\n", "class C:\n    # why\n    b: int = 2\n"),
    "pass last": ("class C:\n    a = 1; pass  # why\n", "class C:\n    a = 1\n    pass  # why\n"),
    "a body on the def line": ("class C:\n    def f(self): x = 1; return x;  # why\n",
                               "class C:\n    def f(self):\n        x = 1; return x  # why\n"),
}


@pytest.mark.parametrize("source, written", COMMENTS_BESIDE.values(), ids=COMMENTS_BESIDE)
def test_the_comment_after_a_shared_line_stays_with_its_last_statement(source, written):
    assert TemplatedClass.from_python(source, "C").to_python() == written
    assert TemplatedClass.from_python(written, "C").to_python() == written


def test_what_is_read_wrongly_is_refused_at_the_line_where_it_differs(monkeypatch):
    source = "def f():\n    def g():\n        a = 1\n        b = 2\n        return a\n    return g\n"
    kept = text._moved_out
    for right, wrong, line in (("b = 2", "b = 3", 4), ("b = 2", "b = True", 4), ("b = 2\n", "\n", 4), ("a = 1", "c = 1", 3)):
        monkeypatch.setattr(text, "_moved_out", lambda *args: kept(*args).replace(right, wrong))
        with pytest.raises(Unwritable, match=f"on line {line} cannot be read as the source says it"):
            MethodPiece.from_python(source, "f")


def test_the_words_of_a_nested_docstring_are_still_held(monkeypatch):
    kept = text._moved_out
    monkeypatch.setattr(text, "_moved_out", lambda *args: kept(*args).replace("goes on", "ends"))
    with pytest.raises(Unwritable, match="on line 3"):
        TemplatedClass.from_python(NESTED_DOCSTRINGS["a line joined by a backslash"], "C")
