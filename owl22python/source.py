"""Python code held as text: shaping it, reading it back from functions and classes, and running it."""
from __future__ import annotations

import __future__

import ast
import builtins
import copy
import dis
import functools
import hashlib
import inspect
import io
import itertools
import keyword
import linecache
import re
import sys
import textwrap
import tokenize
import types
import typing
from typing import Any, Callable, Dict, FrozenSet, Iterator, List, Optional, Set, Tuple

INDENT = "    "

# The names every templated body may use without importing them, and the line that brings each one in.
PRELUDE: Dict[str, str] = {
    **{name: "typing" for name in (
        "Any", "Callable", "ClassVar", "Dict", "List", "Optional", "Set", "Tuple", "Type", "Union")},
    **{name: "pydantic" for name in ("BaseModel", "ConfigDict", "Field", "PrivateAttr")},
    **{name: "pydantic_stack_core" for name in ("MetaStack", "RenderablePiece")},
    **{name: "owl22python" for name in (
        "TemplateAttributeMixin", "TemplateMethodMixin", "TemplatedClass", "TemplatedObject")},
    **{name: "" for name in ("inspect", "json", "re")},
}


class Unwritable(ValueError):
    """A part that runs but has no written form, with the reason."""


# ── a file held as text ─────────────────────────────────────────────────────

class _Held:
    """What is worked out from a file's whole text, each once however many of its parts are then read."""

    def __init__(self, source: str):
        self.source = source

    @functools.cached_property
    def tree(self) -> ast.Module:
        return ast.parse(self.source)

    @functools.cached_property
    def lines(self) -> List[str]:
        return self.source.split("\n")

    @functools.cached_property
    def ended(self) -> List[str]:
        """The lines as Python's parser counts them, each with its ending: a form feed ends none."""
        return re.findall(r"[^\r\n]*(?:\r\n|\r|\n)|[^\r\n]+\Z", self.source)

    @functools.cached_property
    def inside_text(self) -> FrozenSet[int]:
        return _inside_text(self.source)

    @functools.cached_property
    def stated_on(self) -> Dict[int, List[Any]]:
        """Every `def` and `class` statement of the file, at any depth, by the line of its keyword."""
        found: Dict[int, List[Any]] = {}
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                found.setdefault(node.lineno, []).append(node)
        return found


@functools.lru_cache(maxsize=4)
def held(source: str) -> _Held:
    """The file whose text this is, the last few kept. What it hands out is shared: read it, never change it."""
    return _Held(source)


def segment(node: ast.AST, source: str) -> str:
    """The text of one node of a file, as `ast.get_source_segment` gives it. Its columns count UTF-8 bytes."""
    first, last = node.lineno - 1, node.end_lineno - 1
    lines = held(source).ended
    if first == last:
        return lines[first].encode()[node.col_offset:node.end_col_offset].decode()
    return "".join([lines[first].encode()[node.col_offset:].decode(), *lines[first + 1:last],
                    lines[last].encode()[:node.end_col_offset].decode()])


# ── the shape of a piece of code ────────────────────────────────────────────

@functools.lru_cache(maxsize=64)
def _inside_text(code: str) -> FrozenSet[int]:
    """The line numbers that begin inside a string, whose first characters are the string's own.

    A docstring is left out: its margin is layout and moves with the code.
    """
    described = {(node.body[0].value.lineno, node.body[0].value.col_offset) for node in ast.walk(ast.parse(code))
                 if isinstance(node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                 and ast.get_docstring(node, clean=False) is not None}
    lines: Set[int] = set()
    opened: List[int] = []
    for token in tokenize.generate_tokens(io.StringIO(code).readline):
        kind, (first, column), last = tokenize.tok_name[token.type], token.start, token.end[0]
        if kind.endswith("STRING_START"):
            opened.append(first)
        elif kind.endswith("STRING_END"):
            lines.update(range(opened.pop() + 1, last + 1))
        elif kind == "STRING" and (first, column) not in described:
            lines.update(range(first + 1, last + 1))
    return frozenset(lines)


def _without_margin(code: str) -> str:
    """Code copied from an indented place, with the first line's margin taken off every line that has it."""
    lines = code.split("\n")
    while lines and not lines[0].strip():
        lines.pop(0)
    if not lines:
        return ""
    margin = lines[0][:len(lines[0]) - len(lines[0].lstrip())]
    return "\n".join(line[len(margin):] if line.startswith(margin) else line for line in lines).rstrip()


def tidy(code: str, what: str = "code") -> str:
    """The code without the margin and blank edges it was given with. Raises SyntaxError when it is not Python."""
    shaped = _without_margin(code)
    try:
        ast.parse(shaped)
    except SyntaxError as error:
        raise SyntaxError(f"{what}: {error.msg} (line {error.lineno}): {(error.text or '').strip()!r}") from None
    return shaped


def indent(code: str, prefix: str = INDENT) -> str:
    """The code one level in, every string that spans lines left as it is."""
    kept = _inside_text(code)
    return "\n".join(line if number in kept or not line.strip() else prefix + line
                     for number, line in enumerate(code.split("\n"), 1))


def without_docstring(code: str) -> Tuple[str, str]:
    """A body's code without the docstring it opens with, and what that docstring says."""
    tree = ast.parse(code)
    if ast.get_docstring(tree, clean=False) is None:
        return code, ""
    rest = "\n".join(code.split("\n")[tree.body[0].end_lineno:])
    return (tidy(rest) if rest.strip() else "pass"), inspect.cleandoc(ast.get_docstring(tree, clean=False))


def described(text: Optional[str]) -> str:
    """A description without the margin and blank edges it was given with; one that has none stays as it is."""
    lines = textwrap.dedent(text or "").strip("\n").rstrip().split("\n")
    return "\n".join(line if line.strip() else "" for line in lines)


def docstring(text: str) -> str:
    """The text as a docstring literal."""
    body = text.replace("\\", "\\\\").replace('"""', '\\"\\"\\"')
    if "\n" in body:
        opens = "" if inspect.cleandoc(text) == text else "\n"
        return f'"""{opens}{body}\n"""'
    if body.endswith('"'):
        body = body[:-1] + '\\"'
    return f'"""{body}"""'


def as_name(name: str, what: str) -> str:
    """The name, when Python can call something by it."""
    if not name.isidentifier() or keyword.iskeyword(name):
        raise ValueError(f"{name!r} cannot be the name of {what}")
    return name


def names_used(tree: ast.AST) -> Set[str]:
    """Every name the code reads or writes, the names inside quoted annotations among them."""
    return {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} | _names_annotated(tree)


def _names_annotated(tree: ast.AST) -> Set[str]:
    """Every name an annotation speaks of, quoted or not."""
    found: Set[str] = set()
    for node in ast.walk(tree):
        for part in (getattr(node, "annotation", None), getattr(node, "returns", None)):
            for inner in ast.walk(part) if isinstance(part, ast.AST) else ():
                if isinstance(inner, ast.Name):
                    found.add(inner.id)
                elif isinstance(inner, ast.Constant) and isinstance(inner.value, str):
                    try:
                        found |= names_used(ast.parse(inner.value, mode="eval"))
                    except SyntaxError:
                        pass
    return found


def _names_loaded(code: types.CodeType) -> Set[str]:
    """Every name compiled code looks for outside its own functions and class bodies."""
    loaded, stored = set(), set()
    for step in dis.get_instructions(code):
        if step.opname in ("LOAD_GLOBAL", "LOAD_NAME", "LOAD_FROM_DICT_OR_GLOBALS"):
            loaded.add(step.argval)
        elif step.opname == "STORE_NAME":
            stored.add(step.argval)
    inner = set().union(*(_names_loaded(part) for part in code.co_consts if isinstance(part, types.CodeType)), set())
    return (loaded - stored) | (inner - stored if code.co_name == "<module>" else inner)


def names_outside(source: str) -> Set[str]:
    """Every name a piece of source needs from around it: not its locals, its parameters or what it defines."""
    tree = ast.parse(source)
    return (_names_loaded(compile(source, "<names>", "exec", dont_inherit=True)) | _names_annotated(tree)) - \
        names_bound(source)


def names_missing(source: str, given: Set[str]) -> List[str]:
    """Every name a piece of source reads while it runs that neither it, nor Python, nor `given` has."""
    loaded = _names_loaded(compile(source, "<names>", "exec", dont_inherit=True))
    has = names_bound(source) | given | set(vars(builtins))
    return sorted(name for name in loaded - has if not (name.startswith("__") and name.endswith("__")))


def names_bound(code: str) -> Set[str]:
    """Every name the code's own top level gives a value: what it imports, defines and assigns."""
    bound: Set[str] = set()
    for node in ast.parse(code).body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            bound.update((alias.asname or alias.name).split(".")[0] for alias in node.names)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            bound.add(node.name)
        else:
            bound.update(child.id for child in ast.walk(node)
                         if isinstance(child, ast.Name) and isinstance(child.ctx, ast.Store))
    return bound


def prelude_for(names: Set[str]) -> str:
    """The import lines that bring in those of `names` the prelude holds."""
    groups: Dict[str, List[str]] = {}
    for name in sorted(names & set(PRELUDE)):
        groups.setdefault(PRELUDE[name], []).append(name)
    plain = [f"import {name}" for name in groups.pop("", [])]
    return "\n".join(plain + [f"from {module} import {', '.join(found)}" for module, found in groups.items()])


# ── values and types as text ────────────────────────────────────────────────

def literal(value: Any) -> Optional[str]:
    """The value as a Python literal, or None when it has none."""
    text = repr(value)
    try:
        read = ast.literal_eval(text)
    except (ValueError, SyntaxError, TypeError, MemoryError, RecursionError):
        return None
    return text if read == value and type(read) is type(value) else None


def type_text(annotation: Any) -> str:
    """A type annotation as the text that states it; empty when there is none."""
    if annotation is None or annotation == "":
        return ""
    if isinstance(annotation, str):
        return annotation
    if annotation is type(None):
        return "None"
    if isinstance(annotation, type) and not typing.get_args(annotation):
        return annotation.__name__
    return str(annotation).replace("typing.", "")


# ── reading a function back ─────────────────────────────────────────────────

def _parameters(arguments: ast.arguments, source: str) -> List[str]:
    def text(node: ast.AST) -> str:
        return expression_code(node, source)

    def one(arg: ast.arg, default: Optional[ast.AST], stars: str = "") -> str:
        kind = f": {text(arg.annotation)}" if arg.annotation else ""
        equals = " = " if kind else "="
        return f"{stars}{arg.arg}{kind}" + (f"{equals}{text(default)}" if default is not None else "")

    ordinary = arguments.posonlyargs + arguments.args
    defaults = [None] * (len(ordinary) - len(arguments.defaults)) + list(arguments.defaults)
    found = [one(arg, default) for arg, default in zip(ordinary, defaults)]
    if arguments.posonlyargs:
        found.insert(len(arguments.posonlyargs), "/")
    if arguments.vararg:
        found.append(one(arguments.vararg, None, "*"))
    elif arguments.kwonlyargs:
        found.append("*")
    found += [one(arg, default) for arg, default in zip(arguments.kwonlyargs, arguments.kw_defaults)]
    if arguments.kwarg:
        found.append(one(arguments.kwarg, None, "**"))
    return found


def _header_end(node: ast.AST, lines: List[str]) -> int:
    """The number of the line on which a `def` or `class` header closes with its colon."""
    depth, started = 0, False
    text = "\n".join(lines[node.lineno - 1:node.end_lineno]) + "\n"
    for token in tokenize.generate_tokens(io.StringIO(textwrap.dedent(text)).readline):
        started = started or token.string in ("def", "class")
        if token.string in "([{" and token.type == tokenize.OP:
            depth += 1
        elif token.string in ")]}" and token.type == tokenize.OP:
            depth -= 1
        elif started and depth == 0 and token.string == ":" and token.type == tokenize.OP:
            return node.lineno + token.start[0] - 1
    raise SyntaxError(f"no end to the header on line {node.lineno}")


def _described(node: ast.AST) -> str:
    return described(inspect.cleandoc(ast.get_docstring(node, clean=False) or ""))


def _parts(statements: List[Any]) -> Iterator[Tuple[int, Any]]:
    """Every part of these statements in order, each with its line, without what only layout decides: `pass`, and the
    spaces of a docstring. No call goes a level deeper with the code, so code of any depth is walked."""
    docstrings: Set[int] = set()
    waiting: List[Tuple[int, Any]] = [(statements[0].lineno if statements else 0, statements)]
    while waiting:
        line, part = waiting.pop()
        if isinstance(part, list):
            waiting.append((line, "]"))
            waiting += [(line, one) for one in reversed(part) if not isinstance(one, ast.Pass)]
        elif isinstance(part, ast.AST):
            line = getattr(part, "lineno", line)
            yield line, type(part)
            if isinstance(part, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)) \
                    and ast.get_docstring(part, clean=False) is not None:
                docstrings.add(id(part.body[0].value))
            if id(part) in docstrings:
                yield line, "".join(part.value.split())
            else:
                waiting += [(line, value) for _, value in reversed(list(ast.iter_fields(part)))]
        else:
            yield line, (type(part), part)


def _as_stated(code: str, statements: List[Any]) -> str:
    """The code cut for these statements, when it says what they say. Raises Unwritable when it would not."""
    for (line, said), (_, read) in zip(_parts(statements), _parts(ast.parse(code).body)):
        if said != read:
            raise Unwritable(f"the statement on line {line} cannot be read as the source says it")
    return code


def _begins_its_line(node: ast.AST, lines: List[str]) -> bool:
    """Whether nothing but its margin stands before a statement on the line of its keyword."""
    return not lines[node.lineno - 1].encode()[:node.col_offset].strip()


def _after(node: ast.AST, lines: List[str]) -> str:
    """What stands after a statement on the line it ends on, without the semicolon that ends it."""
    return lines[node.end_lineno - 1].encode()[node.end_col_offset:].decode().strip().lstrip(";").strip()


def body_code(node: ast.AST, source: str) -> str:
    """The code of a function's body after its docstring, its comments and layout kept."""
    lines = held(source).lines
    start, rest = _header_end(node, lines), node.body
    if ast.get_docstring(node, clean=False) is not None:
        start, rest = node.body[0].end_lineno, node.body[1:]
    if not rest:
        return "pass"
    if rest[0].lineno == start:
        if rest[-1].lineno == start:
            said = "; ".join(segment(part, source) for part in rest)
            return _as_stated(tidy(f"{said}  {comment_beside(rest[-1], lines)}"), rest)
        said = (line for part in rest
                for line in (comment_above(part, lines), statement_code(part, source)) if line)
        return _as_stated(tidy("\n".join(said)), rest)
    margin, end = rest[0].col_offset, node.end_lineno
    while end < len(lines) and lines[end].lstrip().startswith("#") and \
            len(lines[end]) - len(lines[end].lstrip()) >= margin:
        end += 1
    return _as_stated(_moved_out(source, start, end, margin), rest)


def _moved_out(source: str, start: int, end: int, margin: int) -> str:
    """The lines after `start` up to `end` without their margin, every string that spans lines left as it is."""
    kept, lines = held(source).inside_text, held(source).lines
    return tidy("\n".join(line if number in kept else "" if not line.strip() else
                          line[margin:] if not line[:margin].strip() else line.lstrip()
                          for number, line in enumerate(lines[start:end], start + 1)))


def named_in_full(source: str, package: str) -> str:
    """The source of a module of `package`, each relative import naming its module in full."""
    lines = source.split("\n")
    above = package.split(".")
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.ImportFrom) and node.level:
            whole = ".".join([*above[:len(above) - node.level + 1], *([node.module] if node.module else [])])
            line = lines[node.lineno - 1].encode()
            rest = re.sub(r"from\s*\.+\s*[\w.]*\s*import", f"from {whole} import",
                          line[node.col_offset:].decode(), count=1)
            lines[node.lineno - 1] = line[:node.col_offset].decode() + rest
    return "\n".join(lines)


def expression_code(node: ast.AST, source: str) -> str:
    """One expression of a file as code of its own, bracketed when it only spans its lines inside brackets."""
    code = segment(node, source) or ast.unparse(node)
    if "\n" not in code:
        return code
    line = held(source).lines[node.lineno - 1]
    margin = line[:len(line) - len(line.lstrip())]
    kept = _inside_text(f"_=({code}\n)")
    code = "\n".join(part[len(margin):] if number > 1 and number not in kept and part.startswith(margin) else part
                     for number, part in enumerate(code.split("\n"), 1))
    try:
        ast.parse(code, mode="eval")
    except SyntaxError:
        return f"({code})"
    return code


def statement_code(node: ast.AST, source: str) -> str:
    """One statement of a file as code of its own."""
    first = min([node.lineno] + [part.lineno for part in getattr(node, "decorator_list", [])])
    lines = held(source).lines
    after = _after(node, lines)
    if _begins_its_line(node, lines) and (not after or after.startswith("#")):
        return _as_stated(_moved_out(source, first - 1, node.end_lineno, node.col_offset), [node])
    # it shares a line with another statement or a header, so only its own text is taken
    opening = lines[node.lineno - 1]
    margin, kept = opening[:len(opening) - len(opening.lstrip())], held(source).inside_text
    code = "\n".join(part[len(margin):] if number > node.lineno and number not in kept and part.startswith(margin)
                     else part for number, part in enumerate(segment(node, source).split("\n"), node.lineno))
    return _as_stated(tidy(f"{code}  {comment_beside(node, lines)}"), [node])


def comment_above(node: ast.AST, lines: List[str]) -> str:
    """The comment lines that stand directly above a statement; none when it does not begin its line."""
    if not _begins_its_line(node, lines):
        return ""
    first = min([node.lineno] + [part.lineno for part in getattr(node, "decorator_list", [])])
    found: List[str] = []
    while first > 1 and lines[first - 2].lstrip().startswith("#"):
        first -= 1
        found.insert(0, lines[first - 1].strip())
    return "\n".join(found)


def comment_beside(node: ast.AST, lines: List[str]) -> str:
    """The comment after a statement that shares the line it begins on; none when another statement stands between."""
    after = _after(node, lines)
    return after if after.startswith("#") and not _begins_its_line(node, lines) else ""


def definition_in(source: str, kinds: Any, what: str, name: Optional[str], line: Optional[int]) -> Any:
    """The `def` or `class` statement of a file picked by its name, its line or both.

    A line is the one its `def` or `class` keyword stands on, and reaches a statement at any depth. Without one, only
    the statements at the file's top are looked at, and the first that fits is taken. Raises ValueError when none does.
    """
    places = held(source).tree.body if line is None else held(source).stated_on.get(line, [])
    found = next((node for node in places if isinstance(node, kinds) and name in (None, node.name)), None)
    if found is None:
        raise ValueError(f"the source has no {what}{f' {name}' if name else ''}"
                         f"{' at its top level' if line is None else f' on line {line}'}")
    return found


def function_parts(node: ast.AST, source: str) -> Dict[str, Any]:
    """A `def` taken apart into its name, parameters, return type, decorators, description and code."""
    def text(part: ast.AST) -> str:
        return expression_code(part, source)

    return {"name": node.name, "parameters": _parameters(node.args, source),
            "return_type": text(node.returns) if node.returns else "",
            "decorators": [text(part) for part in node.decorator_list],
            "is_async": isinstance(node, ast.AsyncFunctionDef),
            "description": _described(node), "code": body_code(node, source),
            "comment": comment_above(node, held(source).lines)}


_FUTURES = sum(getattr(__future__, name).compiler_flag for name in __future__.all_feature_names)


def _is_the_source_of(node: ast.AST, code: types.CodeType) -> bool:
    """Whether compiling a function found in a file gives the code that runs."""
    if isinstance(node, ast.Lambda):
        whole: Any = ast.Expression(body=node)
    else:
        bare = copy.copy(node)
        bare.decorator_list = []
        whole = ast.Module(body=[bare], type_ignores=[])
    built = compile(whole, "<source>", "eval" if isinstance(node, ast.Lambda) else "exec",
                    flags=code.co_flags & _FUTURES, dont_inherit=True)
    return any(_alike(part, code) for part in built.co_consts
               if isinstance(part, types.CodeType) and part.co_name == code.co_name)


def _alike(one: types.CodeType, other: types.CodeType) -> bool:
    """Whether two compiled functions do the same. A private name may carry the class it was compiled in."""
    def same(name: str, held: str) -> bool:
        return name == held or name.startswith("__") and held.startswith("_") and held.endswith(name)

    for names, held in ((one.co_names, other.co_names), (one.co_varnames, other.co_varnames)):
        if len(names) != len(held) or not all(map(same, names, held)):
            return False
    if one.co_code != other.co_code or len(one.co_consts) != len(other.co_consts):
        return False
    return all(_alike(value, held) if isinstance(value, types.CodeType) and isinstance(held, types.CodeType)
               else type(value) is type(held) and (value == held or value != value)
               for value, held in zip(one.co_consts, other.co_consts))


def callable_parts(function: Callable) -> Dict[str, Any]:
    """A running function taken apart as `function_parts` does, with `needs`: the outside names it reads.

    Raises Unwritable when the function has no source, or holds values from the place it was made.
    """
    function = getattr(function, "__func__", function)
    code = getattr(function, "__code__", None)
    name = getattr(function, "__name__", repr(function))
    if code is None:
        raise Unwritable(f"{name} is not a Python function, so it has no code to write out")
    if code.co_freevars:
        raise Unwritable(f"{name} holds {', '.join(code.co_freevars)} from the place it was made; "
                         f"pass it in, or keep it on the object")
    source = "".join(linecache.getlines(code.co_filename))
    if not source:
        raise Unwritable(f"the source of {name} is not kept anywhere")
    tree = ast.parse(source)
    if name == "<lambda>":
        found = [node for node in ast.walk(tree) if isinstance(node, ast.Lambda)
                 and node.lineno == code.co_firstlineno and _is_the_source_of(node, code)]
        if len({ast.unparse(node) for node in found}) != 1:
            raise Unwritable(f"the lambda on line {code.co_firstlineno} of {code.co_filename} cannot be told apart")
        node = found[0]
        result = ast.get_source_segment(source, node.body)
        if "\n" in result:
            result = f"({result})"
        parts = {"name": "", "parameters": _parameters(node.args, source), "return_type": "", "decorators": [],
                 "is_async": False, "description": "", "comment": "", "code": tidy(f"return {result}")}
    else:
        found = [node for node in ast.walk(tree) if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                 and node.name == code.co_name
                 and min([node.lineno] + [part.lineno for part in node.decorator_list]) == code.co_firstlineno]
        node = next((node for node in found if _is_the_source_of(node, code)), None)
        if node is None:
            raise Unwritable(f"the source of {name} is not in {code.co_filename}, or has changed since it was loaded")
        parts = function_parts(node, source)
    said = [part for part in [*node.args.defaults, *node.args.kw_defaults] if part is not None]
    read = _names_loaded(code) | _names_annotated(node) | set().union(*(names_used(part) for part in said), set())
    parts["needs"] = sorted(read & set(function.__globals__) - set(vars(builtins)))
    return parts


# ── running code ────────────────────────────────────────────────────────────

_built = itertools.count(1)


def run(source: str, label: str, names: Optional[Dict[str, Any]] = None, as_module: bool = False) -> Dict[str, Any]:
    """Run source in a space of its own and return that space. The source stays readable to tracebacks and inspect.

    With `as_module` the space is a module of its own name, which pydantic reads to settle quoted types.
    """
    filename = f"templated-{label}-{hashlib.sha256(source.encode()).hexdigest()[:12]}.py"
    linecache.cache[filename] = (len(source), None, [line + "\n" for line in source.split("\n")], filename)
    if as_module:
        module = types.ModuleType(f"templated.{label}_{next(_built)}")
        module.__file__ = filename
        sys.modules[module.__name__] = module
        space = vars(module)
    else:
        space = {"__name__": f"templated.{label}"}
    space.update(names or {})
    exec(compile(source, filename, "exec", dont_inherit=True), space)
    return space
