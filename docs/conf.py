"""Sphinx configuration of the MOSP documentation.

Build:  uv run --group docs sphinx-build -W --keep-going -b html docs docs/_build/html
"""

import datetime
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "scripts"))

import gen_docs  # noqa: E402

# pages derived from the code (topics, messages, protocol, nodes, API reference)
gen_docs.generate(ROOT / "docs" / "generated")

project = "MOSP"
author = "Michael Munz"
copyright = f"{datetime.date.today().year}, Technische Hochschule Ulm"

extensions = [
    "myst_parser",  # pages in Markdown
    "sphinx.ext.autodoc",  # API reference from docstrings
    "sphinx.ext.napoleon",  # Google style docstrings (Args:, Returns:)
    "sphinx.ext.viewcode",  # links to the source code
    "sphinxcontrib.mermaid",  # diagrams
]

source_suffix = {".md": "markdown"}
exclude_patterns = ["_build"]

# --- Markdown (MyST) ---------------------------------------------------------------------------------------------
myst_enable_extensions = ["colon_fence", "deflist"]
myst_heading_anchors = 3  # anchors for headings, e.g. messages.md#motorcommand
myst_fence_as_directive = ["mermaid"]  # ```mermaid code blocks are diagrams

# --- API reference ------------------------------------------------------------------------------------------------
autodoc_member_order = "bysource"
autodoc_typehints = "description"
autodoc_default_options = {"exclude-members": "model_config, model_fields, model_computed_fields"}
napoleon_google_docstring = True
napoleon_numpy_docstring = False

# --- HTML ------------------------------------------------------------------------------------------------------------
html_theme = "furo"
html_title = "MOSP - Mobile Sensorplattform"
html_static_path: list[str] = []
