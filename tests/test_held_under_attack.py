"""What a hostile reader broke once, held since: wrong source, shared copies, stale runs, values lost in OWL."""
import copy
import datetime
import importlib
import sys
from typing import Dict, List, Optional, Set

import pytest
from pydantic import BaseModel

from owl22python import (
    FieldPiece, Ontology, TemplateAttributeMixin, TemplatedClass, TemplatedObject, TemplateMethodMixin, add_class,
    add_object, build_classes, read_class, read_object)


class Plain(TemplateAttributeMixin, TemplateMethodMixin):
    pass


class PydanticFirst(BaseModel, TemplateAttributeMixin, TemplateMethodMixin):
    pass


KINDS = [Plain, PydanticFirst, TemplatedObject]


def load(tmp_path, monkeypatch, name, text):
    monkeypatch.syspath_prepend(str(tmp_path))
    (tmp_path / f"{name}.py").write_text(text)
    importlib.invalidate_caches()
    return importlib.import_module(name)


def test_a_function_whose_file_changed_is_not_written_as_what_it_is_not(tmp_path, monkeypatch):
    module = load(tmp_path, monkeypatch, "changed_under", "def f(self):\n    return 1\n")
    (tmp_path / "changed_under.py").write_text("def f(self):\n    return 2\n")
    definition = TemplatedClass(class_name="C", methods=[{"name": "f", "func": module.f}])
    with pytest.raises(ValueError, match="f.*changed"):
        definition.to_python()


def test_a_private_name_inside_a_class_is_still_its_own_source(tmp_path, monkeypatch):
    module = load(tmp_path, monkeypatch, "mangled", "class A:\n    def f(self):\n        return self.__x\n")
    assert TemplatedClass(class_name="A", methods=[{"name": "f", "func": module.A.f}]).pieces[0].code == \
        "return self.__x"


def test_only_names_from_outside_are_asked_for(tmp_path, monkeypatch):
    module = load(tmp_path, monkeypatch, "locals_only",
                  "data = 1\nkept = 2\n\n\ndef g(self, json=0):\n    data = 5\n    return data + json\n\n\n"
                  "def h(self):\n    return kept\n")
    written = TemplatedClass(class_name="C", methods=[{"name": "g", "func": module.g}]).to_python()
    assert "import json" not in written
    with pytest.raises(ValueError, match="kept"):
        TemplatedClass(class_name="C", methods=[{"name": "h", "func": module.h}]).to_python()


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("how", [copy.copy, copy.deepcopy])
def test_a_copy_is_its_own_object(kind, how):
    first = kind()
    first.add_attribute("count", 0)
    first.add_method_from_dict({"name": "up", "func": "self.__dict__['count'] += 1; return self.count"})
    second = how(first)
    first.add_attribute("late", "return 100", computed=True)
    assert second.up() == 1 and first.count == 0
    assert not hasattr(second, "late") and "late" not in second.get_all_attributes()


def test_a_deep_copy_shares_no_value():
    first = TemplatedObject()
    first.add_attribute("perches", ["oak"])
    second = copy.deepcopy(first)
    second.perches.append("barn")
    assert first.perches == ["oak"] and first.get_all_attributes()["perches"].value == ["oak"]
    assert second.get_all_attributes()["perches"].value == ["oak", "barn"]


@pytest.mark.parametrize("kind", KINDS)
def test_editing_a_piece_changes_what_runs(kind):
    made = kind()
    made.add_method_from_dict({"name": "m", "func": "return 1"})
    made.add_method("given", lambda self: 1)
    made.add_attribute("dbl", "return 1", computed=True)
    assert (made.m(), made.given(), made.dbl) == (1, 1, 1)
    for piece in made.template_stack().pieces:
        piece.code = "return 2"
    assert (made.m(), made.given(), made.dbl) == (2, 2, 2)


def test_an_added_method_stands_before_the_class_s_own_on_its_object_alone():
    class Dog(Plain):
        def bark(self):
            return "woof"

    loud, other = Dog(), Dog()
    loud.add_method_from_dict({"name": "bark", "func": "return 'WOOF'"})
    assert (loud.bark(), other.bark()) == ("WOOF", "woof")


def test_a_dictionary_is_a_value_unless_it_says_only_what_an_attribute_is():
    held = TemplatedClass(class_name="C", attributes={"settings": {"required": True, "port": 80}}).to_class()()
    assert held.settings == {"required": True, "port": 80}


def test_a_definition_keeps_its_own_values():
    given = [1]
    definition = TemplatedClass(class_name="C", attributes={"z": {"value": given}})
    given.append(2)
    assert "z: list = [1]\n" in definition.to_python()


def test_a_definition_with_a_required_field_can_be_asked():
    definition = TemplatedClass(class_name="R", attributes={"r": {"required": True, "type": "int"}, "d": {"value": 3}})
    assert definition.d == 3 and not hasattr(definition, "r")


def test_a_method_added_again_is_one_step():
    made = Plain()
    for code in ("return 'a'", "return 'b'"):
        made.add_method_from_dict({"name": "m", "func": code, "add_to_sequence": True})
    assert made.execute_template_sequence() == "b"


def test_a_step_that_gives_no_text_is_named():
    made = Plain()
    made.add_method_from_dict({"name": "count", "func": "return 0", "add_to_sequence": True})
    with pytest.raises(TypeError, match="count"):
        made.execute_template_sequence()


@pytest.mark.parametrize("name", ["a-b", "class", ""])
def test_a_name_python_cannot_hold_is_refused_at_once(name):
    with pytest.raises(ValueError):
        TemplatedClass(class_name=name)
    with pytest.raises(ValueError):
        FieldPiece(name=name)


# ── objects and OWL ─────────────────────────────────────────────────────────

class Nest(BaseModel):
    eggs: int


class Bird(BaseModel):
    nests: List[Nest] = []
    born: Optional[datetime.date] = None
    rings: Set[int] = set()
    seen: Dict[str, List[int]] = {}
    mood: Optional[str] = "calm"


def test_an_object_comes_back_as_it_was():
    stated = Ontology()
    was = Bird(nests=[Nest(eggs=1)], born=datetime.date(2026, 12, 13), rings={1, 2}, seen={"a": [1]}, mood=None)
    add_object(stated, "i", was)
    assert read_object(Ontology.from_xml(stated.to_xml()), "i", {"Bird": Bird}) == was


def test_an_ontology_keeps_its_imports_its_version_and_its_languages():
    text = """<Ontology xmlns="http://www.w3.org/2002/07/owl#" ontologyIRI="http://ex.org/o" versionIRI="http://ex.org/o/1">
      <Import>http://ex.org/other</Import>
      <AnnotationAssertion><AnnotationProperty abbreviatedIRI="rdfs:label"/><IRI>#Owl</IRI>
        <Literal xml:lang="fr">hibou</Literal></AnnotationAssertion></Ontology>"""
    written = Ontology.from_xml(text).to_xml()
    assert "<Import>http://ex.org/other</Import>" in written and 'versionIRI="http://ex.org/o/1"' in written
    assert '<Literal xml:lang="fr">hibou</Literal>' in written
    assert Ontology.from_xml(written).to_xml() == written


def test_the_fields_a_plain_ontology_says_in_other_ways():
    text = """<Ontology xmlns="http://www.w3.org/2002/07/owl#" ontologyIRI="http://ex.org/o">
      <Class IRI="#Owl"/><Class IRI="#Bat"/>
      <DataPropertyDomain><DataProperty IRI="#wings"/><ObjectUnionOf><Class IRI="#Owl"/><Class IRI="#Bat"/></ObjectUnionOf>
      </DataPropertyDomain>
      <DataPropertyRange><DataProperty IRI="#wings"/><Datatype abbreviatedIRI="xsd:integer"/></DataPropertyRange>
      <SubClassOf><Class IRI="#Owl"/><DataHasValue><DataProperty IRI="#active"/><Literal>night</Literal></DataHasValue>
      </SubClassOf>
      <SubClassOf><Class IRI="#Owl"/><DataMinCardinality cardinality="1"><DataProperty IRI="#perch"/>
        <Datatype abbreviatedIRI="xsd:string"/></DataMinCardinality></SubClassOf></Ontology>"""
    classes = build_classes(Ontology.from_xml(text))
    assert classes["Bat"](wings=2).wings == 2
    owl = classes["Owl"](wings=2, perch=["oak"])
    assert owl.active == "night"
    with pytest.raises(ValueError):
        classes["Owl"](wings=2)


def test_a_smaller_class_leaves_nothing_of_the_larger_one():
    larger = TemplatedClass(class_name="Owl", attributes={"x": {"value": 1}, "y": {"value": 2}})
    smaller = TemplatedClass(class_name="Owl", attributes={"x": {"value": 1}})
    stated, fresh = Ontology(), Ontology()
    add_class(stated, larger), add_class(stated, smaller), add_class(fresh, smaller)
    assert set(stated.axioms()) == set(fresh.axioms())
    assert read_class(stated, "Owl").to_dict() == smaller.to_dict()
