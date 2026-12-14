"""An OWL 2 ontology held as its axioms: read from OWL/XML, added to while it runs, and written back whole."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from typing import Any, Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from pydantic import Field, PrivateAttr
from pydantic_stack_core import RenderablePiece

OWL = "http://www.w3.org/2002/07/owl#"
PREFIXES = {
    "owl": OWL,
    "rdf": "http://www.w3.org/1999/02/22-rdf-syntax-ns#",
    "rdfs": "http://www.w3.org/2000/01/rdf-schema#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
    "t": "urn:owl22python:templated#",
}
XML_BASE = "{http://www.w3.org/XML/1998/namespace}base"
XML_LANG = "{http://www.w3.org/XML/1998/namespace}lang"

ENTITIES = ("Class", "DataProperty", "ObjectProperty", "AnnotationProperty", "NamedIndividual", "Datatype")
XSD_TO_PY = {"xsd:string": str, "xsd:decimal": float, "xsd:double": float, "xsd:float": float, "xsd:integer": int,
             "xsd:int": int, "xsd:boolean": bool}
PY_TO_XSD = {str: "xsd:string", float: "xsd:decimal", int: "xsd:integer", bool: "xsd:boolean"}

_WORD = re.compile(r"[^\W\d][\w.\-]*\Z")
_NOT_XML = re.compile("[^\t\n\r\x20-퟿-�\U00010000-\U0010FFFF]")


class Axiom(NamedTuple):
    """One element of OWL/XML. `name` is the IRI of the thing it names, in full; two that say the same are equal."""

    tag: str
    name: str = ""
    text: str = ""
    attributes: Tuple[Tuple[str, str], ...] = ()
    children: Tuple["Axiom", ...] = ()

    @property
    def parts(self) -> Tuple["Axiom", ...]:
        """What it is said of, without the annotations that comment on the saying."""
        return tuple(child for child in self.children if child.tag != "Annotation")

    def walk(self) -> Iterator["Axiom"]:
        yield self
        for child in self.children:
            yield from child.walk()


class Ontology(RenderablePiece):
    """A set of OWL axioms in the order they were added.

    Things are called here by their short names: `Owl` is the ontology's own `#Owl`, `xsd:string` a prefixed one.
    """

    iri: str = Field(default="http://example.org/onto", description="The ontology's own name")
    version: str = Field(default="", description="The name of this version of it, when it states one")
    prefixes: Dict[str, str] = Field(default_factory=lambda: dict(PREFIXES),
                                     description="What each prefix of a short name stands for")

    _axioms: Dict[Axiom, None] = PrivateAttr(default_factory=dict)

    # ── names ───────────────────────────────────────────────────────────────

    @property
    def base(self) -> str:
        return self.iri.rstrip("/#")

    def full(self, name: str) -> str:
        """The whole IRI a short name stands for."""
        if name.startswith("#"):
            return self.base + name
        prefix, colon, rest = name.partition(":")
        if colon and prefix in self.prefixes and not rest.startswith("//"):
            return self.prefixes[prefix] + rest
        return name if colon else f"{self.base}#{name}"

    def short(self, iri: str) -> str:
        """The short name of an IRI, or the IRI itself when nothing shortens it."""
        if iri.startswith(self.base + "#"):
            return iri[len(self.base) + 1:]
        for prefix, stands_for in self.prefixes.items():
            if iri.startswith(stands_for) and iri != stands_for:
                return f"{prefix}:{iri[len(stands_for):]}"
        return iri

    # ── the axioms ──────────────────────────────────────────────────────────

    def axioms(self, tag: Optional[str] = None) -> List[Axiom]:
        """Every axiom, or every one of a kind."""
        return [axiom for axiom in self._axioms if tag in (None, axiom.tag)]

    def __contains__(self, axiom: Axiom) -> bool:
        return axiom in self._axioms

    def __len__(self) -> int:
        return len(self._axioms)

    def add(self, *axioms: Axiom) -> List[Axiom]:
        """Add axioms and return the ones that were not already here."""
        new = [axiom for axiom in dict.fromkeys(axioms) if axiom not in self._axioms]
        self._axioms.update(dict.fromkeys(new))
        return new

    def remove(self, *axioms: Axiom) -> None:
        """Take axioms away."""
        for axiom in axioms:
            self._axioms.pop(axiom, None)

    def take_in(self, other: Ontology) -> List[Axiom]:
        """Add everything another ontology says, its own names becoming names here, and return what was new."""
        def moved(axiom: Axiom) -> Axiom:
            name = axiom.name
            if name.startswith(other.base + "#"):
                name = f"{self.base}#{name[len(other.base) + 1:]}"
            return axiom._replace(name=name, children=tuple(moved(child) for child in axiom.children))

        for prefix, stands_for in other.prefixes.items():
            self.prefixes.setdefault(prefix, stands_for)
        return self.add(*(moved(axiom) for axiom in other.axioms()))

    def __copy__(self) -> Ontology:
        made = Ontology(iri=self.iri, version=self.version, prefixes=dict(self.prefixes))
        made.add(*self.axioms())
        return made

    def __deepcopy__(self, memo: Optional[Dict[int, Any]] = None) -> Ontology:
        return self.__copy__()

    # ── saying things ───────────────────────────────────────────────────────

    def entity(self, kind: str, name: str) -> Axiom:
        """A thing of a kind: a class, a property, an individual."""
        return Axiom(kind, self.full(name))

    def literal(self, value: Any) -> Axiom:
        """A value as a typed literal; a list or a dictionary as JSON."""
        if isinstance(value, bool):
            text, kind = str(value).lower(), "xsd:boolean"
        elif isinstance(value, int):
            text, kind = str(value), "xsd:integer"
        elif isinstance(value, float):
            text, kind = repr(value), "xsd:decimal" if re.fullmatch(r"-?\d+\.\d+", repr(value)) else "xsd:double"
        elif isinstance(value, str):
            text, kind = value, "xsd:string"
        else:
            text, kind = json.dumps(value, ensure_ascii=False), "rdf:JSON"
        return Axiom("Literal", text=text, attributes=(("datatypeIRI", self.full(kind)),))

    def declare(self, kind: str, name: str) -> List[Axiom]:
        """Say that a thing of a kind exists."""
        return self.add(Axiom("Declaration", children=(self.entity(kind, name),)))

    def subclass(self, name: str, of: Any) -> List[Axiom]:
        """Say that everything of one class is also of another, or meets a restriction."""
        above = of if isinstance(of, Axiom) else self.entity("Class", of)
        return self.add(Axiom("SubClassOf", children=(self.entity("Class", name), above)))

    def is_a(self, individual: str, name: str) -> List[Axiom]:
        """Say that an individual is of a class."""
        return self.add(Axiom("ClassAssertion", children=(
            self.entity("Class", name), self.entity("NamedIndividual", individual))))

    def value(self, individual: str, name: str, value: Any) -> List[Axiom]:
        """Say what a data property of an individual holds."""
        return self.add(Axiom("DataPropertyAssertion", children=(
            self.entity("DataProperty", name), self.entity("NamedIndividual", individual), self.literal(value))))

    def relation(self, individual: str, name: str, other: str) -> List[Axiom]:
        """Say that one individual stands in a relation to another."""
        return self.add(Axiom("ObjectPropertyAssertion", children=(
            self.entity("ObjectProperty", name), self.entity("NamedIndividual", individual),
            self.entity("NamedIndividual", other))))

    # ── asking ──────────────────────────────────────────────────────────────

    def names(self, kind: str) -> List[str]:
        """The short name of every thing of a kind that is declared, in order."""
        return [self.short(axiom.parts[0].name) for axiom in self.axioms("Declaration")
                if axiom.parts[0].tag == kind]

    def mentions(self, name: str) -> List[Axiom]:
        """Every axiom that names a thing."""
        iri = self.full(name)
        return [axiom for axiom in self._axioms if any(part.name == iri for part in axiom.walk())]

    def classes_of(self, individual: str) -> List[str]:
        """The classes an individual is said to be of."""
        iri = self.full(individual)
        return [self.short(axiom.parts[0].name) for axiom in self.axioms("ClassAssertion")
                if axiom.parts[1].name == iri and axiom.parts[0].tag == "Class"]

    def individuals(self, name: str) -> List[str]:
        """The individuals said to be of a class."""
        iri = self.full(name)
        return [self.short(axiom.parts[1].name) for axiom in self.axioms("ClassAssertion")
                if axiom.parts[0].name == iri]

    def values(self, individual: str) -> Dict[str, List[Any]]:
        """What each data property of an individual holds, in the order it was said."""
        found: Dict[str, List[Any]] = {}
        for axiom in self._about(individual, "DataPropertyAssertion"):
            found.setdefault(self.short(axiom.parts[0].name), []).append(self.read(axiom.parts[2]))
        return found

    def relations(self, individual: str) -> Dict[str, List[str]]:
        """The individuals each relation of an individual leads to, in the order they were said."""
        found: Dict[str, List[str]] = {}
        for axiom in self._about(individual, "ObjectPropertyAssertion"):
            found.setdefault(self.short(axiom.parts[0].name), []).append(self.short(axiom.parts[2].name))
        return found

    def _about(self, individual: str, tag: str) -> Iterable[Axiom]:
        iri = self.full(individual)
        return (axiom for axiom in self.axioms(tag) if len(axiom.parts) == 3 and axiom.parts[1].name == iri)

    def read(self, literal: Axiom) -> Any:
        """A literal as a Python value."""
        kind = self.short(dict(literal.attributes).get("datatypeIRI", self.full("xsd:string")))
        if kind == "rdf:JSON":
            return json.loads(literal.text)
        if XSD_TO_PY.get(kind) is bool:
            if literal.text.strip() not in ("true", "false", "1", "0"):
                raise ValueError(f"{literal.text!r} is not a boolean")
            return literal.text.strip() in ("true", "1")
        if XSD_TO_PY.get(kind) in (int, float):
            return XSD_TO_PY[kind](literal.text.strip())
        return literal.text

    # ── OWL/XML ─────────────────────────────────────────────────────────────

    @classmethod
    def from_xml(cls, xml: str) -> Ontology:
        """The ontology an OWL/XML document states."""
        root = ET.fromstring(xml.strip())
        if root.tag.rpartition("}")[2] != "Ontology":
            raise ValueError(f"expected an OWL/XML <Ontology>, found <{root.tag.rpartition('}')[2]}>")
        iri = root.attrib.get("ontologyIRI") or root.attrib.get(XML_BASE) or "http://example.org/onto"
        made = cls(iri=iri, version=root.attrib.get("versionIRI", ""))
        made.prefixes.update({part.attrib["name"]: part.attrib["IRI"] for part in root
                              if part.tag.rpartition("}")[2] == "Prefix" and part.attrib.get("name")})
        made.add(*(made._read(part) for part in root if part.tag.rpartition("}")[2] != "Prefix"))
        return made

    @classmethod
    def from_turtle(cls, document: str, iri: str = "http://example.org/onto") -> Ontology:
        """The ontology a Turtle document states: classes, their pieces, and individuals with what they hold.

        `:Owl` is the ontology's own `Owl`, and the prefixes every ontology has need not be stated.
        """
        from .turtle import into
        made = cls(iri=iri)
        into(made, document)
        return made

    def _read(self, element: ET.Element, inside: bool = False) -> Axiom:
        tag = element.tag.rpartition("}")[2]
        stated = dict(element.attrib)
        name = stated.pop("IRI", None) or stated.pop("abbreviatedIRI", None) or ""
        text = (element.text or "") if tag == "Literal" else "" if len(element) else (element.text or "").strip()
        if tag in ("IRI", "AbbreviatedIRI"):
            tag, name, text = "IRI", text, ""
        if XML_LANG in stated:
            stated["xml:lang"] = stated.pop(XML_LANG)
        elif tag == "Literal":
            stated["datatypeIRI"] = self.full(stated.get("datatypeIRI") or "xsd:string")
        made = Axiom(tag, self.full(name) if name else "", text, tuple(sorted(stated.items())),
                     tuple(self._read(child, True) for child in element))
        return made if inside or tag not in ENTITIES else Axiom("Declaration", children=(made,))

    def to_xml(self) -> str:
        """The ontology as an OWL/XML document."""
        used = {part.name for axiom in self._axioms for part in axiom.walk()} | {
            value for axiom in self._axioms for part in axiom.walk() for key, value in part.attributes}
        lines = ['<?xml version="1.0" encoding="UTF-8"?>',
                 f'<Ontology xmlns="{OWL}" xml:base={quoteattr(self.base)} ontologyIRI={quoteattr(self.iri)}'
                 f'{f" versionIRI={quoteattr(self.version)}" if self.version else ""}>']
        lines += [f"  <Prefix name={quoteattr(prefix)} IRI={quoteattr(stands_for)}/>"
                  for prefix, stands_for in self.prefixes.items() if any(name.startswith(stands_for) for name in used)]
        lines += [self._write(axiom, "  ") for axiom in self._axioms]
        return "\n".join([*lines, "</Ontology>"]) + "\n"

    def _write(self, axiom: Axiom, margin: str) -> str:
        if axiom.tag == "IRI":
            return f"{margin}<IRI>{escape(self._written(axiom.name))}</IRI>"
        opens = axiom.tag
        if axiom.name:
            opens += self._named(axiom.name)
        for key, value in axiom.attributes:
            opens += f" {key}={quoteattr(value)}"
        if axiom.tag == "Literal":
            if _NOT_XML.search(axiom.text):
                raise ValueError(f"{axiom.text!r} holds a character XML cannot carry")
            return f"{margin}<{opens}>{escape(axiom.text, {chr(13): '&#13;'})}</Literal>"
        if not axiom.children:
            return f"{margin}<{opens}>{escape(axiom.text)}</{axiom.tag}>" if axiom.text else f"{margin}<{opens}/>"
        inner = "\n".join(self._write(child, margin + "  ") for child in axiom.children)
        return f"{margin}<{opens}>\n{inner}\n{margin}</{axiom.tag}>"

    def _named(self, iri: str) -> str:
        short = self.short(iri)
        if ":" in short and not iri.startswith(short) and _WORD.match(short.partition(":")[2]):
            return f" abbreviatedIRI={quoteattr(short)}"
        return f" IRI={quoteattr(self._written(iri))}"

    def _written(self, iri: str) -> str:
        return iri[len(self.base):] if iri.startswith(self.base + "#") else iri

    def render(self) -> str:
        return self.to_xml()
