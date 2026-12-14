"""Turtle, the short form OWL is written in by hand, read as axioms in the order it says them."""
from __future__ import annotations

import ast
import json
import re
from typing import Any, Dict, List, NamedTuple, Tuple

TOKEN = re.compile(r"""
    (?P<space>\s+|\#[^\n]*)
  | (?P<long>\"\"\"(?:[^"\\]|\\.|"(?!""))*\"\"\"|'''(?:[^'\\]|\\.|'(?!''))*''')
  | (?P<text>"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')
  | (?P<iri><[^<>"{}|^`\\\s]*>)
  | (?P<directive>@prefix\b|@base\b|(?i:PREFIX|BASE)(?=\s+[\w<:]))
  | (?P<lang>@[A-Za-z]+(?:-[A-Za-z0-9]+)*)
  | (?P<number>[+-]?(?:\d+\.\d*[eE][+-]?\d+|\.?\d+[eE][+-]?\d+|\d*\.\d+|\d+)(?![\w:]))
  | (?P<name>(?:[^\W\d][\w.\-]*)?:(?:[\w:](?:[\w:.\-]*[\w:\-])?)?)
  | (?P<word>[^\W\d]\w*)
  | (?P<mark>\^\^|[.;,\[\]()])
""", re.X | re.S)
ESCAPES = {"t": "\t", "b": "\b", "n": "\n", "r": "\r", "f": "\f", '"': '"', "'": "'", "\\": "\\"}


class Node(NamedTuple):
    """What a statement is about or leads to: a thing by its name, or a value."""

    name: str = ""
    value: Any = None
    datatype: str = ""
    raw: str = ""  # a text as it was written, its escapes not read


Triple = Tuple[Node, str, Node]


class Reader:
    """Reads a document into what it says. Names come out short, as an `Ontology` calls things."""

    def __init__(self, document: str, prefixes: Dict[str, str]):
        self.document, self.place, self.unnamed = document, 0, 0
        self.prefixes: Dict[str, str] = {}
        self.known = prefixes
        self.said: List[Triple] = []
        self.kind, self.written, self.begins = "", "", 0
        self.step()

    # ── one token after another ─────────────────────────────────────────────

    def step(self) -> None:
        while self.place < len(self.document):
            found = TOKEN.match(self.document, self.place)
            if found is None:
                raise self.wrong(f"cannot read {self.document[self.place:self.place + 30]!r}", self.place)
            self.begins, self.place = self.place, found.end()
            if found.lastgroup != "space":
                self.kind, self.written = found.lastgroup, found.group()
                return
        self.kind, self.written, self.begins = "end", "the end", len(self.document)

    def wrong(self, what: str, place: int = -1) -> SyntaxError:
        line = self.document.count("\n", 0, self.begins if place < 0 else place) + 1
        return SyntaxError(f"line {line} of the Turtle: {what}")

    def take(self, mark: str) -> None:
        if self.written != mark or self.kind != "mark":
            raise self.wrong(f"expected {mark!r} and found {self.written!r}")
        self.step()

    def at(self, mark: str) -> bool:
        return self.kind == "mark" and self.written == mark

    # ── the document ────────────────────────────────────────────────────────

    def read(self) -> List[Triple]:
        while self.kind != "end":
            if self.kind == "directive":
                self.directive()
                continue
            subject = self.node()
            if not self.at("."):
                self.statements(subject)
            self.take(".")
        return self.said

    def directive(self) -> None:
        is_prefix, is_marked = "prefix" in self.written.lower(), self.written.startswith("@")
        self.step()
        prefix = ""
        if is_prefix:
            prefix = self.written[:-1]
            self.step()
        if self.kind != "iri":
            raise self.wrong(f"expected an address in <> and found {self.written!r}")
        self.prefixes[prefix if is_prefix else "@base"] = self.written[1:-1]
        self.step()
        if is_marked:
            self.take(".")

    def statements(self, subject: Node) -> None:
        while True:
            verb = "rdf:type" if self.kind == "word" and self.written == "a" else ""
            if verb:
                self.step()
            else:
                if self.kind not in ("name", "iri"):
                    raise self.wrong(f"expected the name of a property and found {self.written!r}")
                verb = self.node().name
            while True:
                place = len(self.said)
                self.said.insert(place, (subject, verb, self.node()))
                if not self.at(","):
                    break
                self.step()
            while self.at(";"):
                self.step()
            if self.at(".") or self.at("]"):
                return
            if self.document[:self.begins].rstrip()[-1:] != ";":
                raise self.wrong(f"expected ; or . or , and found {self.written!r}")

    def node(self) -> Node:
        kind, written = self.kind, self.written
        if self.at("["):
            self.step()
            self.unnamed += 1
            made = Node(f"_:{self.unnamed}")
            if not self.at("]"):
                self.statements(made)
            self.take("]")
            return made
        if self.at("("):
            self.step()
            held = []
            while not self.at(")"):
                one = self.node()
                held.append(one.name or one.value)
            self.step()
            return Node(value=held, datatype="rdf:JSON")
        self.step()
        if kind == "name":
            return Node(self.called(written))
        if kind == "iri":
            base = self.prefixes.get("@base", "")
            return Node(written[1:-1] if ":" in written or not base else base + written[1:-1])
        if kind == "number":
            whole = re.fullmatch(r"[+-]?\d+", written)
            return Node(value=int(written) if whole else float(written), datatype="number")
        if kind == "word" and written in ("true", "false", "True", "False"):
            return Node(value=written.lower() == "true", datatype="boolean")
        if kind in ("text", "long"):
            raw = written[3:-3] if kind == "long" else written[1:-1]
            datatype = ""
            if self.kind == "lang":
                self.step()
            elif self.at("^^"):
                self.step()
                datatype = self.node().name
            return Node(value=self.unescaped(raw), datatype=datatype, raw=raw)
        raise self.wrong(f"expected a name, a text, a number or [ and found {written!r}")

    def called(self, written: str) -> str:
        prefix, _, rest = written.partition(":")
        if prefix == "_":
            return f"_:{rest}"
        if prefix in self.prefixes:
            stands_for = self.prefixes[prefix]
            same = next((name for name, meant in self.known.items() if meant == stands_for), None)
            return rest if not prefix else f"{same}:{rest}" if same else f"{prefix}:{rest}" if prefix in self.known \
                else stands_for + rest
        if prefix and prefix not in self.known:
            raise self.wrong(f"nothing says what the prefix {prefix}: stands for")
        return f"{prefix}:{rest}" if prefix else rest

    def unescaped(self, raw: str) -> str:
        def meant(found: re.Match) -> str:
            if found.group(1):
                return chr(int(found.group(1)[1:], 16))
            return ESCAPES.get(found.group(2), found.group())

        return re.sub(r"\\(?:(u[0-9A-Fa-f]{4}|U[0-9A-Fa-f]{8})|(.))", meant, raw, flags=re.S)


# ── what it says, as axioms ─────────────────────────────────────────────────

KINDS = {"owl:Class": "Class", "rdfs:Class": "Class", "owl:DatatypeProperty": "DataProperty",
         "owl:ObjectProperty": "ObjectProperty", "owl:NamedIndividual": "NamedIndividual"}


def into(ontology: Any, document: str) -> None:
    """Say in an ontology everything a Turtle document says."""
    reader = Reader(document, ontology.prefixes)
    said = reader.read()
    for prefix, stands_for in reader.prefixes.items():
        if prefix and prefix != "@base":
            ontology.prefixes.setdefault(prefix, stands_for)
    names = _names(said)
    for subject, verb, held in said:
        if not subject.name:
            raise ValueError(f"a value cannot be said to have {verb}")
        about, other = names.get(subject.name, subject.name), names.get(held.name, held.name)
        if verb == "rdf:type" and other in KINDS:
            ontology.declare(KINDS[other], about)
        elif verb == "rdf:type" and other == "owl:Ontology":
            continue
        elif verb == "rdf:type":
            ontology.is_a(about, _named(other, verb, held))
        elif verb == "rdfs:subClassOf":
            if held.name.startswith("_:"):
                raise ValueError(f"{about} is put under a class with no name; state its fields as t:FieldPiece pieces")
            ontology.subclass(about, _named(other, verb, held))
        elif verb in ("rdfs:label", "rdfs:comment", "rdfs:domain", "rdfs:range"):
            raise ValueError(f"{about} is said to have {verb}; state a class by its t:class_description and t:pieces")
        elif other:
            ontology.relation(about, verb, other)
        else:
            ontology.add(_value(ontology, about, verb, held))


def _named(other: str, verb: str, held: Node) -> str:
    if not other:
        raise ValueError(f"{verb} must lead to a class, not to {held.value!r}")
    return other


def _names(said: List[Triple]) -> Dict[str, str]:
    """A name for each thing written without one: what holds it, and what it says it is called."""
    names: Dict[str, str] = {}
    taken: Dict[str, int] = {}
    called = {subject.name: str(held.value) for subject, verb, held in said if verb == "t:name"}
    for subject, _, held in said:
        if held.name.startswith("_:") and held.name not in names:
            name = f"{names.get(subject.name, subject.name)}.{called.get(held.name, 'code')}"
            taken[name] = taken.get(name, 0) + 1
            names[held.name] = name if taken[name] == 1 else f"{name}-{taken[name]}"
    return names


def _value(ontology: Any, about: str, verb: str, held: Node) -> Any:
    from .ontology import Axiom
    value = held.value
    if verb == "t:code" and held.raw and "\\" in held.raw and not _is_python(value) and _is_python(held.raw):
        value = held.raw  # code written as it runs, its own escapes meant for Python and not for Turtle
    literal = ontology.literal(value)
    if held.datatype not in ("", "number", "boolean", "rdf:JSON"):
        literal = literal._replace(attributes=(("datatypeIRI", ontology.full(held.datatype)),))
    elif held.datatype == "rdf:JSON" and isinstance(value, str):
        json.loads(value)
        literal = literal._replace(attributes=(("datatypeIRI", ontology.full("rdf:JSON")),))
    return Axiom("DataPropertyAssertion", children=(
        ontology.entity("DataProperty", verb), ontology.entity("NamedIndividual", about), literal))


def _is_python(code: str) -> bool:
    from .source import tidy
    try:
        ast.parse(tidy(code))
        return True
    except SyntaxError:
        return False
