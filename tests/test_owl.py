"""OWL carries a class whole: its fields, methods, code, bases and sequence, into Python and back."""
import pytest

from owl22python import (
    EXAMPLE_OWL2_XML, Ontology, RenderablePiece, TemplatedClass, TemplatedObject, add_object, build_classes,
    owl22python, python22owl, read_object)

BIRDS = """<?xml version="1.0"?>
<Ontology xmlns="http://www.w3.org/2002/07/owl#" ontologyIRI="http://example.org/birds">
  <Prefix name="t" IRI="urn:owl22python:templated#"/>
  <Declaration><Class IRI="#Owl"/></Declaration>
  <Declaration><Class IRI="#Bird"/></Declaration>
  <SubClassOf><Class IRI="#Owl"/><Class IRI="#Bird"/></SubClassOf>
  <SubClassOf><Class IRI="#Bird"/>
    <DataExactCardinality cardinality="1"><DataProperty IRI="#name"/><Datatype abbreviatedIRI="xsd:string"/></DataExactCardinality>
  </SubClassOf>

  <ObjectPropertyAssertion><ObjectProperty abbreviatedIRI="t:pieces"/>
    <NamedIndividual IRI="#Owl"/><NamedIndividual IRI="#Owl.hoot"/></ObjectPropertyAssertion>
  <ClassAssertion><Class abbreviatedIRI="t:MethodPiece"/><NamedIndividual IRI="#Owl.hoot"/></ClassAssertion>
  <DataPropertyAssertion><DataProperty abbreviatedIRI="t:code"/><NamedIndividual IRI="#Owl.hoot"/>
    <Literal>
        if times &lt; 1:
            return ""
        return f"{self.name}: " + "hooo" * times
    </Literal></DataPropertyAssertion>
  <DataPropertyAssertion><DataProperty abbreviatedIRI="t:parameters"/><NamedIndividual IRI="#Owl.hoot"/>
    <Literal>self</Literal></DataPropertyAssertion>
  <DataPropertyAssertion><DataProperty abbreviatedIRI="t:parameters"/><NamedIndividual IRI="#Owl.hoot"/>
    <Literal>times: int = 1</Literal></DataPropertyAssertion>
  <DataPropertyAssertion><DataProperty abbreviatedIRI="t:template_sequence"/><NamedIndividual IRI="#Owl"/>
    <Literal>hoot</Literal></DataPropertyAssertion>
</Ontology>
"""


def test_the_fields_of_a_plain_ontology_are_the_fields_of_the_class():
    found = owl22python(EXAMPLE_OWL2_XML)
    Owl = found["ModelClass"]
    assert found["spec"] == {"class_name": "Owl", "iri": "http://example.org/birds", "fields": {
        "species": (str, "xsd:string"), "wingspan_cm": (float, "xsd:decimal"), "nocturnal": (bool, "xsd:boolean")}}
    assert issubclass(Owl, RenderablePiece)
    owl = Owl(species="Great Horned Owl", wingspan_cm=120.0, nocturnal=True)
    with pytest.raises(ValueError):
        Owl(species="Barn Owl")
    text = owl.render()
    assert '<http' not in text and '"120.0"^^xsd:decimal' in text and '"true"^^xsd:boolean' in text


def test_methods_code_bases_and_sequence_come_from_the_ontology():
    classes = owl22python(BIRDS)["classes"]
    assert issubclass(classes["Owl"], classes["Bird"])
    owl = classes["Owl"](name="Strix")
    assert owl.hoot(times=2) == "Strix: hooohooo" and owl.hoot(0) == ""
    assert owl.render() == "Strix: hooo"


def test_changing_the_ontology_changes_what_the_class_does():
    quiet = BIRDS.replace('"hooo" * times', '"..." * times')
    assert owl22python(quiet)["ModelClass"](name="Strix").hoot() == "Strix: ..."


def definition():
    return TemplatedClass.from_dict({
        "class_name": "Dog", "class_description": "Man's best friend.\n\n    Not an owl.",
        "keywords": {"extra": "'forbid'"}, "imports": ["import math"],
        "attributes": {"name": {"required": True, "type": "str", "options": {"min_length": "1"}},
                       "age": {"value": 3, "type": "int"}, "nick": {"value": None, "type": "Optional[str]"},
                       "friends": {"type": "List[str]", "options": {"default_factory": "list"}},
                       "shape": {"code": "math.pi", "type": "float", "description": "How \"round\" <it> is"},
                       "old": {"computed": True, "type": "bool", "code": "return self.age > 9"}},
        "methods": [{"name": "bark", "func": 'return """woof\n  & <woof>"""'},
                    {"name": "named", "decorators": ["classmethod"], "parameters": ["cls", "name: str"],
                     "func": "return cls(name=name)"}],
        "template_sequence": ["bark", "bark"],
    })


def test_a_class_goes_into_owl_and_comes_out_the_same():
    stated = definition().to_owl()
    again = TemplatedClass.from_owl(stated.to_xml(), "Dog")
    assert again.to_dict() == definition().to_dict()
    assert again.to_python() == definition().to_python()
    Dog = again.to_class()
    assert Dog.named("Rex").render() == "woof\n  & <woof>\n\nwoof\n  & <woof>"


def test_the_document_says_the_same_after_it_is_read():
    stated = definition().to_owl()
    again = Ontology.from_xml(stated.to_xml())
    assert set(again.axioms()) == set(stated.axioms()) and again.to_xml() == stated.to_xml()


def test_stating_a_class_again_replaces_what_was_stated():
    stated = definition().to_owl()
    changed = TemplatedClass.from_owl(stated, "Dog")
    changed.pieces = [piece for piece in changed.pieces if getattr(piece, "name", "") not in ("age", "old")]
    changed.add_method_from_dict({"name": "bark", "func": "return 'arf'"})
    changed.to_owl(stated)
    Dog = build_classes(stated)["Dog"]
    assert "age" not in Dog.model_fields and Dog(name="Rex").bark() == "arf"


def test_what_python_has_no_word_for_stays_in_the_ontology():
    stated = definition().to_owl()
    apart = Ontology.from_xml("""<Ontology xmlns="http://www.w3.org/2002/07/owl#"
        ontologyIRI="http://example.org/onto"><DisjointClasses><Class IRI="#Dog"/><Class IRI="#Owl"/></DisjointClasses>
        <SubClassOf><Annotation><AnnotationProperty abbreviatedIRI="rdfs:comment"/><Literal>why</Literal></Annotation>
        <Class IRI="#Dog"/><ObjectComplementOf><Class IRI="#Owl"/></ObjectComplementOf></SubClassOf></Ontology>""")
    stated.take_in(apart)
    TemplatedClass.from_owl(stated, "Dog").to_owl(stated)
    assert all(axiom in stated for axiom in apart.axioms())


def test_a_python_class_states_itself_in_owl():
    from owl22python.pieces import MethodPiece
    made = owl22python(python22owl(MethodPiece))["ModelClass"]
    assert made(name="hoot", parameters=["self"], code="return 1").render() == "def hoot(self):\n    return 1"


def test_the_template_system_stated_in_owl_builds_itself():
    """TemplatedClass, stated in OWL and built from it, states itself in the same OWL."""
    stated = python22owl(TemplatedClass)
    second = owl22python(stated)["ModelClass"]
    assert second is not TemplatedClass
    assert second.from_class(TemplatedClass).to_owl().to_xml() == stated
    owl = second(class_name="Owl", methods=[{"name": "hoot", "func": "return 'hooo'"}], template_sequence=["hoot"])
    assert owl.to_class()().render() == "hooo"


def test_classes_that_wait_on_each_other_are_named():
    stated = Ontology()
    for name, above in ("AB", "BA"):
        stated.declare("Class", name)
        stated.subclass(name, above)
    with pytest.raises(ValueError, match="A.*B"):
        build_classes(stated)


def test_a_mistake_in_the_ontology_is_named():
    with pytest.raises(ValueError, match="t:colour"):
        owl22python(BIRDS.replace("t:parameters", "t:colour"))
    with pytest.raises(SyntaxError, match="Owl.hoot"):
        owl22python(BIRDS.replace("if times &lt; 1:", "if times &lt; :"))


def test_an_object_is_an_individual_of_its_class():
    stated = Ontology.from_xml(BIRDS)
    classes = build_classes(stated)
    add_object(stated, "strix", classes["Owl"](name="Strix"))
    assert stated.individuals("Owl") == ["strix"]
    assert read_object(stated, "strix", classes).hoot() == "Strix: hooo"
    add_object(stated, "strix", classes["Owl"](name="Bubo"))
    assert stated.values("strix")["name"] == ["Bubo"]


def test_an_object_keeps_what_it_is_given_while_it_runs():
    owl, other = TemplatedObject(), TemplatedObject()
    owl.add_method_from_dict({"name": "hoot", "func": "return 'hooo'", "add_to_sequence": True})
    owl.add_attribute("perches", ["oak"])
    again = owl.model_copy(deep=True)
    again.perches.append("barn")
    assert owl.render() == again.render() == "hooo" and owl.perches == ["oak"]
    assert again.hoot.__self__ is again and not hasattr(other, "hoot")


def test_another_owl_library_reads_what_is_written(tmp_path):
    owlready2 = pytest.importorskip("owlready2")
    stated = Ontology.from_xml(BIRDS)
    definition().to_owl(stated)
    add_object(stated, "strix", build_classes(stated)["Owl"](name="Strix"))
    path = tmp_path / "birds.owx"
    path.write_text(stated.to_xml())
    world = owlready2.World()
    read = world.get_ontology(path.as_uri()).load()
    assert {"Owl", "Bird", "Dog"} <= {found.name for found in read.classes()}
    assert read.Bird in read.Owl.is_a
    assert isinstance(read.strix, read.Owl)


# ── objects that lead to one another ────────────────────────────────────────

HOUSE = """<Ontology xmlns="http://www.w3.org/2002/07/owl#" ontologyIRI="http://example.org/house">
  <Class IRI="#Thing"/><Class IRI="#Door"/>
  <SubClassOf><Class IRI="#Door"/><Class IRI="#Thing"/></SubClassOf>
  <SubClassOf><Class IRI="#Thing"/><DataMaxCardinality cardinality="1"><DataProperty IRI="#leads_to"/><Datatype IRI="xsd:string"/></DataMaxCardinality></SubClassOf>
  <SubClassOf><Class IRI="#Thing"/><DataAllValuesFrom><DataProperty IRI="#near"/><Datatype IRI="xsd:string"/></DataAllValuesFrom></SubClassOf>
  <ClassAssertion><Class IRI="#Thing"/><NamedIndividual IRI="#front"/></ClassAssertion>
  <ClassAssertion><Class IRI="#Door"/><NamedIndividual IRI="#front"/></ClassAssertion>
  <ClassAssertion><Class IRI="#Thing"/><NamedIndividual IRI="#yard"/></ClassAssertion>
  <ClassAssertion><Class IRI="#Thing"/><NamedIndividual IRI="#tree"/></ClassAssertion>
  <ObjectPropertyAssertion><ObjectProperty IRI="#leads_to"/><NamedIndividual IRI="#front"/><NamedIndividual IRI="#yard"/></ObjectPropertyAssertion>
  <ObjectPropertyAssertion><ObjectProperty IRI="#near"/><NamedIndividual IRI="#front"/><NamedIndividual IRI="#yard"/></ObjectPropertyAssertion>
  <ObjectPropertyAssertion><ObjectProperty IRI="#near"/><NamedIndividual IRI="#front"/><NamedIndividual IRI="#tree"/></ObjectPropertyAssertion>
</Ontology>"""


def test_an_object_is_of_its_most_particular_class_and_holds_what_it_is_related_to():
    ontology = Ontology.from_xml(HOUSE)
    classes = build_classes(ontology)
    front = read_object(ontology, "front", classes)
    assert type(front) is classes["Door"]
    assert front.leads_to == "yard" and front.near == ["yard", "tree"]


def test_a_relation_is_written_back_as_a_relation():
    ontology = Ontology.from_xml(HOUSE)
    classes = build_classes(ontology)
    front = read_object(ontology, "front", classes)
    front.leads_to, front.near = "tree", ["tree"]
    add_object(ontology, "front", front)
    assert ontology.relations("front") == {"leads_to": ["tree"], "near": ["tree"]}
    assert "leads_to" not in ontology.values("front")
    front.leads_to = "nowhere in particular"
    add_object(ontology, "front", front)
    assert ontology.values("front")["leads_to"] == ["nowhere in particular"]
    assert read_object(ontology, "front", classes).model_dump() == front.model_dump()
