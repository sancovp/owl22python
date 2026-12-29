"""The parts a class is made of, each a pydantic stack core piece that renders its own Python."""
from __future__ import annotations

import ast
import copy
from typing import Any, Callable, Dict, List, Optional, Tuple

from pydantic import Field, PrivateAttr, field_validator
from pydantic_stack_core import RenderablePiece

from . import source as text
from .source import Unwritable


class Piece(RenderablePiece):
    """One part of a class or a module."""

    comment: str = Field(default="", description="The comment lines that stand above it")

    def _commented(self, written: str) -> str:
        return f"{self.comment}\n{written}" if self.comment else written

    def needs(self) -> List[str]:
        """The outside names this part reads that only an import can bring in."""
        return []

    def own_copy(self) -> Any:
        """A copy whose lists are its own; a value it holds and a function it runs stay the same ones."""
        made = self.model_copy()
        for name in type(self).model_fields:
            if name != "value":
                setattr(made, name, copy.copy(getattr(self, name)))
        return made


class CodePiece(Piece):
    """Python that is neither a field nor a method: a setting, an assignment, an import."""

    code: str = Field(description="The Python, as it stands in the class or the module")

    def render(self) -> str:
        return self._commented(text.tidy(self.code))


class MethodPiece(Piece):
    """One method: its signature, its description and its own code."""

    name: str = Field(description="What it is called by")
    parameters: List[str] = Field(default_factory=lambda: ["self", "*args", "**kwargs"],
                                  description="Each parameter as written in the signature, self included")
    return_type: str = Field(default="", description="The type it returns")
    description: str = Field(default="", description="Its docstring")
    decorators: List[str] = Field(default_factory=list, description="Each decorator without its @")
    is_async: bool = Field(default=False, description="Whether it is awaited")
    code: str = Field(default="", description="The body, without the signature")

    _given: Optional[Callable] = PrivateAttr(default=None)
    _given_as: Optional[Tuple] = PrivateAttr(default=None)
    _needs: List[str] = PrivateAttr(default_factory=list)
    _built: Any = PrivateAttr(default=None)
    _built_as: Optional[Tuple] = PrivateAttr(default=None)

    @field_validator("name")
    @classmethod
    def _named(cls, name: str) -> str:
        return text.as_name(name, "a method")

    @classmethod
    def from_python(cls, source: str, name: Optional[str] = None, line: Optional[int] = None) -> MethodPiece:
        """One function of a Python file, its parameters as written: the one named, on the line given, or the first.

        A line is the one the `def` keyword stands on; without one, only the file's top is looked at.
        """
        node = text.definition_in(source, (ast.FunctionDef, ast.AsyncFunctionDef), "function", name, line)
        return cls(**text.function_parts(node, source))

    @classmethod
    def from_function(cls, name: str, function: Callable, **stated: Any) -> MethodPiece:
        """A method made from a running function, which keeps running as it is; its code is read from its source."""
        piece = cls(name=name, **{key: value for key, value in stated.items() if value})
        piece._given = function
        try:
            parts = text.callable_parts(function)
        except Unwritable:
            parts = {"needs": []}
        piece._needs = parts.pop("needs")
        for key, value in parts.items():
            if key not in ("name", "decorators") and not stated.get(key):
                setattr(piece, key, value)
        piece._given_as = piece._runs_as()
        return piece

    def _runs_as(self) -> Tuple:
        """What decides how it runs."""
        return (self.name, tuple(self.parameters), self.return_type, tuple(self.decorators), self.is_async, self.code)

    def _is_as_given(self) -> bool:
        return self._given is not None and self._given_as == self._runs_as()

    @classmethod
    def from_spec(cls, spec: Dict[str, Any]) -> MethodPiece:
        """A method from a dictionary: its code under `code` or `func`, or a function under `func`."""
        name = spec.get("name")
        if not name:
            raise ValueError("a method needs a 'name'")
        stated = {"description": text.described(spec.get("description")),
                  "return_type": text.type_text(spec.get("return_type")),
                  "decorators": list(spec.get("decorators") or []), "is_async": bool(spec.get("is_async")),
                  "comment": spec.get("comment") or ""}
        is_static = "staticmethod" in stated["decorators"]
        parameters = list(spec.get("parameters") or [])
        body = spec.get("code") or spec.get("func")
        if callable(body):
            return cls.from_function(name, body, parameters=parameters, **stated)
        if not isinstance(body, str):
            raise ValueError(f"the method {name} needs its code, as text or as a function")
        first = parameters[0].split(":")[0].strip() if parameters else ""
        if first not in ("self", "cls") and not is_static:
            owner = "cls" if "classmethod" in stated["decorators"] else "self"
            parameters = [owner, *(parameters or ["*args", "**kwargs"])]
        elif is_static and spec.get("parameters") is None:
            parameters = ["*args", "**kwargs"]
        body, said = text.without_docstring(text.tidy(body, f"the method {name}"))
        stated["description"] = stated["description"] or said
        return cls(name=name, code=body, parameters=parameters, **stated)

    def needs(self) -> List[str]:
        return list(self._needs) if self._is_as_given() else []

    def render(self) -> str:
        if not self.code:
            if self._given is None:
                raise Unwritable(f"the method {self.name} has no code")
            text.callable_parts(self._given)
        arrow = f" -> {self.return_type}" if self.return_type else ""
        lines = [f"@{decorator}" for decorator in self.decorators]
        lines.append(f"{'async ' if self.is_async else ''}def {self.name}({', '.join(self.parameters)}){arrow}:")
        body = text.tidy(self.code, f"the method {self.name}")
        lines.append(text.indent(f"{text.docstring(self.description)}\n{body}" if self.description else body))
        return self._commented("\n".join(lines))

    def function(self, names: Optional[Dict[str, Any]] = None) -> Any:
        """The method as it runs: the function it was made from while nothing of it is changed, else its code."""
        if self._is_as_given():
            return self._given
        if self._built is None or self._built_as != self._runs_as():
            source = self.render()
            prelude = text.prelude_for(text.names_outside(source) - set(names or {}))
            self._built = text.run(f"{prelude}\n\n\n{source}", self.name, names)[self.name]
            self._built_as = self._runs_as()
        return self._built


class FieldPiece(Piece):
    """One attribute: its type, its default and the pydantic settings that govern it, or the code that computes it."""

    name: str = Field(description="What it is called by")
    type: str = Field(default="", description="Its type as written in an annotation")
    description: str = Field(default="", description="What it holds")
    required: bool = Field(default=False, description="Whether every object must be given one")
    code: str = Field(default="", description="The default as a Python expression; for a computed one, its body")
    value: Any = Field(default=None, description="The default as a value, when it is held and not written")
    options: Dict[str, str] = Field(default_factory=dict,
                                    description="Further settings of pydantic's Field, each an expression")
    computed: bool = Field(default=False, description="Whether it is worked out each time it is read")
    parameters: List[str] = Field(default_factory=lambda: ["self"], description="What a computed one's body is given")
    dependencies: List[str] = Field(default_factory=list, description="The attributes a computed one reads")

    _given_as: Optional[Tuple] = PrivateAttr(default=None)
    _needs: List[str] = PrivateAttr(default_factory=list)
    _method: Optional[MethodPiece] = PrivateAttr(default=None)

    @field_validator("name")
    @classmethod
    def _named(cls, name: str) -> str:
        return text.as_name(name, "an attribute")

    @classmethod
    def from_spec(cls, spec: Dict[str, Any]) -> FieldPiece:
        """An attribute from a dictionary: its default under `value` or, as an expression, under `code`."""
        name = spec.get("name")
        if not name:
            raise ValueError("an attribute needs a 'name'")
        value, body = spec.get("value"), spec.get("code") or ""
        stated = {"description": text.described(spec.get("description")),
                  "type": text.type_text(spec.get("type")), "required": bool(spec.get("required")),
                  "options": dict(spec.get("options") or {}), "computed": bool(spec.get("computed")),
                  "dependencies": list(spec.get("dependencies") or []), "comment": spec.get("comment") or ""}
        if spec.get("parameters"):
            stated["parameters"] = list(spec["parameters"])
        if stated["computed"] and isinstance(value, str) and not body:
            body, value = value, None
        if stated["computed"] and callable(value):
            piece = cls(name=name, value=value, **stated)
            try:
                parts = text.callable_parts(value)
                piece._needs, piece.code, piece.parameters = parts["needs"], parts["code"], parts["parameters"]
            except Unwritable:
                pass
            piece._given_as = piece._computes_as()
            return piece
        if not stated["type"] and not stated["computed"]:
            stated["type"] = "Any" if value is None or callable(value) else type(value).__name__
        return cls(name=name, value=value, code=text.tidy(body, f"the attribute {name}") if body else "", **stated)

    def _computes_as(self) -> Tuple:
        """What decides how a computed one is worked out."""
        return (tuple(self.parameters), self.code)

    def needs(self) -> List[str]:
        return list(self._needs) if self._given_as == self._computes_as() else []

    def reads(self) -> List[str]:
        """The attributes a computed one reads: those stated, or those its code asks its object for."""
        if self.dependencies or not self.computed or not self.code or not self.parameters:
            return list(self.dependencies)
        owner = self.parameters[0].split(":")[0].strip()
        return sorted({node.attr for node in ast.walk(ast.parse(self.code)) if isinstance(node, ast.Attribute)
                       and isinstance(node.value, ast.Name) and node.value.id == owner})

    def has_default(self) -> bool:
        """Whether an object that is given none starts with one written here."""
        return not self.required and not self.computed and "default_factory" not in self.options

    def default(self) -> str:
        """The default as a Python expression. Raises Unwritable when the value it holds has none."""
        if self.code:
            return self.code
        written = text.literal(self.value)
        if written is None:
            raise Unwritable(f"the attribute {self.name} holds a {type(self.value).__name__}, which has no written "
                             f"form; give its default as code")
        return written

    def as_method(self) -> MethodPiece:
        """A computed attribute as the property that works it out."""
        if not self.code and callable(self.value):
            text.callable_parts(self.value)
        return MethodPiece(name=self.name, parameters=self.parameters, return_type=self.type, code=self.code,
                           description=self.description, decorators=["property"], comment=self.comment)

    def render(self) -> str:
        if self.computed:
            return self.as_method().render()
        settings = [f"{key}={expression}" for key, expression in self.options.items()]
        if self.description:
            settings.append(f"description={self.description!r}")
        if settings:
            default = f" = Field({', '.join(([f'default={self.default()}'] if self.has_default() else []) + settings)})"
        else:
            default = f" = {self.default()}" if self.has_default() else ""
        return self._commented(f"{self.name}: {self.type or 'Any'}{default}")

    def compute(self, owner: Any, names: Optional[Dict[str, Any]] = None) -> Any:
        """What a computed attribute is for `owner` now."""
        if callable(self.value) and (not self.code or self._given_as == self._computes_as()):
            return self.value(owner)
        if self._method is None or (tuple(self._method.parameters), self._method.code) != self._computes_as():
            self._method = self.as_method()
            self._method.decorators = []
        return self._method.function(names)(owner)

    def current(self, names: Optional[Dict[str, Any]] = None) -> Any:
        """The default as a value: the one it holds, or its expression worked out among `names`."""
        if "default_factory" in self.options:
            expression = f"({self.options['default_factory']})()"
        elif self.code:
            expression = self.code
        else:
            return self.value
        prelude = text.prelude_for(text.names_outside(f"({expression})") - set(names or {}))
        found = text.run(f"{prelude}\n\nvalue = (\n{expression}\n)", self.name, names)["value"]
        return found.get_default(call_default_factory=True) if hasattr(found, "get_default") else found
