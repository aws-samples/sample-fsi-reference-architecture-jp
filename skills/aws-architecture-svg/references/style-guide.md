# Architecture diagram conventions

Rules settled from feedback on customer-facing figures. Follow them from the start.

## Specifying icons

- Specify an icon by its official name (`icon("Amazon Aurora")`). Case and a leading Amazon/AWS
  are ignored. Common ones have a short alias (`"ec2"`, etc.) in `assets/icon-aliases.toml`.
- When you cannot find a name, search with
  `uv run --project scripts scripts/icons.py search <words>`. The output `kind:name @Category` is
  usable verbatim as a spec.
- When the same name exists in two categories (different background colour), pick one with
  `name @Category`. When a service and a resource share a name, pick with `service:name` /
  `resource:name`.
- After updating the pinned Asset Package release, run `icons.py check` once to confirm the short names
  still resolve.

## Theme (colours, fonts, frames)

- Colours, fonts and frame styles come from `assets/themes/default.toml`. Do not hard-code
  colours or fonts. To change the body colour or font, make a theme and switch to it
  (`D.use_theme("name")`).
- Reference colours as `D.C[...]` (`migration` / `mgmt` / `compute` / `storage` / `line` /
  `focus`, etc.). The dashed-stroke attribute is `D.dash()`.
- Frames are chosen by the `kind` of `group(kind, ...)` (`cloud`/`region`/`vpc`/`private`/`public`/
  `account`/`az`/`security_group`/`asg`/`datacenter`/`server`/`generic`). Keep line style, colour
  and fill in the theme; the figure only names the kind.

## Figures used in PowerPoint

- When the figure will finally be edited as shapes in PowerPoint, some SVG elements disappear or
  flatten under "Convert to Shape". This skill draws without them. Keep two things:
  - **Inline icons as vector shapes** (`icon()` does this). Embedding an icon with
    `<image href="data:...">` makes only the icon disappear when converted to shapes.
  - **Draw emphasis with `focus()`** (one even-odd path). A `<mask>` becomes a single solid white
    sheet when converted to shapes.
- `render.py` warns on `<image>`/`<mask>`/`<filter>`/`<foreignObject>`. A figure with a warning
  will break in PowerPoint.

## Role of a figure

- **The first figure shows the architecture only**: element names, arrow numbers and minimal
  roles. No explanatory text, callouts or values.
- **Per-topic figures overlay key points on the same base**. Do not redraw the architecture;
  dim the relevant area with `focus()` and replace the node's role (lower line) with the point.
  Use the figure in the body text (do not leave a figure unexplained). Build both figures from
  one function and prove it with `audit.py focus.svg --same-base base.svg`: every icon, frame and
  arrow of the base must still be there, unmoved. Only text and dimming may differ.
- **No title inside the SVG by default.** The point of the figure goes in the caption below the
  figure in the document (HTML `<figcaption>`, "Figure 1. ..." in a paper), one line that does not
  repeat the figure's explanation. `svg(title, ...)` still takes the title, but only as the
  accessible name (`aria-label`); draw it with `show_title=True` only when the user asks for a
  title in the figure. An SVG without a built-in title is easier to reuse.
- **Write every word in the document's language.** The helpers' fixed words ("How it works",
  "Legend", the timeline's dash and boundary labels) follow the figure's own labels: leave
  `title=None` and a Japanese figure gets 「処理の流れ」「凡例」. The `english-fixed-word` lint
  rejects an English fixed word left in a Japanese figure.
- Do not restate the same content as another figure type (flow, timeline). If overlaying the
  architecture suffices, do not make another figure.
- Communication paths (ports, endpoints) may be a separate "network path figure" from the
  process-flow figure, because the subject differs.

## Resources are an icon plus a name

- **A resource is basically just its icon with the name below** (`node()`). The card style
  (`card()`) with an icon at top-left remains for figures that put role/point text inside a card;
  use one style consistently within a figure.
- **Rectangles are for enclosing things**: cloud / region / VPC / subnet / on-premises
  (`group()`), and containers where another resource belongs inside (e.g. an EC2 instance with
  its EBS volume; a server with an agent on it). The enclosure's name (icon + name + role) goes at
  top-left.
  - Replacing everything with icons is not always right. Groups with a belonging relationship
    (every EBS belongs to an EC2) read better as enclosures. Judge by both layout balance and
    the logical relationship.
- No rounded corners. Group icons sit flush in the top-left of the frame.
- **Separate the name from the role**. Name lines are bold; the last line is the role (plain,
  grey).
  - Keep the whole name bold even when it wraps. Do not spill the latter half of a name into the
    role line.
  - The name is the resource type (service name); the role goes on the line below. Services use
    the official name (AWS Systems Manager, etc.).
- **Write the role the same way for nodes of the same kind** (e.g. VPC endpoint roles all as the
  service name). Note type differences (interface/gateway) only on the exceptions, and add a
  caption.
- **Put every instance and interface endpoint inside a subnet**. Regional resources (snapshots,
  AMIs, S3 buckets) go outside the subnet.
- **Draw things that do not belong to a subnet as not belonging**. Place S3 gateway endpoints,
  the internet gateway and the virtual private gateway on the VPC boundary line.
- Icons on a boundary line: declare the exact frame with `boundary="VPC"` (or its actual label),
  and write the name at bottom-right/bottom-left so it does not overlap the line
  (`side="right_below"` / `"left_below"`). The exception applies only to that named frame; an
  accidental intersection with another frame remains an error.
- Choose the label side so no line crosses the name (below / above / left / right).

## Layout (what the eye notices)

- **Align things of the same kind**. Make several instances (enclosures) the same size, and align
  their columns (x) and rows (y). Align the order inside an enclosure too.
- Make repeated layout expectations executable. Give a parent frame `meta={"key": "scope"}` and
  children `meta={"member_of": "scope"}`. Add `align="x:set"` or `"y:set"`,
  `distribute="x:set"` or `"y:set"`, `centre_in="scope"`, and
  `symmetry="x:set"`/`"y:set"` where those properties are intentional. Use `grid_positions()` and
  `repeat()` for repeated cards and inventories; do not copy coordinate series by hand.
- Centre things you cannot align within their area; do not push them half-way to an edge.
  In particular, a subnet containing one direct resource must centre that resource horizontally;
  `render.py` reports `off-center` when it is visibly displaced.
- **Centre elements inside an enclosure** vertically and horizontally, between the enclosure name
  (top-left) and the enclosure's lower edge (`instance_box()`).
- **Keep the figures in one document consistent in orientation and style**. If the architecture
  stacks subnets vertically, the network path figure does too.
- **Keep margins**. Space enclosures away from the subnet frame on all sides (more at the top for
  the subnet name; aim for 28 at the top, 14+ left/right/bottom). Do not crowd unrelated things.
- Do not put text, circled numbers or labels on a frame or boundary line (including the gap
  between a subnet and the VPC).
- Overlay notes follow the same rule. If a label box would cross a frame or arrow, place no box
  and instead colour the node's role / arrow label bold.

## Arrows

- **Set the whole placement before routing**: identify the source, destination and transit tier.
  If a route needs a perimeter detour or three or more bends, do not patch the polyline; move the
  upstream node between its targets and redraw the layout.
- **Choose the exit side and label side together**. A downward path leaves the icon's bottom edge,
  while its name goes above or beside it. Never let a line pass through a label below its icon or
  make the label's ownership ambiguous.
- **Independent arrows must not share a collinear run**. Overlapping them before they split looks
  like an accidental branch. `render.py` reports a repeated point as `zero-segment` and a shared
  run as `arrow-overlap`.
- In the final PNG, trace each arrow separately from source to arrowhead. Check its exit, bends,
  distance from frames and other lines. If "from where to where" becomes unclear, return to the
  placement rather than adding another bend.
- **For one managed service selecting subnets in several AZs** (such as an Application Load
  Balancer), use one `span_box()` across the AZ columns when node-level behaviour is not the topic.
  Keep its fill transparent (the default) so the AZ context remains visible, and place its top
  below every AZ/group heading. Do not repeat a relationship already obvious from the enclosing
  frames (for example, "selects the AZ a / AZ c subnets") in `sub`; use `sub` only for non-obvious
  behaviour. Draw per-AZ nodes only when their node-level behaviour matters.
- **Prefer orthogonal routes**: build arrows from horizontal and vertical segments. Use
  `edge()` to leave/enter the correct side of an icon and `route()` / `connect()` to make a
  right-angle route. `edge()` retains its side, and `connect()` fails when the first segment does
  not leave that side or the final segment does not enter it (for example, arriving horizontally
  at a top edge). A diagonal is allowed only when it is genuinely clearer; opt in with
  `arrow(..., diagonal=True)`. Unapproved diagonal segments fail the layout check.
- **Draw an arrow as one line from source to destination**. Do not stop at an intermediate icon
  (Direct Connect, Transit Gateway) and hand off to another arrow. To show a path through a point,
  keep one line passing over the icon (`node(bg=...)` lays a background under the icon to hide the
  line behind it).
- **Draw connectivity (Direct Connect / VPN / peering) apart from traffic**. Between on-premises
  and the VPC, use a double-headed "interconnected" arrow (`arrow(..., start=True)`) with a label
  only; draw individual traffic arrows separately, source to destination. Do not draw transit
  points (DX gateway, Transit Gateway, attachments) unless they are the topic.
- **Separate multiple arrows from the same source**: give them different exits and paths so each
  can be followed, rather than fanning out from one point as if branching.
- **Only one-to-many or many-to-one**. Avoid many-to-many. If two instances each use the same
  three endpoints, place the endpoints between them and enter from the left for one and the right
  for the other (two one-to-many groups), or enclose the destinations in one box and draw
  many-to-one to the box (caption that all inside are used). If you omit crowded traffic, say so in
  the caption.
- **Keep directions consistent**: if the outgoing direction is down, let incoming arrows enter
  from the top.
- Start and end arrows at an icon's (or card's) edge, not at a group frame (except the
  interconnection double-arrow, which joins frame to frame).
- **Colour = the actor of the traffic or operation**. State it in the legend. Migration service:
  `C["migration"]`; Systems Manager etc.: `C["mgmt"]`; DNS/auxiliary: `C["line"]` (grey);
  interconnection: `C["network"]` (thick, double-headed).
- **Dashed = only some servers / only under a condition**. Do not use dashed for anything else.
  State it in the legend.
- **Write ports with the protocol**: "TCP 443", "TCP 1500", "TCP/UDP 53". Bare numbers do not
  convey what they are.
- Put the step number (circled) on the line, and **its text right next to the number** (do not
  move the step list to the legend).
- Circled numbers are only for the figure's steps. Do not reuse the body's question numbers
  (Q1-) or another figure's sub-steps; subordinate sub-steps as "6-1".

## Compatibility table with overlaid arrows (table + state transition)

The pattern for showing a state you can tabulate (version combinations and support status) being
traversed by upgrade operations (`example_matrix.py`).

- **Cell = state** (e.g. a runtime version x library version combination). Supported is green, unsupported is grey. Put the cell text (e.g. "OK" / "not supported") at top-left,
  dots and arrows at the right of the cell so they do not overlap.
- **Dot = a state passed through**, **one arrow = one operation**. Current cell has a black
  outline, target a green one, with "N operations total" beside the dot.
- Operations that skip a row/column (not passing through intermediate states) use an **arc**; put
  no dot on the skipped cells. A straight line through them reads as "passed through".
- Numbers and durations are **labels per arrow** (`pill("① about 2 h")`), on the line inside the
  cell, clear of arrowheads, frames and other lines.
- Operations that run but are unsupported use a grey dashed line and an "unsupported" label.
- Do not restate the same thing in a second table.

## Timeline (work periods and the downtime window)

The pattern for showing which work falls inside/outside the downtime window per approach
(`timeline()`, example `example_timeline.py`).

- **Horizontal = period** (before / downtime window on the day / after), **vertical = kind of
  work**. Stack a panel per approach; row headings are shared across panels.
- Box numbers / marks / colours / dashes **match the architecture figure in the same document**.
- **Do not make box width proportional to duration** (it varies by environment). Show only order
  and inside/outside the window, and say in the caption that durations are not shown.
- The downtime window boundary is a red dashed line; state it in the legend. Place text with no
  box (e.g. "no additional downtime") with `notes`.
- Do not make a timeline for content the architecture overlay already covers. Use it only when the
  period and downtime window are the topic.

## What to draw

- In a network path figure, do not draw the service behind a VPC endpoint, as a rule. If you do,
  draw the resource the operation targets (an S3 bucket).
- Do not add "API" and similar to only some nodes and break the consistency.

## Emphasis (overlay)

- Bracket the focus area with **one polygon**, generously. Do not use scattered separate frames.
- The outline is a conspicuous colour (`C["focus"]` = #0972D3, width 2.6). Black is not visible.
- Route the outline through the gaps so it does not cut icons, text or circled numbers, and so it
  encloses whole frames or stays inside one (`focus-cut`). When no outline can do that, do not add
  one: dim the parts outside the point and reword the role lines instead.
- Dim outside the frame but keep it **readable** (`opacity=0.6`).
- Put overlay labels/notes inside the focus frame. Show points by colouring the node's role line
  bold (`node(..., role_color=...)`).

## Text

- Figures are shrunk on the HTML page, so make text large in the SVG. Guide: name 9.2, role /
  arrow label / legend 8.6, group name 9.2, figure title (only when drawn) 11.5.
- If text overflows, widen the layout rather than cutting text (widen the group frame and shift
  the whole thing, `translate()`).

## Source contract and machine-audited reproduction

Before reproducing a published figure, write a source contract before writing coordinates. Record
the URL and retrieval date, exact services and cardinalities, global/Region/VPC/AZ/subnet scope,
required and forbidden directional relationships, source limitations that must remain visible, and
the visual grammar being reproduced. Do not silently "improve" a source-faithful benchmark so that
its defects disappear; label the limitation or create a separate corrected derivative.

Give important elements stable `data-key` values through `meta`. Every meaningful connection uses
`flow`, `source`, `target` and `relation`; colour and line style remain visual encodings, not the
semantic record. Copy `assets/audit-manifest.example.toml`, then run `audit.py` before `render.py`.
The completion sequence is fixed:

1. source contract and current AWS-documentation check
2. typed semantic audit
3. geometry and measured-text layout audit
4. Cairo render and full-image review
5. tampered-copy rejection test (missing element/relation, wrong direction/scope, or forbidden item)

## Semantic architecture review (required before layout review)

A diagram that is geometrically clean can still describe the wrong architecture. Review every
figure, not only the one that received feedback:

- **State the end-to-end story first**: identify the input/actor, the operation or traffic, the
  persisted result, response/notification, and monitoring where applicable. Do not stop halfway.
- **Check service scope and containment** against current AWS documentation: global edge, Region,
  VPC, selected subnet and Availability Zone are different. Do not place a Regional managed
  service in a subnet merely because an application calls it.
- **Represent managed multi-AZ placement accurately**. If a service selects subnets (for example,
  an Application Load Balancer or a VPC-access OpenSearch domain), show its nodes/endpoints in the
  selected subnets or explicitly use a labelled multi-AZ abstraction.
- **Read every arrow as a sentence** (`source sends/uses/configures destination`). Distinguish
  traffic, data flow, query direction, replication, configuration/association and monitoring.
  Record that sentence with `source=`, `target=`, `flow=` and `relation=` on `arrow()`/`connect()`;
  do not infer it later from colour or geometry. Do not turn dependencies into a false serial
  pipeline.
- **Account for every element**: every icon must participate in a drawn relationship or have an
  explicit contextual label. Remove decorative or unexplained services.
- **Use current official names** from the fetched Asset Package and current AWS documentation.
  For a capability within a service, label the capability rather than inventing a separate hop.
- **Check completeness and consistency across figures**: entry points, return paths, storage,
  failure/notification paths and scope must agree with the title and caption.
- For any uncertain placement, name or relationship, verify it in current AWS documentation before
  presenting the diagram. Record material decisions in the work notes.

## Checks

`render.py` is the gate before a figure is presented. It first runs structural checks and
`layout.py`, which reports `NG` for out-of-view elements, crossed group frames, undeclared frame
straddling, unknown/outside parents, duplicate keys, misalignment, uneven-gap CV, off-centre
placement, asymmetric pairs, overlapping icons/labels, opaque span boxes, span boxes covering
group headings, unapproved diagonal or zero-length arrow segments, collinear runs shared by
independent arrows, arrows crossing icons or labels, lines running along a label
(`label-clearance`), step numbers or labels touching a frame line (`frame-clearance`), and
legends or notes touching the view edge (`view-margin`). With the `png` extra, text boxes use
widths measured by Cairo and Pango (the wider of the two) with the first font in the figure;
without it, the result explicitly reports estimated widths. The extra also draws the figure with
cairosvg and librsvg and reports `engine-diff` where the two images disagree. Fix every `NG`; a warning about `<image>`/`<mask>` etc. must also be
fixed for PowerPoint output.

Consistency rules (each came from a fault a reviewer found by eye):

| Rule | NG when | Fix |
|---|---|---|
| `marker-color` | an arrowhead's fill differs from its line colour | define a marker per line colour with `markers(k, {name: colour})` and use it |
| `arrow-crossing` | two different arrows cross | move icons or reroute (add an icon if needed); `meta={"cross-ok": "1"}` only when no layout avoids it |
| `near-misaligned` | icon centres differ by 0.5–6 px in x or y | put them on the same row/column |
| `off-axis` | an arrow meets an icon 0.5–6 px off its centre axis | aim at the icon centre |
| `jog` | an S-shaped arrow steps 15 px or less, or less than the icon size when it joins two icons | align the two ends; `jog-ok` only for a deliberate step |
| `hidden-arrow` | an arrowhead lies under an opaque shape drawn later | draw the shape first, or end the arrow at its edge |
| `dangling-arrow` | an arrowhead points at nothing (no icon, label or frame edge) | end it on the thing it reaches |
| `on-frame` | an arrow runs more than 20 px within 5 px of a frame edge | move the line clear of the frame |
| `off-concentric` | an outline around one frame has unequal margins | use the same margin on all sides |
| `legend-missing` | an arrow's colour/dash style has no legend sample | add a legend row, or use an existing style when the meaning is the same |
| `bare-number` | a large digit outside a circle, or "1 x  2 y" numbering in text | use `step()` circles and a keyed "How it works" list |
| `excess-padding` / `excess-margin` | an empty band inside a frame, or on the canvas, is wider than `max_padding` | shrink the frame/canvas or move the content |
| `excess-gap` | two neighbouring resources in one row or column of the same frame are more than `max_gap` apart (icon + label boxes) | move them closer, and shrink the frame with them |
| `onarrow-overlap` | a step circle, pill or caption touches another one or a resource (2 px, `ONLINE_CLEAR`) | move the caption beside the step, or the step along the line |
| `uneven-row` | 3+ resources in one frame row that no arrow links are spaced unevenly (both icon pitch and clear gaps vary by more than 12 px) | use one pitch for the row |
| `english-fixed-word` | "How it works", "Legend" or another English fixed word in a figure whose text is Japanese | leave `title=None` (Japanese word chosen automatically) or pass the Japanese word |
| `unsupported-glyph` | a character outside Latin, general punctuation, arrows, circled digits and CJK (it may render as an empty box) | use a common character ("…", "→", "—") or draw it |
| `focus-cut` | a `focus()` outline crosses a frame line, or cuts through an icon, label or note | enclose whole frames, or drop the outline and dim the rest |
| `aws-on-premises` | an AWS managed service (EMR, DMS, Kinesis ...) is drawn inside an on-premises / data centre frame | draw the on-premises source there and the service in the AWS Cloud; agents and appliances (Outposts, Storage Gateway, DataSync, Snow) are allowed |
| `aws-outside-cloud` | an AWS service is drawn outside the AWS Cloud frame | move it inside |
| `managed-in-subnet` | S3, DynamoDB, API Gateway, SQS, SNS, EventBridge, Bedrock and other services that never run in a subnet sit inside a subnet frame | put them in the Region outside the VPC; draw a VPC endpoint for a private path |
| `step-duplicate` | one step number is drawn on two lines | number each line; `step-ok` for one step on parallel lines |
| `short-name` | an AWS service is named without its Amazon/AWS prefix ("Lambda", "API GW") | use the official name or its common form ("Amazon S3") |
| `label-side-mixed` | resource names sit on four sides of their icons, or on three with many exceptions | put names below; use another side only where a line needs the room |
| `caption-repeats-role` | a line label repeats the role line of a resource (both say 「入力データ」) | keep one; a line label says what flows |
| `vendor-icon` | a third-party product (Redis Enterprise Cloud, Salesforce, Datadog ...) is drawn with an AWS service icon | use a generic icon (server, SaaS, client) with the product name |
| `legend-in-frame` | the legend is inside a group frame | place it outside every frame |
| `orphan-icon` | two or more resources take part in no arrow | connect them, or gather supporting services (monitoring, keys) in one frame of their own |
| `text-out-of-view` / `cell-overflow` | plain text (table cells, notes) runs past the figure edge or past its cell | wrap or shorten it, or widen the column and the canvas |
| `legend-far` | the legend is more than twice `max_padding` away from the drawing | move it next to the drawing |
| `legend-wide` | a legend or note box is much wider than its text | pass `w=None` so the box fits its text |
| `unknown-exemption` / `exemption-overuse` | a made-up `*-ok` declaration, or more than 3 exemptions in one figure (`render.py` lists every exemption as WARN) | fix the layout; keep exemptions for the rare deliberate case |
| `exemption-no-reason` | `scope-ok`, `dead-end-ok` or `empty-ok` is declared as "1" | write the reason as the value (`meta={"dead-end-ok": "responses are out of scope"}`) |
| `global-in-region` | a global service (CloudFront, Route 53, IAM, IAM Identity Center, Organizations, Global Accelerator, Shield) is drawn inside a Region, VPC, AZ or subnet frame | put it in the AWS Cloud frame, outside every Region |
| `step-sequence` | the step numbers drawn skip a number (1, 3) | number the drawn steps 1..N |
| `focus-split` | a figure has two or more focus outlines | bracket the point with one polygon, or make a second focus figure |
| `detour` | an arrow bends more than twice, or is longer than 1.8 x the distance between its ends + 60 px | put the two ends on a shared row or column first, then draw the arrow; `route-ok` only when the long way is the point |
| `heading-clearance` | another frame's line runs through or within 3 px of a frame heading | start the nested frame below the parent's 26 px heading band |
| `empty-frame` | a frame under 80 px tall holds nothing but its own heading (a single item drawn with `card()`) | draw the item with `node()` or `state()` |
| `step-mismatch` | a step number is in the "How it works" key but not on the figure, or the other way round | place the missing circle, or drop the key line |
| `end-clearance` | an arrow starts or ends inside (or within 1 px of) a label | start below the label: `edge(..., below=)` |
| `stack-clearance` | a step, label or icon sits on the visible edge of a frame stacked behind a `frame_stack()` | move it clear of the back frames |
| `short-arrow` | a line with heads at both ends is shorter than 36 px (heads collide) | lengthen the line or keep one head |

Padding is a parameter: the theme's `[layout]` sets `padding` (default gap used by
`fit_group()`) and `max_padding` (the limit, default 40 px); `svg(..., max_padding=)` overrides
it per figure. Inside a frame the top gap is measured below the 26 px heading band; on the canvas
it is measured from the top edge, or below the title line when `show_title=True` drew one. When a gap exists because the content mirrors a row in a
sibling frame, declare it on that frame with `meta={"pad-ok": "top"}` (or `"top,bottom"`), and
only then. Give a frame its background through its kind's `fill` in the theme (`[groups.<kind>]`),
not as a separate rectangle, which will not follow when the frame is resized.

Padding and icon spacing are one decision: a tight frame around widely spaced icons looks
unbalanced. `max_gap` (theme `[layout]`, default 80 px, about twice `max_padding`;
`svg(..., max_gap=)` per figure) caps the clear space between neighbours. What sits between
them counts as used space: pills, steps and labels by their width, and each arrow that crosses
between them by 40 px (`CROSS_CLEAR`, 20 px each side of the line). A sub-frame between them,
or a row whose columns are occupied above and below by other frames or nodes, is structure and
is not checked. When a wider gap is a deliberate grid, declare it on the frame with
`meta={"gap-ok": "1"}`; otherwise shorten the gap. A long arrow that carries a meaning ("critical
alarm rule", "TCP 443") is better labelled with a `pill()` than declared. A text-only box (the
"How it works" key, notes) must not carry a loose right side either; build it with `step_key()`,
which sizes every column to its longest entry and wraps the note to the list width.

### Flow-diagram building blocks

| Need | Use |
|---|---|
| A Step Functions workflow and its states | `group("workflow", ...)` + `state(x, y, w, icon, name)` (also for small leaf boxes such as pods) |
| Phases of one flow ("request", "callback") | `group("lane", ...)`: a shaded band without a border |
| A short verb beside a line ("poll", "trigger") | `caption(x, y, text)`: italic, checked like a pill |
| A scope that cuts across AZ / subnet frames (namespace, Auto Scaling group) | `span_frame(x, y, w, h, label, icon_name=)` |
| N senders joining one entry ("Tenant 1, 2, …, N") | marker-less stub arrows into one trunk, then a single arrow to the target (a bus) |
| The same sub-diagram twice (mirrored Regions) | one function that draws it, called with an offset and a key suffix |
| A layer of an application stack (web tier, API tier) | `tier(x, y, w, h, icon, title, frame=)`: icon and title centred |
| Flowchart start / end and decisions | `terminal(cx, cy, text)`, `decision(cx, cy, text)`; label branches with `caption()` |
| N parallel copies (Batch jobs, workers) | `stack(cx, cy, icon, name, role, n=3)`: the front icon is the node |
| Scopes of one kind stacked behind each other | `frame_stack(kind, x, y, w, h, titles)`: only the front frame holds content |

`text_width()` estimates by character class (narrow, wide, capitals and digits, CJK; bold x1.04)
and stays within about 10 % of the measured width for Latin text; `render.py` re-measures before
checking.

Text about a figure (`render.py page.html`): a colour a paragraph names for 図N / Figure N must be
drawn in that figure (`doc-colour`), and a colour put at a position (「左下・灰色」) must be drawn
there (`doc-position`). Position words without a colour and 「quoted」 names the figure does not
carry are WARN: re-read them whenever the figure is relaid.

Small boxes: a span box (for example an ALB across AZs) is the icon plus a short label
("ALB"); arrows go to the icon centre, never to the box edge. Numbered steps are `step()`
circles on the line they describe, keyed in a "How it works" panel with the same circles.

After the machine check, render and open the PNG yourself after every change. Review:
- text overflow; lines overlapping text/circled numbers (a line crossing a name)
- same-kind things aligned; element-to-frame margins not too tight
- arrows from one source not looking like a branch; labels not on frames/row boundaries
- orientation and notation consistent with the other figures in the document
- arrows not broken mid-way; no many-to-many
- the focus frame not cutting icons or text
- a later fill (subnet etc.) not hiding an arrow (draw arrows entering from outside last; draw a
  line passing over an icon first and hide it with `bg`)
- `render.py` not warning about `<image>`/`<mask>` etc. (especially if the figure is for
  PowerPoint)

Do not present the figure until both the machine and visual checks are complete. The reader's
review is for preference and feedback, not the first quality check.
- Re-rendering with the same file name can show a stale image in the viewer; change the name with
  `--tag`.
