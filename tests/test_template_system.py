"""The template system: each object's own memory, errors that stop, classes that write themselves out."""
import ast

import pytest
from pydantic import BaseModel
from pydantic_stack_core import MetaStack, RenderablePiece

from owl22python import TemplateAttributeMixin, TemplatedClass, TemplateMethodMixin


class Plain(TemplateAttributeMixin, TemplateMethodMixin):
    """A templated object that is not a pydantic model."""


class Model(BaseModel, TemplateAttributeMixin, TemplateMethodMixin):
    """A templated object that is a pydantic model."""


@pytest.fixture(params=[Plain, Model])
def kind(request):
    return request.param


def owl_definition():
    return TemplatedClass.from_dict({
        "class_name": "Owl",
        "class_description": "A bird of prey.",
        "attributes": {
            "sound": {"value": "hooo", "type": "str", "description": "What it says"},
            "perches": {"value": ["old oak"], "type": "List[str]"},
            "loud": {"computed": True, "type": "str", "code": "return self.sound.upper()"},
        },
        "methods": [
            {"name": "hoot", "parameters": ["self", "times: int = 1"], "return_type": "str",
             "description": "Say the sound.", "func": "return ' '.join([self.sound] * times)"},
            {"name": "perch", "func": "return f'on the {self.perches[0]}'"},
        ],
        "template_sequence": ["hoot", "perch"],
    })


# ── each object its own memory ──────────────────────────────────────────────

def test_a_method_belongs_to_the_object_it_was_added_to(kind):
    owl, dog = kind(), kind()
    owl.add_method("hoot", lambda self: "hooo", add_to_sequence=True)
    assert "hoot" not in dog.get_all_methods()
    assert dog.get_template_sequence() == []
    assert not hasattr(dog, "hoot")


def test_an_attribute_belongs_to_the_object_it_was_added_to(kind):
    owl, dog = kind(), kind()
    owl.add_attribute("wings", 2)
    assert "wings" not in dog.get_all_attributes()
    assert not hasattr(dog, "wings")


def test_a_computed_attribute_is_computed_on_its_object_alone(kind):
    owl, dog = kind(), kind()
    owl.add_attribute("says", lambda self: "hooo", computed=True)
    dog.add_attribute("says", lambda self: "woof", computed=True)
    assert (owl.says, dog.says) == ("hooo", "woof")
    assert not hasattr(kind(), "says")


def test_format_logic_belongs_to_its_object(kind):
    owl, dog = kind(), kind()
    owl.set_format_logic("world", "x")
    assert dog.get_format_logic("world") == ""


def test_a_sequence_runs_each_step_once(kind):
    owl = kind()
    ran = []
    owl.add_method("hoot", lambda self: ran.append(1) or "hooo", add_to_sequence=True)
    assert owl.execute_template_sequence() == "hooo"
    assert ran == [1]


# ── a broken step is an error ───────────────────────────────────────────────

def test_a_broken_step_stops_the_sequence(kind):
    owl = kind()
    owl.add_method_from_dict({"name": "hoot", "func": "raise KeyError('no voice')", "add_to_sequence": True})
    with pytest.raises(KeyError, match="no voice"):
        owl.execute_template_sequence()


def test_a_sequence_naming_a_missing_method_is_refused(kind):
    with pytest.raises(ValueError, match="fly"):
        kind().set_template_sequence(["fly"])


# ── a method keeps its own code ─────────────────────────────────────────────

def test_a_method_given_as_code_keeps_its_code(kind):
    owl = kind()
    owl.add_method_from_dict({"name": "hoot", "func": "return 'hooo'"})
    assert owl.get_all_methods()["hoot"].code == "return 'hooo'"


def test_a_method_given_as_a_function_knows_its_code(kind):
    owl = kind()

    def hoot(self, times=1):
        # said once for each time
        return "hooo" * times

    owl.add_method("hoot", hoot)
    piece = owl.get_all_methods()["hoot"]
    assert piece.parameters == ["self", "times=1"]
    assert "# said once for each time" in piece.code and "return \"hooo\" * times" in piece.code


def test_code_holding_a_text_of_several_lines_keeps_that_text(kind):
    owl = kind()
    owl.add_method_from_dict({"name": "poem", "func": 'return """owl\nin the oak"""'})
    assert owl.get_method("poem")() == "owl\nin the oak"


def test_a_method_that_cannot_be_written_out_says_why(kind):
    secret = "hooo"
    owl = kind()
    owl.add_method("hoot", lambda self: secret)
    assert owl.get_method("hoot")() == "hooo"
    with pytest.raises(ValueError, match="secret"):
        owl.get_all_methods()["hoot"].render()


# ── TemplatedClass is made of pydantic stack core pieces ────────────────────

def test_the_definition_is_a_stack_of_pieces():
    owl = owl_definition()
    assert isinstance(owl, MetaStack) and isinstance(owl, RenderablePiece)
    assert [p.name for p in owl.pieces] == ["sound", "perches", "loud", "hoot", "perch"]
    assert all(isinstance(p, RenderablePiece) for p in owl.pieces)


def test_the_definition_writes_python_that_parses_and_runs():
    source = owl_definition().to_python()
    ast.parse(source)
    space = {}
    exec(source, space)
    owl = space["Owl"]()
    assert isinstance(owl, BaseModel)
    assert owl.hoot(times=2) == "hooo hooo"
    assert owl.loud == "HOOO"
    assert owl.execute_template_sequence() == "hooo\n\non the old oak"


def test_the_class_is_controlled_through_its_definition():
    definition = owl_definition()
    before = definition.to_class()
    definition.add_method_from_dict({"name": "hoot", "func": "return 'who?'"})
    definition.add_attribute("sound", "who")
    after = definition.to_class()
    assert before().hoot() == "hooo"
    assert after().hoot() == "who?" and after().sound == "who"


def test_pydantic_is_controlled_through_its_definition():
    definition = TemplatedClass(class_name="Owl")
    definition.add_attribute_from_dict({"name": "age", "type": "int", "required": True, "options": {"ge": "0"}})
    Owl = definition.to_class()
    assert Owl(age=3).age == 3
    with pytest.raises(ValueError):
        Owl(age=-1)
    with pytest.raises(ValueError):
        Owl()


def test_each_built_object_has_its_own_defaults():
    Owl = owl_definition().to_class()
    a, b = Owl(), Owl()
    a.perches.append("barn")
    assert b.perches == ["old oak"]


def test_data_out_and_back_gives_the_same_class():
    definition = owl_definition()
    again = TemplatedClass.from_dict(definition.to_dict())
    assert again.to_dict() == definition.to_dict()
    assert again.to_python() == definition.to_python()


def test_python_out_and_back_gives_the_same_class():
    definition = owl_definition()
    again = TemplatedClass.from_python(definition.to_python())
    assert again.to_python() == definition.to_python()


def test_a_class_written_by_hand_becomes_a_definition():
    from owl22python import pieces
    definition = TemplatedClass.from_class(pieces.MethodPiece)
    built = definition.to_class()
    made = built(name="hoot", parameters=["self"], code="return 1")
    assert made.render() == pieces.MethodPiece(name="hoot", parameters=["self"], code="return 1").render()


def test_a_name_the_definition_itself_uses_can_be_defined():
    definition = TemplatedClass(class_name="Page")
    definition.add_method_from_dict({"name": "render", "func": "return 'a page'"})
    definition.add_attribute("pieces", 3)
    assert "class Page" in definition.render()
    page = definition.to_class()()
    assert page.render() == "a page" and page.pieces == 3


def test_a_copy_has_its_own_memory():
    first = owl_definition()
    second = first.model_copy()
    second.add_method_from_dict({"name": "glide", "func": "return 'silent'"})
    assert "glide" not in first.get_all_methods()


def test_an_unknown_step_in_a_built_class_is_refused():
    definition = TemplatedClass(class_name="Owl", template_sequence=["fly"])
    with pytest.raises(ValueError, match="fly"):
        definition.to_class()


def test_a_value_with_no_written_form_says_so():
    definition = TemplatedClass(class_name="Owl")
    definition.add_attribute("thing", object())
    with pytest.raises(ValueError, match="thing"):
        definition.to_python()


# ── any class can be held ───────────────────────────────────────────────────

HAND_WRITTEN = '''
from . import elsewhere


@elsewhere.mark
class Nest(elsewhere.Base, metaclass=elsewhere.Meta):
    """
    Where:
        an owl sleeps
    """

    __slots__ = ("_size",)
    KINDS = {
        "oak": """old
tree""",
    }
    words: str = ("a "
                  "nest")

    @property
    def size(self) -> int:
        return self._size

    @size.setter
    def size(self, value: int) -> None:
        # never below zero
        self._size = max(0, value)

    @staticmethod
    def empty() -> bool:
        return True

    @classmethod
    def made(cls, *sticks: str, warm: bool = False, **rest: int) -> "Nest":
        return cls()

    async def wait(self, first, /, second=1, *, third): return first; second
'''


def test_what_python_can_say_a_definition_can_hold():
    definition = TemplatedClass.from_python(HAND_WRITTEN)
    written = definition.to_python()
    assert TemplatedClass.from_python(written).to_python() == written
    assert TemplatedClass.from_dict(definition.to_dict()).to_python() == written
    for kept in ("from . import elsewhere", "@elsewhere.mark", "metaclass=elsewhere.Meta", "@size.setter",
                 "# never below zero", "def empty() -> bool", '"""old\ntree"""',
                 "async def wait(self, first, /, second=1, *, third)", "*sticks: str, warm: bool = False"):
        assert kept in written
    import inspect
    node = next(part for part in ast.parse(written).body if isinstance(part, ast.ClassDef))
    assert inspect.cleandoc(ast.get_docstring(node, clean=False)) == "Where:\n    an owl sleeps"


def test_the_template_system_holds_itself():
    """TemplatedClass takes its own class apart, builds it, and what it built does the same again."""
    written = TemplatedClass.from_class(TemplatedClass).to_python()
    second = TemplatedClass.from_class(TemplatedClass).to_class()
    third = second.from_class(TemplatedClass).to_class()
    assert second is not TemplatedClass and third is not second
    assert second.from_class(TemplatedClass).to_python() == written
    assert third.from_class(second).to_python() == written
    owl = third(class_name="Owl", methods=[{"name": "hoot", "func": "return 'hooo'"}], template_sequence=["hoot"])
    assert owl.to_class()().render() == "hooo"


def test_a_definition_answers_for_an_object_of_its_class():
    owl = owl_definition()
    assert owl.loud == "HOOO" and owl.hoot() == "hooo"
    owl.update_attribute("sound", "who")
    assert owl.loud == "WHO"
    with pytest.raises(AttributeError):
        owl.swim
