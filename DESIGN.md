# Design

Visual system for the Blueprint web app. It reproduces **VS Code "Dark Modern"** as the house
style (the audience lives in this chrome) and raises the craft to first-party quality:
a real type ramp, a spacing scale, layered dark elevation, and one committed accent. All values
are exposed as CSS custom properties in `static/vscode-theme.css` (the `--vscode-*` palette that
`vsc-ui-react` reads) and `static/app.css` (the semantic `--bp-*` layer + layout).

## Theme

Dark, single theme. Scene: an architect reviewing a governed design at a desk, in the same
window family as their editor and the Foundry portal. Editor-chrome shell: title bar → stepper
→ scrollable work canvas. Restrained color strategy — surfaces are neutral graphite; the accent
appears only on the current action, current selection, and state.

## Color

Base palette is VS Code Dark Modern. Semantic `--bp-*` tokens layer on top:

- **Surfaces:** editor `#1f1f1f` (canvas) · chrome `#181818` (title bar, stepper, terminal) ·
  raised `#252526` (panels, inputs) · code `#1b1b1b`.
- **Ink ramp:** `--bp-ink` `#e6e6e6` (headings) · `--bp-fg` `#cccccc` (body) ·
  `--bp-muted` `#9d9d9d` (secondary) · `--bp-faint` `#7c7c7c` (meta only, never body).
- **Accent:** VS Code blue `#0078d4`, hover `#026ec1`, link `#4daafc`. `--bp-accent-soft`
  `rgba(0,120,212,.15)` for selected/hover tints and the focus ring.
- **Status:** pass `#73c991` · warn `#cca700` · error `#f14c4c`, each with a soft tint for pills.
- **Borders:** hairline `rgba(128,128,128,.35)`; strong `rgba(128,128,128,.5)` on controls.

Contrast: body `#cccccc` on `#1f1f1f` ≈ 9:1; muted `#9d9d9d` ≈ 5.3:1. Faint tone is reserved for
≥12.5px meta, not prose.

## Typography

One family: the VS Code UI stack (`-apple-system, "Segoe UI", system-ui, …`). Monospace
(`ui-monospace, Menlo`) only for code, paths, and console. Fixed rem-ish px scale (product UI,
not fluid):

- Display / intent heading **22px/600**, panel heading **17px/600**, question **20px/600**,
  body **14px/400**, meta & labels **12.5px/500**, micro **11.5px**.
- Headings `letter-spacing: -0.01em`, `text-wrap: balance`. Prose capped at ~68ch; the reading
  measure (`--bp-measure` 720px) governs intent + interview, the wide measure
  (`--bp-wide` 1040px) governs the blueprint document.
- **No** uppercase-tracked eyebrows and **no** `NN ·` prefixes as section scaffolding. Ordinal
  numbers appear only in the stepper, where the four stages are a real sequence.

## Spacing & Shape

Scale (`--bp-s1..s8`): 4 · 8 · 12 · 16 · 20 · 24 · 32 · 48. Vary it for rhythm — panels breathe
at 24–28px, blocks separate at 20–24px. Radii: `--bp-r-sm` 6 · `--bp-r` 10 · `--bp-r-lg` 14.
Elevation is dark-appropriate and layered: `--bp-shadow` `0 1px 2px rgba(0,0,0,.32),
0 6px 18px rgba(0,0,0,.28)`; `--bp-shadow-lg` for the raised/hover state. Depth comes from
shadow + a hairline, never a colored side stripe.

## Components

`vsc-ui-react` (Fluent v9) owns the interactive controls — button, textarea, input, dropdown,
checkbox, badge, tabs, message bar, divider — so affordances match VS Code exactly. `app.css`
owns layout and the non-interactive surfaces: the stepper, panel headers, interview question &
choices, coverage pills, the blueprint markdown document, and the deploy console. Every control
carries default / hover / focus / selected / disabled; loading is a spinner glyph inline with a
label. Choices render as full-width selectable rows (hover lifts surface + accent border;
selected fills with accent-soft), the recommended one marked by label, not color alone.

## Motion

150–250ms, ease-out. Stage changes cross-fade with a 4px rise; the progress bar animates via
`transform: scaleX`; the thinking/deploy spinner rotates. Motion conveys state only — no
page-load choreography. Everything has a `@media (prefers-reduced-motion: reduce)` fallback that
collapses to an instant/crossfade.

## Bans (house)

No gradient text, no glassmorphism, no colored side-stripe callouts, no hero-metric tiles, no
identical card grids, no per-section uppercase eyebrows or numbered markers. Match-and-refuse.
