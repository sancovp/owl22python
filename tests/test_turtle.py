"""Turtle read as axioms: what people and models write by hand gives the same classes and things as OWL/XML."""
import pytest

from owl22python import Ontology, build_classes, read_object

GATE = '''
@prefix owl: <http://www.w3.org/2002/07/owl#> .
@prefix : <http://example.org/onto#> .
# a kind of thing
:Thing a owl:Class ; t:pieces [ a t:FieldPiece ; t:name "about" ; t:type "str" ; t:code "''" ] .
:Gate a owl:Class ; rdfs:subClassOf :Thing ; t:class_description "A gate that 'closes' a way." ;
    t:pieces [ a t:FieldPiece ; t:name "is_open" ; t:type "bool" ; t:code "False" ] ,
             [ a t:FieldPiece ; t:name "tags" ; t:type "List[str]" ; t:options "{\\"default_factory\\": \\"list\\"}"^^rdf:JSON ] ,
             [ a t:MethodPiece ; t:name "open" ; t:parameters ( "self" "by: str" ) ; t:return_type "str" ; t:code """
                 if self.is_open and "a" < "b":
                     return "already"
                 self.is_open = True
                 return "\\n".join([by, f"opens {self.about}"])
             """ ] ;
.
:old_gate a :Gate ; :about "the old gate"@en ; :is_open true ; :tags ( "iron" "rusty" ) .
'''


def test_turtle_states_classes_and_things_that_run():
    ontology = Ontology.from_turtle(GATE)
    classes = build_classes(ontology)
    assert list(classes) == ["Thing", "Gate"] and classes["Gate"].__doc__ == "A gate that 'closes' a way."
    gate = read_object(ontology, "old_gate", classes)
    assert gate.model_dump() == {"about": "the old gate", "is_open": True, "tags": ["iron", "rusty"]}
    assert gate.open("Mara") == "already"
    assert classes["Gate"](about="it").open("Mara") == "Mara\nopens it"


def test_turtle_and_owl_xml_say_the_same():
    ontology = Ontology.from_turtle(GATE)
    again = Ontology.from_xml(ontology.to_xml())
    assert again.axioms() == ontology.axioms()


def test_what_a_thing_holds_keeps_its_kind():
    ontology = Ontology.from_turtle(''':a a :T ; :n 3 ; :m -2.5 ; :e 1.5e3 ; :d "4"^^xsd:integer ; :next :b, :c ; :s 'it''' "'" ''' .''')
    assert ontology.values("a") == {"n": [3], "m": [-2.5], "e": [1500.0], "d": [4], "s": ["it"]}
    assert ontology.relations("a") == {"next": ["b", "c"]}


def test_escapes_are_read_once():
    ontology = Ontology.from_turtle(r''':a :s "a\tb\\n \u00e9" ; :l """one
two ""quoted"" \"""" .''')
    assert ontology.values("a") == {"s": ["a\tb\\n é"], "l": ['one\ntwo ""quoted"" "']}


@pytest.mark.parametrize("document, says", [
    (":a :b ", "expected a name"), (":a :b 1 :c 2 .", "expected ; or . or ,"), (":a foo:b 1 .", "prefix foo:"),
    (":a a :B\n:c a :D .", "line 2"), (":A rdfs:subClassOf [ a owl:Restriction ] .", "t:FieldPiece"),
    (':a :b "open .', "cannot read"), (":a a 3 .", "must lead to a class"), (":a :b maybe .", "maybe"),
    (":A rdfs:comment 'x' .", "t:class_description")])
def test_what_cannot_be_read_is_said_plainly(document, says):
    with pytest.raises((SyntaxError, ValueError), match=says.replace(".", r"\.")):
        Ontology.from_turtle(document)


def test_turtle_is_read_as_rdflib_reads_it():
    rdflib = pytest.importorskip("rdflib")
    from owl22python.ontology import PREFIXES
    heads = "".join(f"@prefix {name}: <{iri}> .\n" for name, iri in PREFIXES.items() if f"@prefix {name}:" not in GATE)
    graph = rdflib.Graph().parse(data=heads + GATE, format="turtle")
    ontology = Ontology.from_turtle(GATE)
    theirs = {str(held) for held in graph.objects() if isinstance(held, rdflib.Literal)
              and held.datatype != rdflib.XSD.boolean}
    ours = {axiom.parts[2].text for axiom in ontology.axioms("DataPropertyAssertion")}
    lists = {text for text in ours if text.startswith("[")}
    code = {text for text in theirs if "join" in text}
    assert theirs - code - {"self", "by: str", "iron", "rusty"} <= ours | {text for text in ours} and len(lists) == 2
