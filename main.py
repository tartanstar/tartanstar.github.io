"""Macros for the landing page (Zensical's `macros` extension).

`{{ section("name") }}` in a page renders `templates/name.html` with
`data/name.yaml` as `section`; `{{ section("name", "other") }}` renders
`templates/other.html` with it instead. Templates also get `math`, and
`{{ icon("material/clock-outline") }}` inlines one of the theme's icons.
"""

import math
from importlib.resources import files
from pathlib import Path

import yaml
from jinja2 import pass_context
from markupsafe import Markup

DATA = Path(__file__).parent / "data"
ICONS = files("zensical_ui") / "templates" / ".icons"


def define_env(env):
    @env.filter
    def url(path):
        """Resolve a `docs/`-relative path from the page, like the theme's."""
        if "://" in path or path.startswith(("/", "#")):
            return path
        return "../" * env.page.url.count("/") + path

    @env.macro
    def icon(name):
        return Markup((ICONS / f"{name}.svg").read_text())

    @env.macro
    @pass_context
    def section(context, name, template=None):
        data = yaml.safe_load((DATA / f"{name}.yaml").read_text())
        html = context.environment.get_template(
            f"{template or name}.html").render(section=data, math=math)
        # Python-Markdown passes a raw HTML block through only if it starts a
        # line and has no blank lines in it.
        return Markup("\n".join(l for l in html.splitlines() if l.strip()))
