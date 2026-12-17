---
name: aws-architecture-svg
description: >-
  Generate and check AWS architecture diagrams as coordinate-based SVG in Python, using the official AWS Architecture Icons.
  Suited to one base architecture with per-topic overlays that dim all but a focus area, plus network-path figures, compatibility tables with upgrade arrows, and timelines.
  Icons are inlined as vector shapes (not <image>), so the <svg> embeds in HTML and also converts to shapes in PowerPoint without the icons disappearing.
  Icon names, colours and fonts are not hard-coded: icons resolve by official name against the Asset Package fetched into the XDG cache (short aliases in a TOML), and colours/fonts/group styles come from a switchable theme TOML.
  Conventions (icon with bold name, rectangles only for groups, aligned layout, unbroken one-to-many arrows, colour = actor, dashed = some only, one focus outline) live in references/style-guide.md.
  Trigger examples: "draw an architecture diagram", "architecture diagram as SVG", "make a diagram with AWS icons", "アーキテクチャ図を描いて", "構成図を資料に埋め込みたい".
license: MIT No Attribution
metadata:
  author: aws-jp-fsi-sa
  version: "1.1"
---

# aws-architecture-svg

Build architecture diagrams as a single SVG string in Python, from component functions and
coordinates (no drawing tool such as draw.io). The SVG embeds in an HTML document and, because
icons are inlined as vector shapes, also survives PowerPoint's "Convert to Shape".

## Prerequisites

- **Python 3.11 or later** (standard library only), run with `uv`. 3.11 is the lowest version
  still receiving security fixes; review the floor each October at
  <https://devguide.python.org/versions/>.
- **The AWS Architecture Icons Asset Package** (not bundled). Run
  `uv run --project scripts scripts/icons.py fetch` once: it downloads the release pinned in
  `assets/asset-package.toml` from <https://aws.amazon.com/architecture/icons/>, verifies its
  SHA-256 and extracts the SVG icons into the cache (see "Files" below). Without internet access,
  download that zip elsewhere and run `icons.py fetch --from <zip>`.
- Optional, for PNG review: the `png` extra (`uv run --extra png ...`). It draws every figure
  with two independent SVG engines, cairosvg and librsvg (pyvips, whose `pyvips-binary` wheel
  bundles libvips and librsvg), and compares them. cairosvg needs the native Cairo library
  (macOS: `brew install cairo`; most Linux distributions ship it). With only one engine available
  the PNG is still made, without the comparison; with neither, only the structural checks run.
  Both run inside the Python process: no browser or other program is started.

Icons resolve by official name against the fetched package, so a new release only needs the pin in
`assets/asset-package.toml` updated — then run `icons.py fetch` and `icons.py check` to confirm
the short names still resolve. A wiped cache is restored by `icons.py fetch` with the same icons.

### Files

The skill folder is read-only: nothing is written into it. Everything else follows the
[XDG Base Directory Specification](https://specifications.freedesktop.org/basedir-spec/latest/)
under a folder named after the skill.

| Where (default) | What |
|---|---|
| `$XDG_CONFIG_HOME/fsi-ra/aws-architecture-svg/` (`~/.config/...`) | Optional `config.toml` (see `assets/config.example.toml`), `icon-aliases.toml` (extra/overriding short names), `themes/*.toml` |
| `$XDG_CACHE_HOME/fsi-ra/aws-architecture-svg/` (`~/.cache/...`) | `asset-package/<version>/` from `icons.py fetch`, `render/` PNG previews, `venv/` (below) |
| The current directory, or a path you pass | The figures (SVG) you generate. Never inside the skill folder |

Keep uv's virtual environment out of the skill folder too:
`export UV_PROJECT_ENVIRONMENT="${XDG_CACHE_HOME:-$HOME/.cache}/fsi-ra/aws-architecture-svg/venv"`
before the `uv run --project scripts ...` commands below. To use an Asset Package you already
have, set `AWS_ICON_PACKAGE` (or `asset_package` in `config.toml`) to its folder.

The commands below are written relative to this skill folder. When you work in another
directory (as you should), write the skill folder as an absolute path in both places, for example
`uv run --project "$SKILL/scripts" --extra png "$SKILL/scripts/render.py" fig.svg` with
`SKILL=<absolute path of this folder>`. A relative `scripts/render.py` from your work directory
fails with "No such file or directory".

## Usage

1. **Read the conventions**: `references/style-guide.md` — especially "the first figure shows the
   architecture only" and "per-topic figures are overlays".
2. **Find icons**: `uv run --project scripts scripts/icons.py search aurora`. Specify an icon by
   its official name (`"Amazon Aurora"`, case/`Amazon`/`AWS`-insensitive), a short alias
   (`"ec2"`, see `assets/icon-aliases.toml`), or `kind:name` / `name @Category` to disambiguate.
3. **Copy an example and draw**: copy `scripts/example.py` (architecture),
   `scripts/example_matrix.py` (a compatibility table with upgrade arrows) or
   `scripts/example_timeline.py` (work timeline with a downtime window) into your working
   directory, add `scripts/` to `sys.path`, and `import diagram as D`.
   - Put the base architecture in a function such as `base(k, sub)`: `k` is an id prefix that
     differs per figure; `sub` replaces the role line under a node.
   - Derived figure: `D.svg(title, base("q1", {...}) + D.focus("q1", [polygon], W, H) + labels, W, H)`.
4. **Check and render — this is a completion gate, not a hand-off to the reader**:
   `uv run --project scripts --extra png scripts/render.py fig.svg`
   (figures inside HTML: `render.py page.html --index 0 2`). The command checks structure and
   geometry, then writes `<name>.cairo.png` and `<name>.librsvg.png`. With the `png` extra, label
   widths are measured with Cairo and Pango using the figure's font (the wider is used);
   otherwise the output explicitly says `[text widths: estimated]`. `WARN engine-diff` lists
   where the two PNGs disagree: look at both there. cairosvg ignores italic and may draw bold
   lighter or shift text, so a difference on bold or italic text usually means the Cairo image
   is wrong; any other difference (a missing element, a different shape) needs a fix in the
   figure. Fix every `NG`, open the PNG yourself, and complete every item in
   the "Checks" section of style-guide.md before presenting the figure. Human review is for
   preference and feedback, not a substitute for this check. Re-render with `--tag v2` so the
   file name changes. If your model cannot read images, do not try to open the PNG (the call
   fails and ends the session): rely on the checks, say in your report that the visual review
   is still to be done, and leave the PNG paths for the reader.
5. Customer names (company or system names) may appear in the figures, but **never write them
   into this skill directory** — keep them in your working directory.

### Machine-audited source reproductions

When reproducing a published architecture, do not start from coordinates. Keep these files beside
that work, outside the skill directory:

1. A source contract: URL/retrieval date, service and scope inventory, cardinality, required and
   forbidden relationships, known source limitations, and the visual grammar to preserve.
2. A TOML audit manifest copied from `assets/audit-manifest.example.toml`. Give important elements
   stable keys with `meta={"key": "..."}`. Add `flow=`, `source=`, `target=` and `relation=` to every
   meaningful `arrow()`/`connect()` instead of inferring semantics from colour or coordinates.
   Write the manifest from the source contract **before** drawing, and never edit it to make a
   failing audit pass: a failing audit means the figure is wrong, or the contract is. If the
   contract really was wrong, fix the contract first and say so in your report.
3. Run `uv run --project scripts scripts/audit.py fig.svg audit.toml`, then `render.py` with the
   `png` extra. Both must pass before image review.
4. Make at least one deliberately damaged copy (remove a required element or relation, reverse a
   direction, or move a declared member outside its parent) and prove that the audit/layout gate
   rejects it. A positive-only test does not demonstrate that the gate catches omissions.

For regular figures, use declarative layout metadata where repetition matters: `member_of` verifies
containment even for arrowless context elements; `align="x:name"`/`"y:name"`,
`distribute="x:name"`/`"y:name"`, `centre_in="parent-key"` and
`symmetry="x:name"`/`"y:name"` turn alignment, gap and balance expectations into lint failures.
The parent frame needs `meta={"key": "parent-key"}`. Use `grid_positions()` and `repeat()` rather
than hand-writing repeated coordinates.

## Themes

Colours, fonts and group frame styles come from `assets/themes/default.toml`. To change them,
copy it to `~/.config/fsi-ra/aws-architecture-svg/themes/<name>.toml`, keep only the keys you
change, and select it with `D.use_theme("<name>")` or `theme = "<name>"` in `config.toml`.
The default does not use AWS brand colours for text; category colours follow the icon set.

## Main functions (`scripts/diagram.py`)

| Function | Purpose |
|---|---|
| `icon(spec, x, y, s, boundary, meta)` | One official icon as vector shapes. `boundary="VPC"` declares an intentional boundary-mounted resource; `meta` carries keys and layout constraints |
| `group(kind, x, y, w, h, label, ..., meta)` | Group frame (`cloud` / `account` / `region` / `az` / `vpc` / `private` / `public` / `security_group` / `asg` / `datacenter` / `server` / `generic`, from the theme); use `meta={"key": "..."}` as a containment anchor |
| `node(cx, cy, icon, name, role, ..., boundary, meta)` | **One resource = one icon with its name.** Name (`\n` wraps) is bold; `role` is plain. `boundary` and `meta` pass through to the icon |
| `card(...)` / `instance_box(...)` | Rectangle with an icon at top-left, used only to enclose other resources (e.g. an EC2 instance with its EBS volume) |
| `span_box(x, y, w, h, icon, title, sub, ...)` | One logical managed service spanning child frames/AZ columns; transparent by default and must sit below child headings (e.g. one ALB across two AZs) |
| `markers(k, colors)` / `arrow(..., flow, source, target, relation, meta)` | Arrowheads and polyline arrows. Typed semantic fields are emitted as `data-*` for `audit.py`; diagonal segments require explicit opt-in |
| `edge(cx, cy, sz, side, gap, below)` / `route(p0, p1, path, mid)` / `connect(...)` | Select an icon edge (`EdgePoint` retains its side), build an orthogonal route, and draw it. `connect()` accepts the same typed fields and rejects an inconsistent first/final segment |
| `grid_positions(...)` / `repeat(builder, positions)` | Deterministic row-major positions and repeated-component rendering; avoid hand-written coordinate series |
| `arc(...)` / `step(...)` / `pill(...)` | Curved arrow that skips states / circled step number / rounded label on a line |
| `cell(x, y, w, h, fill, stroke)` / `dot(cx, cy, color)` | Table cell and state point for matrix figures; tagged so the layout checks count them as content and as arrow targets |
| `fit_group(kind, label, body, pad=None, header=26, min_w=0, min_h=0)` / `content_box(body)` | Frame sized from its children with the theme `padding`; returns `(svg, box)` so parents can fit in turn |
| `svg(title, body, w, h, max_padding=None, max_gap=None, show_title=False)` | `title` is the accessible name; it is drawn at the top only with `show_title=True` (when the user asks for a title in the figure; otherwise the caption goes below the figure in the document). Writes `data-max-padding` (theme `[layout] max_padding`, default 40 px) and `data-max-gap` (`max_gap`, default 80 px); `excess-padding` / `excess-margin` / `excess-gap` use them |
| `state()` / `group("workflow")` / `group("lane")` | Step Functions states inside a workflow frame; a shaded lane for one phase of a flow |
| `caption()` / `span_frame()` / `step_key()` | A verb beside a line; a scope across AZ frames (namespace, Auto Scaling group); a "How it works" key sized to its text (`title=None` = 「処理の流れ」 when the steps are Japanese) |
| `tier()` / `terminal()` / `decision()` / `stack()` / `frame_stack()` | Stack layers; flowchart start/end and decisions; parallel copies; stacked scopes |
| `meta={"cross-ok": "1"}` / `{"jog-ok": "1"}` / `{"pad-ok": "top"}` / `{"gap-ok": "1"}` | Declare a deliberate crossing, step, mirrored-row gap or grid spacing in a frame; undeclared ones are `NG` |
| `label_box(...)` / `note_box(...)` / `legend(x, y, w, rows)` | One-line label / multi-line note / legend box (`title=None` = "Legend" or 「凡例」 by the labels' language; `rows` = `[(kind, color, label)]`, kind = `arrow`/`dash`/`box`) |
| `focus(k, shapes, W, H, opacity=0.6)` | Dim everything outside the focus area and outline it with one line (one even-odd path; no `<mask>`) |
| `timeline(title, columns, panels, rows, ...)` | Timeline of work by period (columns) and kind (rows), one panel per approach. Returns the whole `<svg>`; the title is drawn only with `show_title=True`, and the legend/dash/boundary words follow the labels' language |
| `svg(title, body, W, H)` / `translate(dx, dy, body)` | Whole figure / move a group of components |

Colours are `D.C[...]`; `D.dash()` is the dashed-stroke attribute; `D.text_width()` estimates
rendered width (East Asian characters count ~1.9x).

### CLI (`scripts/icons.py`)

| Command | Purpose |
|---|---|
| `icons.py search <words> [--kind ...]` | Icons whose name/category contains all words; output is copy-pasteable as a `spec` |
| `icons.py list [--kind ...]` | Every icon in the package |
| `icons.py fetch [--from <zip>] [--force]` | Download (or take a downloaded zip of) the pinned release, verify its SHA-256 and extract the SVG icons into the cache |
| `icons.py check` | Verify every alias in `icon-aliases.toml` resolves to exactly one icon (run after updating the pin) |

### Semantic audit CLI (`scripts/audit.py`)

Run `uv run --project scripts scripts/audit.py fig.svg audit.toml`. The manifest supports exact
`role.*`, `text.*`, `flow.*`, `relation.*`, `key.*` and `name.*` counts plus required and forbidden
relations matched by `source`, `target`, `flow` and `relation`. See
`assets/audit-manifest.example.toml`.

- `audit.py base.svg --emit > base.toml` writes a manifest from a reviewed base figure (every
  icon/frame name count and every typed arrow). Keep it beside the work and re-run it after any
  rewrite: an arrow lost while redrawing then fails as a missing relation.
- `audit.py focus.svg --same-base base.svg` fails when a figure derived from the base lost, added
  or moved an icon, frame or arrow. Text is not compared, so role lines may be reworded.
- `[[required_links]]` / `[[forbidden_links]]` (`from`, `to`, `count`, `both_ways`) judge an
  arrow by the resources its two ends touch, named as the reader sees them (resource name or
  official icon name). Use them for the relations of the source contract: they do not trust the
  `source=`/`target=` values typed into the drawing, so a dropped or misplaced arrow fails even
  when the figure's own typed metadata looks complete.
- A figure inside a page is `page.html#N` (the N-th `<svg>`, from 0).
- `render.py page.html` also checks the text against the figures (`doc-colour`, `doc-position`;
  see the style guide).

## Notes

- When several figures share one HTML page, give each figure a different `k` (id prefix).
  `render.py` detects duplicate ids and warns about `<image>`/`<mask>`/`<filter>`/`<foreignObject>`,
  which PowerPoint's "Convert to Shape" drops or flattens — this skill avoids all of them.
- Elements drawn after a filled container (such as a subnet) appear on top. Draw arrows that
  enter a container from outside last.
- `icons.py` rejects an icon SVG that has no drawable vector element, so a resolved but empty
  icon cannot silently become a blank space in the figure.
- **Generated SVGs embed the icon artwork; do not commit them to this skill directory.** The
  examples write their output to the current directory for this reason.
- Follow the AWS Architecture Icons usage terms (use in diagrams is allowed; do not redistribute
  the icon set itself).
- Component functions embed text as-is so that SVG markup such as `<tspan>` can be used. Pass any
  text that did not come from you (e.g. text received from a third party) through `esc()` first.

## Third-party licenses

Although this repository is released under the MIT No Attribution license, it depends on third-party packages that are installed or retrieved at install time, build time, or run time. These packages are licensed under their own terms, which you must accept to use them. Some of these licenses may be restricted by your company's open source policy, so please review them before proceeding.

The list below reflects the licenses identified in each package's documentation as of Amazon's most recent review. It is provided for convenience only and may not be complete or current; please check each package's download site for the latest licensing information.

* CairoSVG (https://courtbouillon.org/cairosvg): LGPL-3.0-or-later
* pyvips-binary (https://github.com/kleisauke/pyvips-binary): LGPL-3.0-or-later
