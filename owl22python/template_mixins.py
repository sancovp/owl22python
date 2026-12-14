"""The two mixins that give any object attributes and methods while it runs, each held as a piece of its own."""
from __future__ import annotations

import copy
from typing import Any, Callable, Dict, List, Optional, Type

from pydantic_stack_core import MetaStack

from .pieces import FieldPiece, MethodPiece, Piece


_NOTHING = object()


class OwnPiece:
    """What a class holds for a name some object of it was given: a look at whether this object has a piece of it.

    An object with none gets what the class had by that name before.
    """

    def __init__(self, name: str, before: Any = _NOTHING):
        self.name, self.before = name, before

    def __get__(self, owner: Any, kind: Optional[type] = None) -> Any:
        piece = None if owner is None else owner.template_piece(self.name)
        if isinstance(piece, MethodPiece):
            return piece.function(owner.template_names()).__get__(owner, kind)
        if isinstance(piece, FieldPiece) and piece.computed:
            return piece.compute(owner, owner.template_names())
        if self.before is not _NOTHING:
            return self.before.__get__(owner, kind) if hasattr(self.before, "__get__") else self.before
        if owner is None:
            return self
        raise AttributeError(f"{type(owner).__name__!r} object has no attribute {self.name!r}")


class TemplateMixin:
    """An object's own stack of pieces. Nothing here is shared between objects, a copy and its original among them."""

    def __init_subclass__(cls, **stated: Any) -> None:
        super().__init_subclass__(**stated)
        for name in ("__copy__", "__deepcopy__"):
            holder = next(above for above in cls.__mro__ if name in vars(above))
            if not issubclass(holder, TemplateMixin):
                setattr(cls, name, vars(TemplateMixin)[name])

    def __copy__(self) -> Any:
        made = self._copied("__copy__")
        made.__dict__.pop("_template_stack", None)
        return made._given(self)

    def __deepcopy__(self, memo: Optional[Dict[int, Any]] = None) -> Any:
        made = self._copied("__copy__")
        made.__dict__.pop("_template_stack", None)
        return made._copied("__deepcopy__", memo)._given(self)

    def _copied(self, how: str, *memo: Any) -> Any:
        """A copy as the class would make it if it knew nothing of pieces."""
        holder = next((above for above in type(self).__mro__
                       if how in vars(above) and not issubclass(above, TemplateMixin)), None)
        if holder is not None:
            return vars(holder)[how](self, *memo)
        made = type(self).__new__(type(self))
        made.__dict__.update(copy.deepcopy(self.__dict__, *memo) if how == "__deepcopy__" else self.__dict__)
        return made

    def _given(self, other: Any) -> Any:
        """This copy with pieces of its own like the other's. What the attributes hold is already here."""
        for piece in other.template_stack().pieces:
            own = piece.own_copy()
            if isinstance(own, FieldPiece) and not own.code and own.name in self.__dict__:
                own.value = self.__dict__[own.name]
            self.template_stack().pieces.append(own)
        for name in ("template_sequence", "_format_logic"):
            if name in self.__dict__:
                self.__dict__[name] = copy.copy(self.__dict__[name])
        return self

    def template_stack(self) -> MetaStack:
        """The stack that holds this object's pieces, made the first time it is asked for."""
        return self.__dict__.setdefault("_template_stack", MetaStack(separator="\n\n"))

    def template_names(self) -> Dict[str, Any]:
        """The names this object's code may use beyond the prelude's."""
        return {}

    def template_piece(self, name: str, kind: type = Piece) -> Any:
        """This object's piece of that name, of that kind when one is asked for, or None."""
        return next((piece for piece in self.template_stack().pieces
                     if isinstance(piece, kind) and getattr(piece, "name", None) == name), None)

    def put_piece(self, piece: Piece) -> None:
        """Add a piece, in the place of the one that had its name."""
        pieces = self.template_stack().pieces
        name = getattr(piece, "name", None)
        for place, held in enumerate(pieces):
            if name is not None and getattr(held, "name", None) == name:
                pieces[place] = piece
                return
        pieces.append(piece)

    def _answer_by(self, piece: Piece) -> None:
        """Let this object be asked for a method or a computed attribute by its name."""
        kind = type(self)
        before = next((vars(above)[piece.name] for above in kind.__mro__ if piece.name in vars(above)), _NOTHING)
        if hasattr(type(before), "__set__") or piece.name in getattr(kind, "model_fields", {}):
            raise ValueError(f"{kind.__name__} already defines {piece.name}, so an object of it cannot replace it")
        if not isinstance(before, OwnPiece):
            setattr(kind, piece.name, OwnPiece(piece.name, before))
        self.__dict__.pop(piece.name, None)


class TemplateAttributeMixin(TemplateMixin):
    """Attributes added to one object while it runs, held or worked out."""

    def add_attribute(self, name: str, value: Any, type_annotation: Optional[Type] = None,
                      description: Optional[str] = None, computed: bool = False,
                      dependencies: Optional[List[str]] = None) -> None:
        """Give this object an attribute. A computed one takes a function, or its body as text, in place of a value."""
        self.add_attribute_from_dict({"name": name, "value": value, "type": type_annotation,
                                      "description": description, "computed": computed,
                                      "dependencies": dependencies})

    def add_attribute_from_dict(self, attr_dict: Dict[str, Any]) -> None:
        """Give this object an attribute from a dictionary that names it and says what it holds."""
        self._attach_attribute(FieldPiece.from_spec(attr_dict))

    def _attach_attribute(self, piece: FieldPiece) -> None:
        if piece.computed:
            self._answer_by(piece)
        elif not piece.required:
            self.__dict__[piece.name] = piece.current(self.template_names())
        self.put_piece(piece)

    def get_attribute(self, name: str) -> Any:
        """The attribute's value now."""
        piece = self.template_piece(name, FieldPiece)
        if piece is not None and piece.computed:
            return piece.compute(self, self.template_names())
        if name in self.__dict__:
            return self.__dict__[name]
        if isinstance(getattr(type(self), name, None), property):
            return getattr(self, name)
        raise AttributeError(f"Attribute {name} not found")

    def update_attribute(self, name: str, value: Any) -> None:
        """Change what an attribute this object already has holds."""
        piece = self.template_piece(name, FieldPiece)
        if piece is None:
            raise AttributeError(f"Cannot update non-existent attribute {name}")
        stated = {"type": piece.type, "description": piece.description, "computed": piece.computed,
                  "dependencies": piece.dependencies, "options": piece.options, "comment": piece.comment}
        self.add_attribute_from_dict({**stated, "name": name, "value": value})

    def get_all_attributes(self) -> Dict[str, FieldPiece]:
        """Every attribute this object was given, by name."""
        return {piece.name: piece for piece in self.template_stack().pieces if isinstance(piece, FieldPiece)}

    def get_dependencies(self, name: str) -> List[str]:
        """The attributes a computed one reads."""
        piece = self.template_piece(name, FieldPiece)
        return piece.reads() if piece is not None else []


class TemplateMethodMixin(TemplateMixin):
    """Methods added to one object while it runs, and the order in which they make its text."""

    def add_method(self, name: str, func: Callable, description: Optional[str] = None,
                   parameters: Optional[List[str]] = None, return_type: Optional[Type] = None,
                   add_to_sequence: bool = False) -> None:
        """Give this object a method, from a function or from its body as text."""
        self.add_method_from_dict({"name": name, "func": func, "description": description, "parameters": parameters,
                                   "return_type": return_type, "add_to_sequence": add_to_sequence})

    def add_method_from_dict(self, method_dict: Dict[str, Any]) -> None:
        """Give this object a method from a dictionary that names it and holds its code."""
        piece = MethodPiece.from_spec(method_dict)
        self._attach_method(piece)
        if method_dict.get("add_to_sequence") and piece.name not in self.get_template_sequence():
            self.__dict__["template_sequence"] = [*self.get_template_sequence(), piece.name]

    def _attach_method(self, piece: MethodPiece) -> None:
        self._answer_by(piece)
        self.put_piece(piece)

    def get_method(self, name: str) -> Callable:
        """The method, ready to call."""
        held = getattr(self, name, None)
        if not callable(held):
            raise AttributeError(f"Method {name} not found")
        return held

    def get_all_methods(self) -> Dict[str, MethodPiece]:
        """Every method this object was given, by name."""
        return {piece.name: piece for piece in self.template_stack().pieces if isinstance(piece, MethodPiece)}

    def get_template_sequence(self) -> List[str]:
        """The names of the methods that make this object's text, in order."""
        own = self.__dict__.get("template_sequence")
        return list(getattr(type(self), "template_sequence", []) if own is None else own)

    def set_template_sequence(self, sequence: List[str]) -> None:
        """Set the order. A name that is no method of this object is refused."""
        for name in sequence:
            if not callable(getattr(self, name, None)):
                raise ValueError(f"Method {name} in template sequence does not exist")
        self.__dict__["template_sequence"] = list(sequence)

    def execute_template_sequence(self) -> str:
        """Run the sequence and join what each step returns; a step that returns nothing adds nothing."""
        results = []
        for name in self.get_template_sequence():
            result = self.get_method(name)()
            if result is not None and not isinstance(result, str):
                raise TypeError(f"the step {name} gave a {type(result).__name__}, and a step gives text or nothing")
            results.append(result)
        return "\n\n".join(result for result in results if result)

    def from_dict_to_method(self, method_dict: Dict[str, Any]) -> Callable:
        """The function a dictionary's `code` makes, added to nothing."""
        spec = {"name": "generated_func", "parameters": ["self"], **method_dict}
        return MethodPiece.from_spec(spec).function(self.template_names())

    def get_format_logic(self, format_type: str) -> str:
        """The formatting this object keeps for that kind of text."""
        return self.__dict__.get("_format_logic", {}).get(format_type, "")

    def set_format_logic(self, format_type: str, logic: str) -> None:
        """Keep formatting for a kind of text on this object."""
        self.__dict__.setdefault("_format_logic", {})[format_type] = logic

    def generate_template_methods(self, base_name: str, sections: List[str]) -> None:
        """Give this object a `format_<section>` for each section it lacks one for, and `to_<base_name>_template`."""
        for section in sections:
            self._add_missing(f"format_{section}", f"""
                found = [str(getattr(self, '{section}'))] if hasattr(self, '{section}') else []
                for name in dir(self):
                    if name.startswith('{section}_') and not name.endswith('_formatter') and hasattr(self, name):
                        found.append(str(getattr(self, name)))
                return "\\n".join(found)
                """, f"Format the {section} section of the {base_name} template")
        self._add_missing(f"to_{base_name}_template", f"""
            found = [self.get_method(f"format_{{section}}")() for section in {list(sections)}]
            return "\\n\\n".join(part for part in found if part)
            """, f"Generate the complete {base_name} template", add_to_sequence=True)

    def _add_missing(self, name: str, code: str, description: str, add_to_sequence: bool = False) -> None:
        if self.template_piece(name, MethodPiece) is None and not hasattr(self, name):
            self.add_method_from_dict({"name": name, "parameters": ["self"], "func": code,
                                       "description": description, "add_to_sequence": add_to_sequence})
