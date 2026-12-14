"""OWL to Python and back: an ontology states classes whole, and what they state is built, run and written again."""
from __future__ import annotations

import ast
import types
import typing
from typing import Any, Dict, List, Optional, Type
from xml.sax.saxutils import escape

from . import source as text
from .ontology import PY_TO_XSD, XSD_TO_PY, Axiom, Ontology
from .pieces import CodePiece, FieldPiece, MethodPiece, Piece
from .templated_class import TemplatedClass, TemplatedObject

# The individuals that state a class, and the classes of the vocabulary they are of.
KINDS = {"t:FieldPiece": FieldPiece, "t:MethodPiece": MethodPiece, "t:CodePiece": CodePiece}
DEFINITION, HOLDS, POSITION = "t:TemplatedClass", "t:pieces", "t:position"

EXAMPLE_OWL2_XML = """<?xml version="1.0"?>
<Ontology xmlns="http://www.w3.org/2002/07/owl#"
          ontologyIRI="http://example.org/birds">
  <Class IRI="#Owl"/>
  <DataProperty IRI="#species"/>
  <DataProperty IRI="#wingspan_cm"/>
  <DataProperty IRI="#nocturnal"/>

  <DataPropertyDomain><DataProperty IRI="#species"/><Class IRI="#Owl"/></DataPropertyDomain>
  <DataPropertyRange><DataProperty IRI="#species"/><Datatype IRI="xsd:string"/></DataPropertyRange>

  <DataPropertyDomain><DataProperty IRI="#wingspan_cm"/><Class IRI="#Owl"/></DataPropertyDomain>
  <DataPropertyRange><DataProperty IRI="#wingspan_cm"/><Datatype IRI="xsd:decimal"/></DataPropertyRange>

  <DataPropertyDomain><DataProperty IRI="#nocturnal"/><Class IRI="#Owl"/></DataPropertyDomain>
  <DataPropertyRange><DataProperty IRI="#nocturnal"/><Datatype IRI="xsd:boolean"/></DataPropertyRange>
</Ontology>
"""


# ── a class into an ontology ────────────────────────────────────────────────

def add_class(ontology: Ontology, definition: TemplatedClass) -> List[Axiom]:
    """State a class whole in an ontology, in place of what it stated of that class, and return what is new."""
    name = definition.class_name
    parts = [(f"{name}.{getattr(piece, 'name', 'code')}", piece) for piece in definition.pieces]
    seen: Dict[str, int] = {}
    before = set(ontology.axioms())
    forget_class(ontology, name)
    ontology.declare("Class", name)
    ontology.is_a(name, DEFINITION)
    _state(ontology, name, definition, {"class_name", "pieces"})
    for base in definition.base_classes:
        if base in ontology.names("Class") and base != name:
            ontology.subclass(name, base)
    for position, (called, piece) in enumerate(parts):
        seen[called] = seen.get(called, 0) + 1
        called = called if seen[called] == 1 else f"{called}-{seen[called]}"
        kind = next(kind for kind, made in KINDS.items() if isinstance(piece, made))
        piece.render()
        ontology.is_a(called, kind)
        ontology.relation(name, HOLDS, called)
        ontology.value(called, POSITION, position)
        _state(ontology, called, piece, {"value"})
        if isinstance(piece, FieldPiece) and not piece.computed:
            if piece.has_default() and not piece.code:
                ontology.value(called, "t:code", piece.default())
            restriction = _restriction(ontology, piece)
            if restriction:
                ontology.declare(restriction.parts[0].tag, piece.name)
                ontology.subclass(name, restriction)
    return [axiom for axiom in ontology.axioms() if axiom not in before]


def forget_class(ontology: Ontology, name: str) -> None:
    """Take away what an ontology states of how a class is made. What has no meaning in Python stays."""
    iri = ontology.full(name)
    pieces = {ontology.full(piece) for piece in ontology.relations(name).get(HOLDS, [])}
    fields = {ontology.full(field.name) for field in _plain_fields(ontology, name)}
    for axiom in ontology.axioms():
        about = axiom.parts[1].name if len(axiom.parts) > 1 else ""
        stated = axiom.tag in ("ClassAssertion", "DataPropertyAssertion", "ObjectPropertyAssertion")
        of_the_class = about == iri and axiom.parts[0].name.startswith(ontology.prefixes["t"])
        above = axiom.tag == "SubClassOf" and axiom.parts[0].name == iri and (
            axiom.parts[1].tag == "Class" or _shape(axiom.parts[1]) is not None)
        domain = axiom.tag in ("DataPropertyDomain", "ObjectPropertyDomain") and about == iri
        if stated and (about in pieces or of_the_class) or above or domain:
            ontology.remove(axiom)
    for axiom in ontology.axioms("Declaration"):
        field = axiom.parts[0].name
        if field in fields and ontology.mentions(field) == [axiom]:
            ontology.remove(axiom)


def _state(ontology: Ontology, individual: str, part: Any, leave: set) -> None:
    """State each field of a part that differs from what the part starts with."""
    for name, field in type(part).model_fields.items():
        value = getattr(part, name)
        is_stated = value != field.get_default(call_default_factory=True) or name == "base_classes"
        if name not in leave and name != "separator" and is_stated:
            ontology.value(individual, f"t:{name}", value)


def _shape(restriction: Axiom) -> Optional[str]:
    """The type a restriction gives a field, its kind of value left open; None when it gives none.

    `given` after it says every object must be given one.
    """
    how = restriction.tag.replace("Data", "", 1).replace("Object", "", 1)
    if not restriction.parts or not restriction.parts[0].tag.endswith("Property") or len(restriction.parts) > 1 and \
            restriction.parts[1].tag not in ("Datatype", "Class", "Literal"):
        return None
    if how == "HasValue":
        return "{}" if restriction.parts[1].tag == "Literal" else None
    count = dict(restriction.attributes).get("cardinality", "")
    if how == "MinCardinality" and count != "0" or how == "ExactCardinality" and count != "1":
        return "List[{}] given"
    if how in ("AllValuesFrom", "MinCardinality") or how == "MaxCardinality" and count != "1":
        return "List[{}]"
    return {"ExactCardinality": "{}", "SomeValuesFrom": "{}", "MaxCardinality": "Optional[{}]"}.get(how)


def _restriction(ontology: Ontology, piece: FieldPiece) -> Optional[Axiom]:
    """What a field's type says in OWL: exactly one value of the type, at most one, or values of it alone."""
    inner, how = piece.type, "ExactCardinality"
    for wrapper, says in (("Optional", "MaxCardinality"), ("List", "AllValuesFrom"), ("Set", "AllValuesFrom")):
        if inner.startswith(f"{wrapper}[") and inner.endswith("]"):
            inner, how = inner[len(wrapper) + 1:-1], says
            break
    datatype = {kind.__name__: xsd for kind, xsd in PY_TO_XSD.items()}.get(inner)
    if datatype is None and inner.strip("\"'") not in ontology.names("Class"):
        return None
    sort = "Data" if datatype else "Object"
    about = ontology.entity("Datatype", datatype) if datatype else ontology.entity("Class", inner.strip("\"'"))
    counted = () if how == "AllValuesFrom" else (("cardinality", "1"),)
    return Axiom(f"{sort}{how}", attributes=counted,
                 children=(ontology.entity(f"{sort}Property", piece.name), about))


# ── a class out of an ontology ──────────────────────────────────────────────

def class_names(ontology: Ontology) -> List[str]:
    """The classes an ontology states that are to be Python classes, in the order it states them."""
    stated = ontology.names("Class") + ontology.individuals(DEFINITION)
    return [name for name in dict.fromkeys(stated) if ":" not in name]


def read_class(ontology: Ontology, name: str) -> TemplatedClass:
    """The definition an ontology states of a class: its pieces, and each property its axioms give it."""
    if name not in ontology.names("Class") and DEFINITION not in ontology.classes_of(name):
        raise ValueError(f"the ontology states no class {name}")
    known = {field.partition(":")[2]: values for field, values in ontology.values(name).items()
             if field.startswith("t:")}
    above = [ontology.short(axiom.parts[1].name) for axiom in ontology.axioms("SubClassOf")
             if axiom.parts[0].name == ontology.full(name) and axiom.parts[1].tag == "Class"]
    above = [base for base in above if ":" not in base]
    stated = _fields_of(TemplatedClass, known, name)
    bases = stated.pop("base_classes", None)
    missing = [base for base in above if base not in (bases or [])]
    if bases is not None or above:
        stated["base_classes"] = [*missing, *(bases or [])]
    definition = TemplatedClass(class_name=name, **stated)
    definition.pieces = [piece for _, piece in sorted(
        (_read_piece(ontology, called) for called in ontology.relations(name).get(HOLDS, [])),
        key=lambda found: found[0])]
    held = {getattr(piece, "name", None) for piece in definition.pieces}
    plain = [field for field in _plain_fields(ontology, name) if field.name not in held]
    last = max((place for place, piece in enumerate(definition.pieces, 1) if isinstance(piece, FieldPiece)), default=0)
    definition.pieces[last:last] = plain
    return definition


def _read_piece(ontology: Ontology, called: str) -> Any:
    kind = next((KINDS[found] for found in ontology.classes_of(called) if found in KINDS), None)
    if kind is None:
        raise ValueError(f"{called} is held by a class but is not said to be one of {', '.join(KINDS)}")
    known = {field.partition(":")[2]: values for field, values in ontology.values(called).items()
             if field.startswith("t:")}
    position = (known.pop("position", None) or [float("inf")])[0]
    stated = _fields_of(kind, known, called)
    if kind is not CodePiece:
        stated.setdefault("name", called.rpartition(".")[2])
    if "code" in stated:
        stated["code"] = text.tidy(stated["code"], called)
    return position, kind(**stated)


def _fields_of(made: type, known: Dict[str, List[Any]], called: str) -> Dict[str, Any]:
    """What an individual states of a part, each thing one value, or a list given whole or one by one."""
    stated: Dict[str, Any] = {}
    for name, values in known.items():
        if name not in made.model_fields:
            raise ValueError(f"{called} states t:{name}, which a {made.__name__} does not have")
        is_list = isinstance(made.model_fields[name].get_default(call_default_factory=True), list)
        if is_list:
            stated[name] = values[0] if isinstance(values[0], list) else list(values)
        elif len(values) > 1:
            raise ValueError(f"{called} states t:{name} {len(values)} times, and it can hold one")
        else:
            stated[name] = values[0]
    return stated


def _plain_fields(ontology: Ontology, name: str) -> List[FieldPiece]:
    """The fields a class has by its axioms alone: the properties it restricts, and those whose domain it is."""
    iri = ontology.full(name)
    found: Dict[str, FieldPiece] = {}

    def add(called: str, about: Optional[Axiom], shape: str) -> None:
        kind = ontology.short(about.name) if about is not None else ""
        inner = kind if about is not None and about.tag == "Class" else XSD_TO_PY.get(kind, str).__name__
        sort = "ObjectProperty" if about is not None and about.tag == "Class" else "DataProperty"
        code = "None" if shape == "Optional[{}]" else ""
        if about is not None and about.tag == "Literal":
            value = ontology.read(about)
            kind = ontology.short(dict(about.attributes).get("datatypeIRI", ""))
            inner, code = type(value).__name__, repr(value)
        found.setdefault(called, FieldPiece(
            name=called, type=shape.partition(" ")[0].format(inner), code=code,
            required=not code and shape != "List[{}]",
            options={"default_factory": "list"} if shape == "List[{}]" else {},
            description=f"OWL {sort} {called}{f' ({kind})' if kind else ''}"))

    for axiom in ontology.axioms("SubClassOf"):
        shape = _shape(axiom.parts[1])
        if axiom.parts[0].name == iri and shape is not None:
            restriction = axiom.parts[1].parts
            add(ontology.short(restriction[0].name), restriction[1] if len(restriction) > 1 else None, shape)
    for sort in ("Data", "Object"):
        ranges = {axiom.parts[0].name: axiom.parts[1] for axiom in ontology.axioms(f"{sort}PropertyRange")}
        for axiom in ontology.axioms(f"{sort}PropertyDomain"):
            of = axiom.parts[1].parts if axiom.parts[1].tag == "ObjectUnionOf" else axiom.parts[1:]
            if any(named.name == iri for named in of):
                add(ontology.short(axiom.parts[0].name), ranges.get(axiom.parts[0].name), "{}")
    return list(found.values())


# ── building ────────────────────────────────────────────────────────────────

def build_classes(ontology: Ontology, names: Optional[Dict[str, Any]] = None) -> Dict[str, type]:
    """Build every class an ontology states, each after the ones it is made from."""
    definitions = {name: read_class(ontology, name) for name in class_names(ontology)}
    needs = {name: _made_from(definition) & set(definitions) - {name} for name, definition in definitions.items()}
    built: Dict[str, type] = {}
    while len(built) < len(definitions):
        ready = [name for name in definitions if name not in built and needs[name] <= set(built)]
        if not ready:
            waiting = {name: sorted(needs[name] - set(built)) for name in definitions if name not in built}
            raise ValueError(f"classes that wait on each other cannot be built: {waiting}")
        for name in ready:
            built[name] = definitions[name].to_class({**(names or {}), **built})
            built[name].__ontology_iri__ = ontology.iri
    return built


def _made_from(definition: TemplatedClass) -> set:
    """The names a class needs while it is being made: its bases, its types and what stands in its body."""
    tree = ast.parse(definition.render())
    made = tree.body[-1]
    needed = set().union(*(text.names_used(part) for part in [*made.bases, *made.keywords, *made.decorator_list]), set())
    for part in made.body:
        if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef)):
            signature = [*part.decorator_list, part.args, *([part.returns] if part.returns else [])]
            needed |= set().union(*(text.names_used(piece) for piece in signature))
        else:
            needed |= text.names_used(part)
    return needed


def owl22python(xml: str) -> Dict[str, Any]:
    """Build what an OWL/XML document states.

    Returns its first class as `ModelClass` with its Python as `source` and its plain fields as `spec`, every class
    it states as `classes`, the first one's definition as `definition`, and the `ontology` itself.
    """
    ontology = Ontology.from_xml(xml)
    classes = build_classes(ontology)
    if not classes:
        raise ValueError("the ontology states no class")
    name = next(iter(class_names(ontology)))
    definition = read_class(ontology, name)
    return {"ModelClass": classes[name], "source": definition.to_python(), "spec": _spec(ontology, classes[name]),
            "classes": classes, "definition": definition, "ontology": ontology}


def _spec(ontology: Ontology, made: type) -> Dict[str, Any]:
    fields = {name: (field.annotation, PY_TO_XSD.get(field.annotation, ""))
              for name, field in getattr(made, "model_fields", {}).items()}
    return {"class_name": made.__name__, "fields": fields, "iri": ontology.iri}


def python22owl(model: Type, *, onto_iri: str = "http://example.org/onto", class_name: Optional[str] = None) -> str:
    """A Python class as an OWL/XML document that states it whole, so that building the document gives the class."""
    definition = TemplatedClass.from_class(model)
    definition.class_name = class_name or definition.class_name
    ontology = Ontology(iri=onto_iri)
    add_class(ontology, definition)
    return ontology.to_xml()


# ── objects in an ontology ──────────────────────────────────────────────────

def add_object(ontology: Ontology, name: str, made: Any) -> List[Axiom]:
    """State an object as an individual of its class: what each of its fields holds, and return what is new.

    A field that was a relation stays one while everything it holds is the name of an individual.
    """
    before = set(ontology.axioms())
    related = set(ontology.relations(name))
    known = {ontology.short(axiom.parts[1].name) for axiom in ontology.axioms("ClassAssertion")} if related else set()
    for axiom in ontology.axioms():
        if axiom.tag in ("DataPropertyAssertion", "ObjectPropertyAssertion") and \
                axiom.parts[1].name == ontology.full(name) and \
                ontology.short(axiom.parts[0].name) in type(made).model_fields:
            ontology.remove(axiom)
    ontology.is_a(name, type(made).__name__)
    for field, held in made.model_dump(mode="json").items():
        others = held if isinstance(held, list) else [held]
        if field in related and others and all(isinstance(other, str) and other in known for other in others):
            for other in others:
                ontology.relation(name, field, other)
        elif field in type(made).model_fields:
            ontology.value(name, field, held)
    return [axiom for axiom in ontology.axioms() if axiom not in before]


def read_object(ontology: Ontology, name: str, classes: Dict[str, type]) -> Any:
    """The object an individual states, of the most particular class the ontology says it is of.

    A field that is a relation holds the name of each individual it leads to.
    """
    kinds = [classes[found] for found in ontology.classes_of(name) if found in classes]
    if not kinds:
        raise ValueError(f"{name} is of no class that has been built")
    kind = max(kinds, key=lambda found: len(found.__mro__))
    stated = {}
    for field, values in {**ontology.relations(name), **ontology.values(name)}.items():
        if field in kind.model_fields:
            one_by_one = _holds_many(kind.model_fields[field].annotation) and not isinstance(values[0], list)
            stated[field] = values if one_by_one else values[0]
    return kind(**stated)


def _holds_many(annotation: Any) -> bool:
    """Whether a field of that type holds a collection, which an ontology may also say one value at a time."""
    if typing.get_origin(annotation) in (typing.Union, getattr(types, "UnionType", None)):
        return any(_holds_many(part) for part in typing.get_args(annotation))
    return (typing.get_origin(annotation) or annotation) in (list, set, tuple, frozenset)


def individual_text(made: TemplatedObject) -> str:
    """An object as an OWL individual: in RDF/XML, and as the triples that say the same."""
    name = type(made).__name__
    base = getattr(type(made), "__ontology_iri__", "http://example.org/onto").rstrip("/#")
    about = f"{base}#{name.lower()}_individual"
    ontology = Ontology(iri=base)
    stated = {field: ontology.literal(value) for field, value in made.model_dump(mode="json").items()
              if value is not None}
    triples = [(about, "rdf:type", f"{base}#{name}")]
    lines = []
    for field, literal in stated.items():
        kind = ontology.short(dict(literal.attributes)["datatypeIRI"])
        triples.append((about, f"{base}#{field}", f'"{literal.text}"^^{kind}'))
        lines.append(f'    <{field} rdf:datatype="{ontology.full(kind)}">{escape(literal.text)}</{field}>')
    document = "\n".join(['<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#"',
                          f'         xmlns="{base}#">',
                          f'  <{name} rdf:about="{about}">', *lines, f"  </{name}>", "</rdf:RDF>"])
    said = "\n".join(f"  {subject}  {relation}  {value}" for subject, relation, value in triples)
    return f"OWL INDIVIDUAL (RDF/XML):\n{document}\n\nTRIPLES:\n{said}"
