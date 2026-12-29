"""TemplatedClass — a class held as a stack of pieces, changed while it runs, written out, read back and built."""
from __future__ import annotations

import ast
import copy
import inspect
import os
import sys
from typing import Any, Callable, Dict, List, Optional

from pydantic import Field, PrivateAttr, field_validator
from pydantic_stack_core import MetaStack, RenderablePiece

from . import source as text
from .pieces import CodePiece, FieldPiece, MethodPiece, Piece
from .source import Unwritable
from .template_mixins import TemplateAttributeMixin, TemplateMethodMixin


class TemplatedObject(TemplateAttributeMixin, TemplateMethodMixin, RenderablePiece):
    """What a built class stands on: a typed piece that can be given more attributes and methods while it runs."""

    def render(self) -> str:
        """The text its sequence makes; without one, the object as an OWL individual."""
        if self.get_template_sequence():
            return self.execute_template_sequence()
        from .owl22python import individual_text
        return individual_text(self)


class TemplatedClass(MetaStack, RenderablePiece, TemplateAttributeMixin, TemplateMethodMixin):
    """The definition of a class: every part of it a field or a piece that can be read and changed.

    The definition never takes on the names of the class it describes, so a class may define any name. What an
    object of the class would answer can still be asked of the definition, when the definition has nothing of its
    own by that name.
    """

    class_name: str = Field(description="What the class is called")
    class_description: str = Field(default="", description="Its docstring")
    base_classes: List[str] = Field(default_factory=lambda: ["TemplatedObject"],
                                    description="What it inherits from, each an expression, in order")
    keywords: Dict[str, str] = Field(default_factory=dict,
                                     description="The keywords beside its bases, each an expression")
    decorators: List[str] = Field(default_factory=list, description="Each decorator without its @")
    imports: List[str] = Field(default_factory=list,
                               description="The lines its code needs above it, beyond the prelude's names")
    comment: str = Field(default="", description="The comment lines that stand above it")
    template_sequence: List[str] = Field(default_factory=list,
                                         description="The methods that make an object's text, in order")
    separator: str = Field(default="\n\n", description="What stands between one piece and the next")

    _example: Any = PrivateAttr(default=None)
    _example_source: str = PrivateAttr(default="")

    @field_validator("class_name")
    @classmethod
    def _named(cls, name: str) -> str:
        return text.as_name(name, "a class")

    def __init__(self, **data: Any):
        parts = {name: data.pop(name) for name in ("attributes", "methods", "template_sequence") if name in data}
        data["class_description"] = text.described(data.get("class_description"))
        super().__init__(**data)
        self.configure_from_dict(parts)

    # ── the definition as a stack ───────────────────────────────────────────

    def template_stack(self) -> MetaStack:
        """The definition is its own stack."""
        return self

    def _attach_attribute(self, piece: FieldPiece) -> None:
        try:
            piece.value = copy.deepcopy(piece.value)
        except Exception:  # a value that cannot be copied is held as it is
            pass
        self.put_piece(piece)

    def _attach_method(self, piece: MethodPiece) -> None:
        self.put_piece(piece)

    def set_template_sequence(self, sequence: List[str]) -> None:
        """Set the order. Each name is checked against the whole class, its bases included, when it is built."""
        self.template_sequence = list(sequence)

    def own_copy(self) -> TemplatedClass:
        """A copy whose pieces are its own."""
        return self.model_copy()

    def __copy__(self) -> TemplatedClass:
        stated = {name: copy.copy(value) for name, value in self._stated().items()}
        return type(self)(**stated, pieces=[piece.own_copy() for piece in self.pieces])

    def __deepcopy__(self, memo: Optional[Dict[int, Any]] = None) -> TemplatedClass:
        return self.__copy__()

    def _stated(self) -> Dict[str, Any]:
        return {name: getattr(self, name) for name in type(self).model_fields if name != "pieces"}

    # ── an object of the class, asked through the definition ────────────────

    def example(self) -> Any:
        """An object of the class as the definition states it now, the same one until the definition changes.

        It is made with nothing given, so a required field of it is not there to ask for.
        """
        written = self.to_python()
        if self._example is None or written != self._example_source:
            made = self.to_class()
            lacks = any(isinstance(piece, FieldPiece) and piece.required for piece in self.pieces)
            self._example = made.model_construct() if lacks and hasattr(made, "model_construct") else made()
            self._example_source = written
        return self._example

    def __getattr__(self, name: str) -> Any:
        held = self.__dict__.get("pieces", [])
        if not name.startswith("_") and any(getattr(piece, "name", None) == name for piece in held):
            return getattr(self.example(), name)
        return super().__getattr__(name)

    def get_attribute(self, name: str) -> Any:
        """What the attribute is for an object of the class."""
        return getattr(self.example(), name)

    def get_method(self, name: str) -> Callable:
        """The method of an object of the class, ready to call."""
        return self.example().get_method(name)

    def execute_template_sequence(self) -> str:
        """The text an object of the class makes."""
        return self.example().execute_template_sequence()

    # ── as data ─────────────────────────────────────────────────────────────

    def configure_from_dict(self, config: Dict[str, Any]) -> None:
        """Change the definition from a dictionary; what the dictionary does not name stays."""
        for name in self._stated():
            if config.get(name) is not None:
                value = config[name]
                setattr(self, name, text.described(value) if name == "class_description" else copy.copy(value))
        if config.get("pieces") is not None:
            self.pieces = [_piece_from(part) for part in config["pieces"]]
        for name, spec in (config.get("attributes") or {}).items():
            is_spec = isinstance(spec, dict) and spec and set(spec) <= {"kind", *FieldPiece.model_fields}
            self.add_attribute_from_dict({**(spec if is_spec else {"value": spec}), "name": name})
        for spec in config.get("methods") or []:
            self.add_method_from_dict(spec)

    @classmethod
    def from_dict(cls, config: Dict[str, Any]) -> TemplatedClass:
        """The definition a dictionary states."""
        made = cls(class_name=config["class_name"])
        made.configure_from_dict(config)
        return made

    def to_dict(self) -> Dict[str, Any]:
        """The definition as plain data. Raises Unwritable for a part that has no written form."""
        stated = {name: value for name, value in self._stated().items()
                  if name in ("class_name", "base_classes") or value and name != "separator"}
        return copy.deepcopy({**stated, "pieces": [_piece_data(piece) for piece in self.pieces]})

    # ── as Python ───────────────────────────────────────────────────────────

    def render(self) -> str:
        """The class as Python, without the imports it needs."""
        bases = list(self.base_classes) + [f"{key}={value}" for key, value in self.keywords.items()]
        head = [*([self.comment] if self.comment else []), *[f"@{decorator}" for decorator in self.decorators],
                f"class {self.class_name}{'(' + ', '.join(bases) + ')' if bases else ''}:"]
        body = [text.docstring(self.class_description)] if self.class_description else []
        if self.template_sequence:
            body.append(f"template_sequence: ClassVar[List[str]] = {self.template_sequence!r}")
        body += _spaced(self.pieces)
        return "\n".join(head) + "\n" + text.indent(self.separator.join(body) if body else "pass")

    def to_python(self) -> str:
        """The class as a Python file of its own."""
        written = self.render()
        stated = "\n".join(sorted(self.imports, key=lambda line: not line.startswith("from __future__")))
        given = text.names_bound(stated)
        for piece in self.pieces:
            lacking = set(piece.needs()) - given - set(text.PRELUDE) - {self.class_name}
            if lacking:
                raise Unwritable(f"{piece.name} reads {', '.join(sorted(lacking))}, which nothing in the "
                                 f"definition of {self.class_name} brings in; add its import to `imports`")
        prelude = text.prelude_for(text.names_outside(written) - given - {self.class_name})
        above = "\n".join(part for part in (stated, prelude) if part)
        return f"{above}\n\n\n{written}\n" if above else f"{written}\n"

    def to_class(self, names: Optional[Dict[str, Any]] = None) -> type:
        """Build the class from the Python it writes. `names` are the other classes and values it may use."""
        written = self.to_python()
        lacking = text.names_missing(written, set(names or {}))
        if lacking:
            raise Unwritable(f"{self.class_name} reads {', '.join(lacking)}, which nothing in its definition brings in; add "
                             f"the import to `imports`, or give it when the class is built")
        built = text.run(written, self.class_name, names, as_module=True)[self.class_name]
        for step in self.template_sequence:
            if not callable(getattr(built, step, None)):
                raise ValueError(f"Method {step} in the template sequence of {self.class_name} does not exist")
        built.__templated_class__ = self.own_copy()
        return built

    @classmethod
    def from_python(cls, source: str, class_name: Optional[str] = None, line: Optional[int] = None) -> TemplatedClass:
        """The definition of a class in a Python file: the one named, on the line given, or the first.

        A line is the one the `class` keyword stands on; without one, only the file's top is looked at.
        """
        node = text.definition_in(source, ast.ClassDef, "class", class_name, line)
        return _definition(cls, node, source, _imports_for(node, text.held(source).tree))

    @classmethod
    def from_class(cls, made: type) -> TemplatedClass:
        """The definition of a class that exists: the one it was built from, or the one its own source states."""
        if "__templated_class__" in vars(made):
            return made.__templated_class__.own_copy()
        module = sys.modules.get(made.__module__)
        try:
            path = inspect.getsourcefile(module)
        except TypeError:
            path = None
        if path is None:
            raise Unwritable(f"{made.__qualname__} is of {made.__module__}, which has no Python source to read")
        with open(path, encoding="utf-8") as file:
            source = text.named_in_full(file.read(), module.__package__ or "")
        tree = ast.parse(source)
        node = next((part for part in tree.body
                     if isinstance(part, ast.ClassDef) and part.name == made.__qualname__), None)
        if node is None:
            raise Unwritable(f"{made.__qualname__} is not at the top level of {module.__name__}")
        return _definition(cls, node, source, _imports_for(node, tree, module))

    # ── as OWL ──────────────────────────────────────────────────────────────

    def to_owl(self, ontology: Any = None) -> Any:
        """State the class whole in an ontology, a new one unless one is given, and return it."""
        from .ontology import Ontology
        from .owl22python import add_class
        into = Ontology() if ontology is None else ontology
        add_class(into, self)
        return into

    @classmethod
    def from_owl(cls, ontology: Any, class_name: str) -> TemplatedClass:
        """The definition an ontology, or an OWL/XML document, states of a class."""
        from .ontology import Ontology
        from .owl22python import read_class
        return read_class(Ontology.from_xml(ontology) if isinstance(ontology, str) else ontology, class_name)

    def generate_code_files(self, output_dir: str = "./generated") -> Dict[str, str]:
        """Write the class to a Python file in a folder and say where."""
        os.makedirs(output_dir, exist_ok=True)
        path = os.path.join(output_dir, f"{self.class_name.lower()}.py")
        with open(path, "w", encoding="utf-8") as file:
            file.write(self.to_python())
        return {"class_file": path}


# ── pieces to data and back ─────────────────────────────────────────────────

KINDS = {"field": FieldPiece, "method": MethodPiece, "code": CodePiece}


def _piece_data(piece: Piece) -> Dict[str, Any]:
    """A piece as plain data: its kind, and what differs from that kind's defaults."""
    piece.render()
    kind = next(name for name, made in KINDS.items() if isinstance(piece, made))
    defaults = {name: field.get_default(call_default_factory=True) for name, field in type(piece).model_fields.items()}
    data = {name: getattr(piece, name) for name in defaults
            if name != "value" and getattr(piece, name) != defaults[name]}
    if isinstance(piece, FieldPiece) and piece.has_default():
        data["code"] = piece.default()
    return {"kind": kind, **data}


def _piece_from(part: Any) -> Piece:
    if isinstance(part, RenderablePiece):
        return part
    stated = {name: value for name, value in part.items() if name != "kind"}
    return KINDS[part["kind"]](**stated)


# ── Python to pieces ────────────────────────────────────────────────────────

def _spaced(pieces: List[Piece]) -> List[str]:
    """The pieces as Python, plain fields and settings that follow one another kept together."""
    written: List[str] = []
    joined = False
    for piece in pieces:
        loose = isinstance(piece, CodePiece) or isinstance(piece, FieldPiece) and not piece.computed
        if loose and joined:
            written[-1] += "\n" + piece.render()
        else:
            written.append(piece.render())
        joined = loose
    return written


def _definition(made: type, node: ast.ClassDef, source: str, imports: List[str]) -> TemplatedClass:
    """A `class` statement as a definition."""
    def said(part: ast.AST) -> str:
        return text.expression_code(part, source)

    definition = made(class_name=node.name, class_description=ast.get_docstring(node) or "", imports=imports,
                      base_classes=[said(base) for base in node.bases],
                      keywords={word.arg: said(word.value) for word in node.keywords},
                      decorators=[said(part) for part in node.decorator_list],
                      comment=text.comment_above(node, text.held(source).lines))
    for part in node.body[0 if ast.get_docstring(node, clean=False) is None else 1:]:
        if _is_sequence(part):
            definition.template_sequence = ast.literal_eval(part.value)
        elif not isinstance(part, ast.Pass) or "#" in text.statement_code(part, source):
            definition.pieces.append(_piece_of(part, source))
    return definition


def _is_sequence(part: ast.AST) -> bool:
    return isinstance(part, ast.AnnAssign) and getattr(part.target, "id", "") == "template_sequence" and \
        isinstance(part.value, ast.List) and all(isinstance(step, ast.Constant) for step in part.value.elts) and \
        ast.unparse(part.annotation).startswith("ClassVar")


def _piece_of(part: ast.AST, source: str) -> Piece:
    """One statement of a class body as a piece."""
    def said(node: ast.AST) -> str:
        return text.expression_code(node, source)

    comment = text.comment_above(part, text.held(source).lines)
    if isinstance(part, (ast.FunctionDef, ast.AsyncFunctionDef)):
        parts = text.function_parts(part, source)
        if parts["decorators"] == ["property"]:
            return FieldPiece(name=parts["name"], type=parts["return_type"], description=parts["description"],
                              code=parts["code"], computed=True, parameters=parts["parameters"], comment=comment)
        return MethodPiece(**parts)
    if isinstance(part, ast.AnnAssign) and isinstance(part.target, ast.Name) and part.simple:
        stated = {"name": part.target.id, "type": said(part.annotation),
                  "comment": comment or text.comment_beside(part, text.held(source).lines)}
        call = part.value
        if not (isinstance(call, ast.Call) and getattr(call.func, "id", "") == "Field"
                and len(call.args) <= 1 and all(word.arg for word in call.keywords)):
            return FieldPiece(**stated, required=call is None, code=said(call) if call is not None else "")
        options = {word.arg: said(word.value) for word in call.keywords}
        described = next((word.value for word in call.keywords if word.arg == "description"), None)
        if isinstance(described, ast.Constant):
            stated["description"] = described.value
            options.pop("description")
        default = said(call.args[0]) if call.args else options.pop("default", "")
        required = default == "..." or not default and "default_factory" not in options
        return FieldPiece(**stated, required=required, options=options, code="" if required else default)
    return CodePiece(code=text.statement_code(part, source), comment=comment)


def _imports_for(node: ast.ClassDef, tree: ast.Module, module: Any = None) -> List[str]:
    """The lines that bring in what one class of a file uses.

    A name the file itself defines is imported from the file, when the module it is can be named.
    """
    used, lines = text.names_used(node) - {node.name}, []
    for part in tree.body:
        if isinstance(part, ast.ImportFrom) and part.module == "__future__":
            lines.append(ast.unparse(part))
        elif isinstance(part, (ast.Import, ast.ImportFrom)):
            names = [alias for alias in part.names if (alias.asname or alias.name).split(".")[0] in used]
            if names:
                kept = copy.copy(part)
                kept.names = names
                lines.append(ast.unparse(kept))
                used -= {(alias.asname or alias.name).split(".")[0] for alias in names}
        elif module is not None:
            own = sorted(used & text.names_bound(ast.unparse(part)))
            if own:
                lines.append(f"from {module.__name__} import {', '.join(own)}")
                used -= set(own)
    return lines
