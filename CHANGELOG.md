# Changelog

## 0.4.3 — 2026-12-29

- **What 0.3.1 read is read again.** 0.4.2, never released on PyPI, refused a class whose nested docstring holds a tab or a line
  joined by a backslash, a long `elif` chain, sum or chain of calls, and a very long number.
- **A comment after a line that several statements share stays with the last of them**, after a semicolon too; a field's is
  written above it.
- `Unwritable` names the line where the code read differs from the source, not the first line of the statement.
- As in every version so far, these comments of a class are left out: one after a field on a line of its own, on a `class` or
  `def` line, beside a docstring, or apart from the statement below it.

## 0.4.2 — 2026-12-22

- **Statements that share a line are read as themselves.** `a = 1; b = 2`, or a body on the `class` line, was read back as a
  different class. A definition that cannot be read as its source says it now raises `Unwritable`.

## 0.4.1 — 2026-12-22

- **Reading many definitions of one file is quick.** The file is parsed and split into lines once, not at every definition.
- A miss without a line says the file has no such definition at its top level.
- The README says what a name alone reaches, and how a function's piece is given the names it reads.

## 0.4.0 — 2026-12-21

- **`MethodPiece.from_python`** reads one function of a file, in a class or in none, its parameters as written.
- **A line picks a definition.** `MethodPiece.from_python` and `TemplatedClass.from_python` take `line`, the line the `def` or
  `class` keyword stands on, and reach a definition inside an `if`, a `try`, a `with`, a loop or another definition, and each
  of several with one name. Without a line, both read the file's top as before.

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
