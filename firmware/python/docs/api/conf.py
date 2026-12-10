# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""Sphinx configuration for the application API reference.

Built by firmware/python/tools/build_api_docs.py into firmware/python/docs/html/api/.
sphinx-autoapi reads .pyi stubs without importing them: the API's, in
firmware/python/stubs/ (which editors use too), and the documented example of a
generated nodescale_features module, in features/ here (kept out of stubs/ because an
editor given a nodescale_features stub package stops looking for the generated modules
it lacks). A module's page lands at html/api/autoapi/<dotted path as directories>/index.html.
The output is committed, so nothing here may vary between builds: no dates, no
last-updated stamp, no source copies.
"""

import os

HERE = os.path.dirname(os.path.abspath(__file__))

project = "NodeScale application API"
author = "Firia"
copyright = "Firia"
version = ""
release = ""

extensions = ["autoapi.extension"]

autoapi_type = "python"
autoapi_dirs = [os.path.join(HERE, "..", "..", "stubs"), os.path.join(HERE, "features")]
autoapi_file_patterns = ["*.pyi"]
autoapi_root = "autoapi"
autoapi_add_toctree_entry = False
autoapi_keep_files = False
autoapi_member_order = "bysource"
autoapi_python_class_content = "class"
# private-members: _onewire is a module of the API, not a private one.
autoapi_options = [
    "members",
    "undoc-members",
    "private-members",
    "special-members",
    "show-inheritance",
    "show-module-summary",
]

root_doc = "index"
exclude_patterns = ["requirements.txt"]
default_role = "literal"
# Furo: Read the Docs' clarity with a light and a dark theme, following the
# reader's system setting, with a toggle. Its default code styles (tango light,
# native dark) are kept.
html_theme = "furo"
html_title = "NodeScale API reference"
html_short_title = "Platform API"
html_theme_options = {
    "navigation_with_keys": True,
    "top_of_page_buttons": [],
    "light_css_variables": {
        "color-brand-primary": "#0b6e8a",
        "color-brand-content": "#0b6e8a",
    },
    "dark_css_variables": {
        "color-brand-primary": "#5cc4e0",
        "color-brand-content": "#5cc4e0",
    },
}
html_copy_source = False
html_show_sourcelink = False
html_show_sphinx = False
html_last_updated_fmt = None
html_domain_indices = True
html_use_index = True
