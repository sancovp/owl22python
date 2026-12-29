<p align="center"><img src="https://raw.githubusercontent.com/sancovp/owl22python/HEAD/assets/banner.svg" alt="owl22python" width="100%"></p>

# owl22python

![Licence](https://img.shields.io/github/license/sancovp/owl22python) ![Version](https://img.shields.io/pypi/v/owl22python) ![Stars](https://img.shields.io/github/stars/sancovp/owl22python?style=social) ![Last commit](https://img.shields.io/github/last-commit/sancovp/owl22python)

**Classes stated in OWL, built in Python, changed while they run, and written back to either.** A class is data here: its
fields, its methods and their code can each be read, edited and rebuilt by a running program, or by whatever writes the
ontology.

```python
from owl22python import TemplatedClass

owl = TemplatedClass(class_name="Owl")
owl.add_attribute("sound", "hooo")
owl.add_method_from_dict({"name": "hoot", "func": "return self.sound * 2",
                          "add_to_sequence": True})      # so that render() calls it

Owl = owl.to_class()          # a real pydantic class
Owl().render()                # 'hooohooo'
Owl(sound="who").hoot()       # 'whowho'

print(owl.to_python())        # the same class as a Python file
```

## The problem it solves

OWL can say what kinds of things there are and how they relate, and stops there: nothing in an ontology runs. Python runs, and
keeps its classes as source that a program can hardly edit. [Owlready2](https://pypi.org/project/Owlready2/), the usual way to join the
two, opens an ontology as Python classes; the methods of those classes stay in Python files beside it.

owl22python carries a class whole, both ways: fields, types, defaults, methods with their code, bases, decorators. So an
ontology can hold a working program, and a program can read, change and rebuild its own classes while it runs. A class sent to
OWL and back says what it said.

## Install

```
pip install owl22python
```

## First use

The class above, in OWL and back:

```python
from owl22python import owl22python, python22owl

xml = python22owl(Owl)                      # a standard OWL/XML document
Same = owl22python(xml)["classes"]["Owl"]   # change the OWL, and the class it builds changes
```

An ontology that grows while a program runs:

```python
from owl22python import Ontology, add_object, build_classes, read_object

world = Ontology.from_xml(xml)
classes = build_classes(world)
BarnOwl = classes["Owl"]
add_object(world, "strix", BarnOwl(sound="kip"))
world.individuals("Owl")                # ['strix']
read_object(world, "strix", classes).hoot()     # 'kipkip'
```

A class written by hand, in Turtle. `t:` is where owl22python keeps the parts of a class, `:` is the ontology's own names, and both
are known without a `@prefix`, as `owl:`, `rdfs:` and `xsd:` are:

```python
gates = Ontology.from_turtle('''
:Gate a owl:Class ; t:class_description "A gate." ;
    t:pieces [ a t:FieldPiece ; t:name "is_open" ; t:type "bool" ; t:code "False" ] ,
             [ a t:MethodPiece ; t:name "open" ; t:parameters ( "self" ) ; t:code "self.is_open = True" ] .
:old_gate a :Gate .
''')
gate = read_object(gates, "old_gate", build_classes(gates))
gate.open()
gate.is_open                            # True
```

One definition of a file at a time: `MethodPiece.from_python(source, name, line)` for a function,
`TemplatedClass.from_python(source, name, line)` for a class, either of the name and the line left out. The line is the one the
`def` or `class` keyword stands on, and reaches a definition anywhere in the file. A name alone reaches only the file's top,
and of two of one name there the first is taken, though Python binds the name to the last: give the line. When nothing fits,
`ValueError`. A function's piece holds its own text and none of the file's imports, so what it reads from around it is given
to `function(names)`:

```python
import functools
from owl22python import MethodPiece, TemplatedClass

source = '''
import functools

if True:
    @functools.lru_cache
    def double(x: int) -> int:
        return x * 2

    class Box:
        size: int = 2
'''
piece = MethodPiece.from_python(source, "double", line=6)
piece.parameters                                                # ['x: int']
piece.function({"functools": functools})(4)                     # 8
TemplatedClass.from_python(source, line=9).to_class()().size    # 2
```

[dogworld](https://github.com/sancovp/dogworld) is built on this: its worlds are ontologies, and the code of everything in them
is written into OWL by a language model while they live.

## Its interface

<details>
<summary><b>Show its interface</b></summary>

| | |
|---|---|
| `TemplatedClass` | a class as data: `from_python`, `from_class`, `from_dict`, `from_owl`; `to_python`, `to_class`, `to_dict`, `to_owl`; `add_attribute`, `add_method` |
| `MethodPiece` | one function as data: `from_python`, `from_function`, `from_spec`; `render`, `function` |
| `Ontology` | `from_xml`, `from_turtle`, `to_xml`; `individuals`, `axioms` |
| `build_classes(ontology)` | every class it states, running |
| `read_class`, `add_class`, `forget_class`, `class_names` | one class of an ontology: read, stated anew, taken out, listed |
| `add_object`, `read_object` | an object as an individual, and back |
| `owl22python(xml)`, `python22owl(cls)` | the two directions in one call each |
| `TemplateAttributeMixin`, `TemplateMethodMixin` | for a class of your own: each of its objects can be given attributes and methods that are its alone |
| `Unwritable` | what cannot be written down, such as a function holding values from where it was made, says so by name |

</details>

## How it works

A class is a stack of pieces: a field, a method, or any other statement of a class body, each of which writes its own Python.
To build the class, that Python is run, so what runs is what the pieces say. To state it in OWL, each piece becomes an
individual with its parts as properties, beside the ordinary OWL statement of the class: declared, under its superclasses, with
a restriction for each typed field. Any OWL tool can read it. An ontology that knows nothing of owl22python still gives classes,
their fields read from its domains, ranges and restrictions.

A class read from Python keeps the comments in its methods' code, above each part, and after a setting or a line that several
statements share. Every other comment of a class is left out: one after a field on a line of its own, on a `class` or `def`
line, beside a docstring, or apart from the statement below it.

**Code held in a definition or an ontology is run when its class is built and used.** Nothing here makes it safe: build only
what you would run. For code you do not trust, put a lock around the whole program, as dogworld does.

## What it needs

Python 3.9 or later. It stands on pydantic and on pydantic-stack-core, a small library of models that write themselves as
text, and on nothing else.

To run the tests, from a copy of this repository: `pip install -e ".[dev]"`, then `pytest`.

## Roadmap

| version | what it holds | where it stands |
|---|---|---|
| **0.1.0** | the first class of an ontology, its data properties read as fields | reached |
| **0.3.0** | a class whole and both ways, every class in an ontology, Turtle, objects and their relations, each object its own memory | reached |
| **0.4.0** | one function of a file read as a piece, and a function or a class picked by its line | reached |

## Links

[PyPI](https://pypi.org/project/owl22python/) · [Issues](https://github.com/sancovp/owl22python/issues)

## Changelog

Every release is recorded in [CHANGELOG.md](https://github.com/sancovp/owl22python/blob/HEAD/CHANGELOG.md).

## Licence

MIT License — see [LICENSE](https://github.com/sancovp/owl22python/blob/HEAD/LICENSE).
