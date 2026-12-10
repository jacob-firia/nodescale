# SPDX-FileCopyrightText: Firia, Inc. and NodeScale contributors
# SPDX-License-Identifier: Apache-2.0

"""The application docs' HTML page is current, and its links resolve.

    python3 -m pytest firmware/python/tests

firmware/python/docs/html/index.html is generated from AppGuide.md and
EnvSensor.md by firmware/python/tools/render_docs.py. After editing either,
run the script and commit the page with them. The API reference under
docs/html/api/ is generated separately, from the stubs.
"""

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))

import render_docs  # noqa: E402


def test_links_resolve():
    _, problems = render_docs.build()
    assert problems == []


def test_committed_html_is_current():
    assert render_docs.main(["--check"]) == 0, (
        "firmware/python/docs/html/index.html is stale; run "
        "python3 firmware/python/tools/render_docs.py")


def test_page_is_self_contained():
    page, _ = render_docs.build()
    assert "<title>NodeScale Application Guide</title>" in page
    for external in ('src="http', "<script", "<link "):
        assert external not in page


def test_api_links_point_beside_the_page():
    r = render_docs.Renderer("AppGuide.md")
    assert r.href("html/api/autoapi/nodescale/dm/index.html") == "api/autoapi/nodescale/dm/index.html"
    assert r.href("../../docs/FirmwareUpdate.md") == "../../../docs/FirmwareUpdate.md"


def test_code_is_highlighted():
    py = render_docs.highlight("python", "@micropython.viper\ndef f():  # note\n    return 'x', 3, None")
    assert '<span class="td">@micropython.viper</span>' in py
    assert '<span class="tk">def</span>' in py
    assert '<span class="tc"># note</span>' in py
    assert '<span class="ts">\'x\'</span>' in py
    assert '<span class="tn">3</span>' in py and '<span class="tn">None</span>' in py
    sh = render_docs.highlight("bash", 'cd x && echo "$HOME"  # c')
    assert '<span class="tk">cd</span>' in sh and '<span class="ts">"$HOME"</span>' in sh
    assert '<span class="tc"># c</span>' in sh
    js = render_docs.highlight("json", '{"api": 3, "ok": true}')
    assert '<span class="tv">"api"</span>' in js and '<span class="tn">true</span>' in js
    c = render_docs.highlight("c", '#include "py/dynruntime.h"\nstatic int x; // y')
    assert '<span class="td">#include</span>' in c and '<span class="tk">static</span>' in c
    mk = render_docs.highlight("make", "include $(MPY_DIR)/py/dynruntime.mk")
    assert '<span class="tk">include</span>' in mk and '<span class="tv">$(MPY_DIR)</span>' in mk
    assert render_docs.highlight("text", "a <b> # c") == "a &lt;b&gt; # c"
    assert render_docs.highlight("", "x = 1") == "x = 1"
