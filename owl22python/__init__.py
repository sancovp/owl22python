"""owl22python — classes stated in OWL, built in Python, changed while they run, and written back to either.

  Ontology              an OWL 2 ontology as its axioms: read from OWL/XML or Turtle, added to while it runs, written back
  TemplatedClass        a class as a stack of pieces: fields, methods with their code, bases, sequence
  TemplatedObject       what a built class stands on
  TemplateAttributeMixin, TemplateMethodMixin
                        attributes and methods given to one object while it runs
  owl22python(xml)      builds what an ontology states; python22owl(cls) states a class in one

The pieces and the stack they stand in are pydantic stack core's.
"""
from pydantic_stack_core import MetaStack, RenderablePiece, generate_output_from_metastack

from .ontology import Axiom, Ontology
from .pieces import CodePiece, FieldPiece, MethodPiece, Piece
from .source import Unwritable
from .template_mixins import TemplateAttributeMixin, TemplateMethodMixin
from .templated_class import TemplatedClass, TemplatedObject
from .owl22python import (
    EXAMPLE_OWL2_XML, add_class, add_object, build_classes, class_names, forget_class, owl22python, python22owl,
    read_class, read_object)

__all__ = [
    "Axiom", "CodePiece", "EXAMPLE_OWL2_XML", "FieldPiece", "MetaStack", "MethodPiece", "Ontology", "Piece",
    "RenderablePiece", "TemplateAttributeMixin", "TemplateMethodMixin", "TemplatedClass", "TemplatedObject",
    "Unwritable", "add_class", "add_object", "build_classes", "class_names", "forget_class",
    "generate_output_from_metastack", "owl22python", "python22owl", "read_class", "read_object",
]
__version__ = "0.3.0"
