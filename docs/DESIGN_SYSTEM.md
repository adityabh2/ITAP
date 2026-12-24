# TALVO design system

What the frontend actually does today. The look is restrained enterprise: one solid indigo accent, neutral slate
surfaces, soft borders, subtle shadows, no decorative gradients.

| Where | What lives there |
| --- | --- |
| `frontend/src/styles/` (`index.css` imports, in order: `base`, `motion`, `dark`, `theme`, `sign-in`, `finish`, `premium`) | `base.css`: the token layer (CSS variables, light and dark), base rules, the `.input` / `.card` / `.th` / `.td` / `.label` / `.skeleton` component classes, entrance animations, dark-mode remaps, the reduced-motion rule |
| `frontend/tailwind.config.cjs` | Exposes the tokens as Tailwind classes; the accent and navy scales; the animations |
| `frontend/src/styles/tokens.ts` | The same tokens for JavaScript props (chart colours, `chartMotion()`, `prefersReducedMotion()`) |
| `frontend/src/components/ui/*` | The primitives. They are the only place that encodes control height, radius, focus, hover and disabled states |

`tailwind.config.cjs` is CommonJS on purpose: an ESM config is cached for the life of a running dev server on current
Node versions, so edits to it were not picked up until a restart.

## 1. Tokens

Dark mode is the `dark` class on `<html>`; every variable below has a second value under `html.dark`.

### Colour

| Token (CSS variable) | Tailwind class | Light | Dark | Used for |
| --- | --- | --- | --- | --- |
| `--brand` | `bg-brand`, `text-brand` | `#4f56e8` (accent-600) | `#5b6cff` | Primary buttons, selected states, navy badge, logo tile |
| `--brand-hover` | `bg-brand-hover` | `#4338ca` (accent-700) | `#818cf8` | Hover of brand fills |
| `--brand-soft` | `bg-brand-soft` | `#eef0ff` (accent-50) | `rgba(91,108,255,.16)` | Tinted backgrounds |
| `--success` / `-soft` / `-line` / `-ink` | `success`, `success-soft`, `success-line`, `success-ink` | `#059669` / `#ecfdf5` / `#a7f3d0` / `#047857` (emerald 600/50/200/700) | `#34d399` / 12% / 30% emerald / `#6ee7b7` | Passed, active, verified |
| `--warning` / … | `warning…` | `#d97706` / `#fffbeb` / `#fde68a` / `#92400e` (amber 600/50/200/800) | `#fbbf24` / 12% / 30% amber / `#fcd34d` | Pending, needs attention |
| `--danger` / … | `danger…` | `#dc2626` / `#fef2f2` / `#fecaca` / `#b91c1c` (red 600/50/200/700) | `#f87171` / 12% / 30% red / `#fca5a5` | Errors, failed, destructive |
| `--info` / … | `info…` | `#0284c7` / `#f0f9ff` / `#bae6fd` / `#0369a1` (sky 600/50/200/700) | `#38bdf8` / 12% / 30% sky / `#7dd3fc` | In progress, scheduled, informational |
| `--bg` | `bg-page` | `#f5f6fa` | `#0b0c16` | Page background |
| `--card`, `--card-solid` | `bg-card` | `#ffffff` | `#151729`, `#171a2e` | Cards; opaque surfaces (dialogs, tooltips) |
| `--raised` | `bg-raised` | `#ffffff` | `#1d2038` | Menus, popovers |
| `--inp` | (via `.input`) | `#ffffff` | `rgba(255,255,255,.05)` | Form control background |
| `--hov` | — | `#f5f6ff` | `rgba(91,108,255,.1)` | Hover wash, chart cursor |
| `--ink` | `text-ink` | `#0f172a` | `#e8eaf6` | Primary text |
| `--mut` | `text-muted` | `#64748b` | `#9aa1bd` | Secondary text, chart axes |
| `--line` | `border-line` | `#e4e7f0` | `rgba(255,255,255,.09)` | Borders, dividers |
| `--control-line`, `--control-line-hover` | (via `.input`) | `#e2e8f0`, `#cbd5e1` | 9% / 20% white | Field border, field border on hover |
| `--focus-ring` | `outline-focus` | `#5b6cff` (accent-500) | `#818cf8` | The focus indicator |
| `--c1` … `--c4`, `--c-other` | `CHART_TOKENS` / `SERIES` in `tokens.ts` | `#5b6cff`, `#d97706`, `#0d9488`, `#c026d3`, `#94a3b8` | `#7078f0`, `#b87a12`, `#16998b`, `#b952c8`, `#7c84a3` | Chart series in this fixed order; a fifth and later series fold into "Other" |
| `--good`, `--warn`, `--bad` | `CHART_TOKENS.good/warn/bad` | aliases of `--success`, `--warning`, `--danger` | same | Chart status colours (gauges) |
| `--grid` | `CHART_TOKENS.grid` | `#eceef6` | `rgba(255,255,255,.07)` | Chart grid lines |

The semantic colour classes are CSS variables, so Tailwind opacity modifiers (`bg-success/50`) do not work on them.

Scales that stay as plain Tailwind: `accent-50…900` (the brand hue), `navy-600…950` (sidebar and sign-in panel,
`navy-900` = `--sidebar`), and `slate` for neutral text, borders and fills. Feature pages still use `slate-*`,
`emerald-*`, `amber-*`, `red-*`, `sky-*` utilities directly; the "dark mode" block at the end of `index.css` remaps
those to the same dark values as the tokens, so both spellings render identically.

### Shape, size, depth, motion

| Token | Tailwind class | Value | Used for |
| --- | --- | --- | --- |
| `--radius-sm` | `rounded-control` | 8px | Buttons, inputs, selects, textareas, tab list, choice cards, error box, skeleton |
| `--radius-md` | `rounded-card` | 12px | Cards and panels, empty-state icon tile |
| `--radius-lg` | `rounded-dialog` | 16px | Dialogs, command palette |
| — | `rounded-full` | pill | Badges, progress bars |
| `--control-h-sm` / `--control-h` / `--control-h-lg` | `h-control-sm` / `h-control` / `h-control-lg` | 32 / 36 / 40px | Control heights (see Button, Input) |
| `--shadow-card` | `shadow-card` | two 1–3px layers at 4–5% | Cards at rest |
| `--shadow-raised` | `shadow-raised` | `0 4px 12px -2px` at 8% | Hovered card, chart tooltip |
| `--shadow-overlay` | `shadow-overlay` | `0 25px 50px -12px` at 25% | Dialogs, command palette |
| `--focus-width`, `--focus-offset` | — | 2px, 2px | Focus outline |
| `--duration-fast` | `duration-fast` | 150ms | Hover, press and colour transitions |
| `--duration-base` | `duration-base` | 200ms | `animate-fade-in`, card shadow, progress width |
| `--duration-slow` | — | 400ms | `animate-rise`, `animate-slide-in`, `animate-grow-x` |
| `--ease-standard` | `ease-standard` | `cubic-bezier(.16,1,.3,1)` | Entrances |
| `--disabled-opacity` | `opacity-disabled` | 0.5 | Disabled buttons, tabs, choice cards, checkboxes |

Legacy radius utilities still present in feature pages: `rounded-md` (6px, small inner items), `rounded-lg` (8px, the
same as `rounded-control`), `rounded-xl` (10px) and `rounded-2xl` (12px, the same as `rounded-card`). New code uses the
three token classes.

## 2. Component rules

### Focus
One indicator for everything: `:focus-visible { outline: 2px solid var(--focus-ring); outline-offset: 2px }` in the
base layer. Buttons, links, tabs, choice cards and checkboxes get it with no extra classes. Fields (`.input`) draw the
same 2px ring flush on their border (`outline-offset: -1px`, border in the ring colour) so it is not clipped inside
tables and scroll containers; a `div.input` wrapper (chip input) shows it while its inner input has focus.
Primitives do not define their own `focus:ring-*`.

### Button (`ui/button.tsx`)
- Sizes: `sm` 32px, `md` 36px (default), `lg` 40px, `icon` 32×32. Radius `rounded-control`. `text-sm`, medium weight.
- Variants: `primary`/`accent` (accent-600, hover accent-700), `secondary` (white, slate-200 border, hover slate-50),
  `ghost` (hover slate-100), `danger` (red-600, hover red-700), `link`.
- Disabled or `loading`: `opacity-disabled`, no pointer events; `loading` also shows a spinner and sets `aria-busy`.
- An icon-only button must have an `aria-label`.

### Input, Select, Textarea (`ui/form.tsx`, `.input`)
- Single-line controls are 36px high (the Button default) with `rounded-control`, a 1px `--control-line` border,
  `text-sm`, 12px horizontal padding. Textareas start at 80px. A utility on the element (`h-control-sm`, `w-auto`,
  `py-0`) overrides the default, as the pagination page-size select does.
- States: hover darkens the border; focus as above; `aria-invalid="true"` turns the border `--danger`; disabled is
  slate-50 with slate-500 text and a not-allowed cursor.
- `Field` gives a single control its `<label for>`, links the hint or error with `aria-describedby` and sets
  `aria-invalid` on error. Around a composite child (picker, group) it renders a labelled `role="group"`.
- A control outside a `Field` needs an `aria-label`; a placeholder is not a label.

### Checkbox (`ui/form.tsx`)
16px native checkbox tinted accent-500. The label text is tied to the input with `for`/`id` and `aria-labelledby`.
Disabled uses `opacity-disabled`.

### ChoiceGroup / ChoiceCard (`ui/choice.tsx`)
Card-style single choice (assessment type, exam mode, navigation, paper mode, question source, multi-select
scoring). `ChoiceGroup` is a `radiogroup` with a name; each `ChoiceCard` is a `radio` with `aria-checked`, named by
its title and described by its body text. Arrow keys move to and select the next card. Selected: accent-600 border
and 1px ring on accent-50; unselected: slate-200 border, darker on hover.

### Card (`ui/surface.tsx`, `.card`)
`rounded-card`, 1px border, `shadow-card`; `hover` adds `shadow-raised`. `CardHeader` is 20px/16px padding with a 15px
bold title and a slate-100 divider. `StatCard` has a 3px tone bar (accent, amber, red or emerald 500).

### Badge (`ui/feedback.tsx`)
Pill, 11px semibold, 1px inset ring. Tones: `slate`, `green` (success), `amber` (warning), `red` (danger), `blue`
(info), `teal` (brand tint), `navy` (solid brand). `StatusBadge` maps a status string to a tone in one table.

### Table (`ui/table.tsx`, `.th`, `.td`)
Header: slate-50 wash, 10.5px uppercase semibold slate-500, 12px/10px padding. Cells: `text-sm` slate-700, top
aligned, same padding. Rows are divided by slate-100 and tint accent-50/40 on hover. Wide tables scroll horizontally
inside the `Table` wrapper. Server-paginated lists end with `DataPagination`.

### Dialog (`ui/dialog.tsx`)
Radix dialog: `rounded-dialog`, `shadow-overlay`, navy-950/50 backdrop with blur, max height 88vh with a scrolling
body, a labelled close button, optional footer on a slate-50 strip. `ConfirmButton` wraps destructive actions.

### Tabs (`ui/tabs.tsx`)
A `rounded-control` slate-100 track with 32px triggers; the active trigger is white with a small shadow. Content
fades in.

### Empty, loading and error states (`ui/feedback.tsx`)
- `Loading`: `role="status"`, spinner with a text label and three skeleton lines. Use it for whole sections.
- Inline lists that load options (for example `MultiPicker` with `loading`) say "Loading…" until the request
  resolves and only then show their empty text.
- `EmptyState`: icon tile, a title, optional description and action. Say what is empty and what to do next.
- `ErrorBox`: `role="alert"`, danger tokens, the error message and an optional "Try again".

### Motion and reduced motion
- Tailwind animations in use: `animate-fade-in` (200ms), `animate-rise` (400ms; dialogs, hub panels, sign-in card),
  `animate-slide-in` (mobile sidebar), `animate-grow-x` (bars), `animate-shimmer` (skeleton), plus the built-in
  `animate-spin` and `animate-pulse`.
- CSS-only effects in `index.css`: `rows-in` (table rows fade in), `stagger` (stat tiles rise in turn), `reveal`
  (cards fade in on scroll where `animation-timeline` is supported).
- `@media (prefers-reduced-motion: reduce)` sets `animation: none`, `transition: none` and `scroll-behavior: auto`
  on every element, which covers all of the above and inline SVG animations. JavaScript motion checks the same
  query: `CountUp` shows the final number at once and Recharts series take `{...chartMotion()}`.

### Charts
Colours come from `CHART_TOKENS` / `SERIES` (`src/styles/tokens.ts`), never from hex values. Series colours are used
in the fixed order c1 to c4. Every chart has a tooltip and a text label so colour is never the only signal.

### Page layout (24 Dec 2026)
- One page header with at most one primary button. The menu, not the page, carries navigation.
- A dashboard has at most six figures. A figure appears once; if a chart shows it, no card repeats it.
- `StatCard` uses the brand colour only; `tone` marks a figure that needs a look, never decoration.
- Chart colours have one meaning: blue is done or good, grey is open or neutral, amber needs a look.
- A row of counts for one object (stages of a job, account states) is one strip, not a card for each.
- Destructive actions come last on a page.
- `.overflow-x-auto` is `position: relative` by default, so hidden labels in a table cannot widen the page.

## 3. Do and don't

Do
- Build screens from `@/components/ui` primitives and let them set height, radius, focus and disabled states.
- Use the semantic classes (`success`, `warning`, `danger`, `info`, `brand`) and the token radius, shadow and
  duration classes in new code.
- Give every control an accessible name: `Field`, a `<label>`, or `aria-label`; name icon-only buttons.
- Show a loading state while data is in flight, then the empty state.
- Pass chart colours as `CHART_TOKENS.*` and spread `chartMotion()` on animated series.

Don't
- Don't write raw hex colours or `bg-[#…]` in components.
- Don't add `focus:ring-*` or `focus:outline-none` to an interactive element; the global outline is the indicator.
- Don't use decorative gradients, glows or coloured shadows.
- Don't use a placeholder as the only label, or colour as the only status signal.
- Don't add an animation without confirming it stops under reduced motion; JavaScript animations must check
  `prefersReducedMotion()`.
- Don't use opacity modifiers on the semantic colour classes (they are CSS variables).

## 4. Known leftovers

- Feature pages keep their existing utility classes (`rounded-md`, `rounded-lg`, direct `slate`/`amber`/`red`
  utilities). They render the same as the tokens but are not yet spelled with the token classes.
- The danger button stays `red-600`/`red-700` in both themes (white text needs the darker red), so it does not use
  `--danger`, which is lighter in dark mode.
- `.brand-gradient` and `.gradient-text` are historical class names for a solid brand fill and plain ink text.
- The command-palette search input and four older checkbox/row controls in feature pages still carry their own
  `outline-none` / `focus:ring-*` classes.

## 5. Added 24 Dec 2026 (two workspaces)

- `WorkspaceSwitch`: the only place that changes the workspace. It is not shown to people with one workspace.
- `FlowSteps`: every step-by-step form uses it. `reached` locks later steps; `complete` lets any step open and ticks finished ones.
- Sign-in styles (`auth-*`) live in `styles/sign-in.css` only. The animated scene is decoration and hidden from screen readers.
- Motion: CSS animations stop with `prefers-reduced-motion` (one rule in `premium.css`).

## 6. Added 25 Dec 2026 (depth)

- 3D is CSS only (`styles/depth.css`); no library was added. `Hero3D` is the banner of the four dashboards: a ring with one real percentage and
  up to two real figures. Use `inPage` when the page already has its heading above.
- `useTilt` leans a card towards the mouse pointer, never on touch. Figures are tilted only while pointed at, so text stays sharp.
- `DateStrip` shows dates as small calendar sheets; with `onSkip` each one is a button.
- With `prefers-reduced-motion` every animation and transition stops; the resting state is complete.
