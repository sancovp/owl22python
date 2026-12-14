# Changelog

## 0.3.1 — 2026-12-14

The tests run on Python 3.9 again, on a system that still offers it. The package itself is 0.3.0's.

## 0.3.0 — 2026-12-14

Made anew. In 0.1.0 an ontology gave one class, and only its fields. (0.2.0 was never released.)

- **A class goes whole into OWL and back**: fields with their types and settings, methods with their code, bases, decorators,
  and any other statement of its body, for every class an ontology holds.
- **`Ontology`** keeps any OWL 2 ontology as its axioms, reads OWL/XML and Turtle, and can be added to and taken from while a
  program runs.
- **Objects are individuals**, and their fields lead to one another.
- **Each object has its own memory.** Attributes and methods given to one object were shared by all of its class.
- **A step that fails is an error.** It was printed and passed over.
- **What cannot be written says so** when it is written, not when it is read back.
- Changed: `pydantic-stack-core` is imported. A copy of it stood inside the package.
- Removed: the Jinja templates and the generated maker classes. `TemplatedClass.to_class` makes the class.

## 0.1.0

The first release.
