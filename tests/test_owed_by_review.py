"""What a review of this version found missing before it was released, held."""
import datetime
import types

import pytest

from owl22python import Ontology, TemplatedClass, Unwritable, add_class, python22owl, read_class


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
