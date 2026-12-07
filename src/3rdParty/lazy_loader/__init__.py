"""
LazyLoader will defer import of a module until first usage. Usage:
from freecad_lazy_loader import LazyLoader
(lazy_loader.lazy_loader is the old name; it hides the PyPI package "lazy_loader")
numpy = LazyLoader("numpy", globals(), "numpy")

or

whatever = LazyLoader("module", globals(), "module.whatever")

or to replicate import module as something

something = LazyLoader("module", globals(), "module")
"""