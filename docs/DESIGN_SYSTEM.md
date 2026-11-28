# Ledger: coolkit design system

Ledger is a calm, neutral, data-dense UI. It is light by default, has a matching dark theme, and keeps colour for meaning.

**Source of truth:** `frontend-src/src/styles/tokens.css`. This document explains how to use those tokens. If the two disagree, fix the CSS first and then update this doc. Never put a hex value in a component.

Related skills: `ck-ux-principles` (screen and UX rules), `ck-ui-a11y` (accessibility), and `ck-design-to-code` (implementation).

---

## 1. Theming

| Selector | Theme |
|---|---|
| `:root`, `[data-theme="light"]` | Light (default) |
| `[data-theme="dark"]` | Dark |
| `:root:not([data-theme])` + `prefers-color-scheme: dark` | Dark (follows the OS) |

Set `data-theme` on `<html>` when the user picks a theme explicitly. Remove the attribute to follow the OS again. The dark values appear twice in `tokens.css`, once for `[data-theme="dark"]` and once for the media query. Keep those two blocks identical.

## 2. Colour

| Token | Light | Dark | Use |
|---|---|---|---|
| `--bg` | #F7F7F5 | #0E1012 | App background, kanban columns |
| `--surface` | #FFFFFF | #16191C | Cards, tables, inputs, sidebar |
| `--surface-2` | #F1F1EE | #1D2125 | Table header, hover, active nav, secondary fills |
| `--border` | #E4E4DF | #2A2F34 | Control borders, dark card border |
| `--border-subtle` | #EDEDE9 | #22272B | Row dividers, light card border |
| `--text-primary` | #18181B | #ECEDEE | Body, headings |
| `--text-secondary` | #52525B | #A1A7AE | Labels, secondary copy, table headers |
| `--text-tertiary` | #71717A | #7D848C | Meta only. **Only on `--bg`/`--surface`** |
| `--accent` | #0F766E | #2DB39E | See accent rules |
| `--accent-hover` | #0B5F58 | #4CC7B3 | Primary button hover |
| `--accent-subtle` | #E6F2F0 | #12302C | Selected row/item background |
| `--on-accent` | #FFFFFF | #06201C | Text/icons on accent fill |
| `--focus-ring` | accent @ 40% | accent @ 50% | Halo only (see Focus) |
| `--focus-outline` | = accent | = accent | Solid focus indicator |
| `--success` / `-bg` | #15803D / #EBF7EE* | #4ADE80 / #13291C | |
| `--warning` / `-bg` | #B45309 / #FDF3E4 | #F5B547 / #2E2312 | |
| `--danger` / `-bg` | #B91C1C / #FCEBEB | #F87171 / #301617 | |
| `--info` / `-bg` | #1D4ED8 / #EAF0FD | #7AA2F7 / #16213A | |
| `--interview` / `-bg` | #7C3AED / #F1EBFD* | #A78BFA / #241A3A* | Interview stage only |
| `--chart-1..4` | #0F766E #64748B #94A3B8 #CBD5E1 | #2DB39E #8B95A1 #5B6570 #3A424A | chart-1 = highlighted bar |

\* These values differ from or extend the original spec:
- `--success-bg` light was specified as #E8F5EC. With 12px #15803D text on it the ratio is about 4.47:1, which fails AA. #EBF7EE brings it to about 4.56:1.
- The spec gave no tint for `--interview-bg`. The values above are proposals.

### Stage dots

| Stage | Token |
|---|---|
| Saved | `--stage-saved` → text-tertiary (neutral) |
| Applied | `--stage-applied` → info |
| Screening | `--stage-screening` → warning |
| Interview | `--stage-interview` → interview |
| Offer | `--stage-offer` → success |
| Closed | `--stage-closed` → text-tertiary |

Always show the stage name next to the dot. Colour is never the only signal.

### Accent rules

Use accent **only** for:
1. one primary button per screen
2. the focus indicator
3. the active nav icon
4. selected states (`--accent-subtle` background plus a 2px accent inset)
5. the highlighted chart bar

Chips, tags, counts, links in body text and headings stay neutral or semantic. Don't use accent for decoration.

### Contrast matrix (WCAG AA)

These ratios were calculated by hand from sRGB relative luminance and are accurate to about ±0.05. Before release, re-check any borderline pair with a contrast tool.

| Pair | Light | Dark | Result |
|---|---|---|---|
| text-primary / bg, surface, surface-2 | > 15:1 | > 13:1 | Pass |
| text-secondary / surface-2 | 6.8 | 6.7 | Pass |
| text-secondary / accent-subtle | 6.7 | > 5 | Pass |
| text-tertiary / surface | 4.83 | 4.66 | Pass |
| text-tertiary / bg | 4.50 | 5.05 | Pass (light is borderline) |
| **text-tertiary / surface-2** | 4.26 | 4.29 | **Fail: not allowed** |
| **text-tertiary / accent-subtle** | 4.21 | 3.74 | **Fail: not allowed** |
| accent / surface | 5.48 | 6.8 | Pass |
| accent / accent-subtle | 4.78 | 5.4 | Pass |
| on-accent / accent | 5.48 | 6.55 | Pass |
| on-accent / accent-hover | 7.5 | > 7 | Pass |
| success / success-bg | 4.56 | 8.9 | Pass |
| warning / warning-bg | 4.57 | 8.5 | Pass (light is borderline) |
| danger / danger-bg | 5.62 | 6.06 | Pass |
| info / info-bg | 5.86 | 6.3 | Pass |
| interview / interview-bg | about 4.9 | about 6.0 | Pass |
| **semantic text / surface-2** (light) | warning/success about 4.4 | n/a | **Avoid.** Use surface or the tint |
| **focus-ring (40%/50%) / surface** | 1.8 | 2.6 | **Fails 3:1** for non-text. Halo only |
| focus-outline (solid accent) / surface | 5.48 | 6.8 | Pass |

What these results mean in practice:
- Inside hovered or selected table rows, and on surface-2 areas generally, meta text uses `--text-secondary`. Don't use `--text-tertiary` there.
- **Focus:** buttons, nav items, tabs and chips use `outline: 2px solid var(--focus-outline); outline-offset: 2px`. Inputs change their border to `--accent` (that solid border meets 3:1) and add a `0 0 0 3px var(--focus-ring)` halo. Don't rely on the translucent ring alone.
- **Disabled** controls (40% opacity) are exempt from contrast under WCAG 1.4.3 and 1.4.11. They still need `disabled` or `aria-disabled`.
- **Borders:** `--border` against surface is about 1.3:1. That works as decoration, but inputs must not depend on the border alone to be recognised. They always need a visible label (this matches `ck-ui-forms`). This is an open risk: if testing shows inputs are hard to find, add a stronger input border token.
- **Charts:** light chart-3 and chart-4, and dark chart-3 and chart-4, are below 3:1 against surface. Give every series a direct label or value, and use chart-1 for the bar that matters.

## 3. Typography

Fonts: **Geist** (falls back to Inter) for UI text, **Geist Mono** for IDs and day offsets (`D+6`). Every number gets `font-variant-numeric: tabular-nums`.

| Style | Size / weight / line height | Tracking | Use |
|---|---|---|---|
| Display | 28 / 600 / 34 | -0.02em | Today hero number, onboarding |
| H1 | 24 / 600 / 32 | -0.015em | Page title |
| H2 | 18 / 600 / 26 | 0 | Section title |
| H3 | 15 / 600 / 22 | 0 | Card title |
| Body | 14 / 400 / 20 | 0 | Default |
| Body-strong | 14 / 500 / 20 | 0 | Row titles, buttons |
| Meta | 13 / 400 / 18 | 0 | Table cells, secondary info |
| Caption / badge | 12 / 500 / 16 | 0 | Badges, helper and error text |
| Overline | 11 / 600 / 16 | 0.06em, uppercase | Sidebar group labels. Use sparingly |

Tokens: `--text-{display,h1,h2,h3,body,meta,caption,overline}`, `--lh-*`, `--fw-*`, `--ls-*`.

## 4. Spacing, radius, shadow

- **Spacing scale:** 4, 8, 12, 16, 20, 24, 32, 40, 48 (`--space-1` … `--space-12`)
- **Layout gaps:** page padding 32, section gap 24, card gap 16, row gap 12

**Radius**

| Token | Value | Use |
|---|---|---|
| `--radius-badge` | 4 | Badges |
| `--radius-control` | 6 | Buttons, inputs, sidebar items |
| `--radius-card` | 8 | Cards, kanban cards, menus |
| `--radius-modal` | 12 | Modals, drawers |
| `--radius-full` | full | Avatars |

**Shadow**
- Light: `sm` on cards, `md` for dragging and menus, `lg` for modals and drawers.
- Dark: no shadows except `lg` (rgba 0,0,0,.5). Separate surfaces with borders instead.
- `--card-border` and `--card-shadow` already switch per theme.

## 5. Layout rules

- No bordered card inside a card. Group inside a card with spacing or dividers.
- Panels fit their content. Don't stretch them into empty boxes to fill height.
- Separate list rows with `--border-subtle` dividers, not with individual boxes.
- **Sidebar:** 10 items or fewer. **Today, Discover, Pipeline, Contacts, Interviews** | **Outreach, Inbox, Documents** | **Copilot, Insights**. Settings lives in the user menu.

## 6. Components

Every interactive component has these states: default, hover, focus-visible, active/pressed, disabled. Data components also need loading, empty and error states (see section 6.10).

### 6.1 Button

| | sm | md (default) | lg |
|---|---|---|---|
| Height | 28 | 32 | 40 |
| Padding | 0 12 | 0 12 | 0 12 (16 allowed) |

All sizes: radius 6, text 14/500, 16px icon, 6px gap.

| Variant | Default | Hover | Notes |
|---|---|---|---|
| Primary | `--accent` bg, `--on-accent` text | `--accent-hover` | One per screen |
| Secondary | `--surface` bg, 1px `--border`, `--text-primary` | `--surface-2` bg | |
| Ghost | transparent, `--text-secondary` | `--surface-2` bg, `--text-primary` | Toolbars |
| Destructive | transparent or surface, `--danger` text | `--danger-bg` bg | Put behind a confirm or offer Undo |

- Focus: 2px `--focus-outline`, offset 2.
- Disabled: opacity 0.4, `cursor: not-allowed`, no hover.
- Loading: spinner replaces the icon, keep the label, `aria-busy="true"`.
- Icon-only buttons are square at the same height and need `aria-label`.

### 6.2 Input (text, select, textarea)

- Size: 36h, padding 0 12, radius 6, `--surface` bg, 1px `--border`, 14/400 text, placeholder `--text-tertiary`.
- Label: 13/500 `--text-secondary`, 6px below the label to the field. The label is always visible.
- Hover: border `--text-tertiary`.
- Focus: border `--accent` plus `box-shadow: 0 0 0 3px var(--focus-ring)`.
- Error: border `--danger`, then 12px `--danger` message under the field (`aria-describedby`, `aria-invalid`).
- Disabled: opacity 0.4, `--surface-2` bg.
- Read-only: `--surface-2` bg, no border change on hover.

### 6.3 Chip (filter / tag / link chip)

- Size: 24h, padding 0 8, radius 6, 12/500, `--surface-2` bg, `--text-secondary`, optional 14px icon.
- Removable filter chip: trailing 14px × button with `aria-label="Remove filter X"`.
- Toggle chip, selected: `--accent-subtle` bg, `--text-primary`, `aria-pressed="true"`. This counts as an accent "selected state".
- Never colour a chip by category. Use semantic colour only when it carries meaning.
- Focus: solid outline.

### 6.4 Badge

- Size: 20h, padding 0 6, radius 4, 12/500, tinted bg, no border.
- Variants: neutral (`--surface-2` bg + `--text-secondary`), success, warning, danger, info and interview (`--x` text on `--x-bg`).
- Stage badge: neutral bg, 6px dot in the stage colour, then the stage name in `--text-secondary`.
- Numbers inside a badge use tabular-nums.

### 6.5 Card

- `--surface` bg, radius 8, padding 20.
- Light: 1px `--border-subtle` plus `--shadow-sm`. Dark: 1px `--border`, no shadow. Use `--card-border` and `--card-shadow`.
- Header: H3, with optional secondary action (ghost button) aligned right.
- Never nest cards.
- Clickable card: hover border `--border`, focus with solid outline, the whole card is one `<a>` or `<button>`.

### 6.6 Table

- Rows: 44h (compact 36), cell padding 0 16, 13px text (Meta). Numbers right-aligned with tabular-nums.
- Header: 12/500 `--text-secondary` on `--surface-2`.
- Divider: 1px `--border-subtle`.
- Hover: `--surface-2`.
- Selected: `--accent-subtle` bg plus `box-shadow: inset 2px 0 0 var(--accent)`, with `aria-selected`.
- Meta text in hovered or selected rows must be `--text-secondary`, not tertiary.
- Use a semantic `<table>`. Sortable headers are buttons with `aria-sort`.
- Below 768px, rows become stacked list items.

### 6.7 Kanban card

- Column: no fill (uses `--bg`), 28h header containing the stage dot, H3-weight name, and count in tabular-nums.
- Card: `--surface`, 1px `--border`, radius 8, padding 12, 6px gap.
  - Row 1: 20px logo (radius 4), company 12 `--text-secondary`, fit score on the right 12/600 tabular-nums.
  - Row 2: role 14/500, at most 2 lines (`line-clamp: 2`).
  - Row 3: meta 12 `--text-tertiary` and at most one badge.
- Stale: a warning icon (`--warning`) plus the text "No reply · 6d". Don't add a coloured border.
- Hover: border `--text-tertiary`.
- Focus: solid outline.
- Dragging: `--shadow-md`, `rotate(1deg)`. Turn the rotation off under reduced motion.
- Keyboard: a "Move to…" menu button on focus or hover (menu radius 8, `--shadow-md`). Enter opens the record.

### 6.8 Sidebar item

- Sidebar: 240w, `--surface` bg, right 1px `--border`.
- Item: 32h, padding 0 10, radius 6, 14/500, 16px icon, 10px gap.

| State | Background | Text | Icon |
|---|---|---|---|
| Default | transparent | `--text-secondary` | `--text-secondary` |
| Hover | `--surface-2` | `--text-primary` | `--text-primary` |
| Active | `--surface-2` | `--text-primary` | `--accent` |

- Active item: `aria-current="page"`. Focus: solid outline.
- Group label: Overline 11/600 `--text-tertiary`, 20px top margin. This sits on `--surface`, which passes.
- Count badge: neutral badge aligned right.

### 6.9 Tabs

- Height 36. Tab padding 0 12, 14/500. Inactive `--text-secondary`, hover `--text-primary`.
- Selected: `--text-primary` plus a 2px `--accent` bottom indicator (selected state).
- Container: 1px `--border-subtle` bottom line.
- Use `role="tablist"`, `tab` and `tabpanel`, with arrow-key navigation. Persist the active tab in `?tab=`.
- Only one level of tabs.

### 6.10 Empty, loading and error states

- Empty: placed inside the region it replaces, not in a new card. 16px icon in `--text-tertiary`, H3 title, one line of Body `--text-secondary` copy, and at most one action (secondary button, or primary if it is the screen's only primary).
- Loading: skeleton blocks in `--surface-2`, radius 4, at the real row heights. Pulse animation off under reduced motion. Region gets `aria-busy`.
- Error: `--danger` icon, H3 "Couldn't load X", a one-line cause in `--text-secondary`, and a "Retry" secondary button. Full-page errors use `role="alert"`. Inline errors use a `--danger-bg` banner with radius 6, padding 12.

---

## 7. Migration

### Current state (confirmed from the repo)
- Styling is **Tailwind CSS v4** through `@tailwindcss/vite` (`vite.config.js`). There is no `tailwind.config.js`. The theme is defined CSS-first in `frontend-src/src/index.css` with `@theme { --color-bg-primary … }`.
- Two styles are mixed today:
  - Theme utilities such as `bg-bg-primary`, `text-fg-secondary`, `border-border`, `bg-accent` (older #0A0A0A palette).
  - Arbitrary hex classes from the newer dark design, for example `bg-[#14141C]`, `border-[#2A2A38]`, `text-[#A855F7]`, `bg-[#A855F722]`. These are concentrated in `Sidebar.jsx`, `Onboarding.jsx`, `components/settings/*`, `components/ui/States.jsx` and `ResumeBuilder.jsx`.
- The fonts are Inter and Geist Mono by name, but no font package is installed. Geist needs to be added, for example with `@fontsource-variable/geist` and `@fontsource-variable/geist-mono`, or self-hosted.
- `tokens.css` is **not imported yet**. Nothing changes visually until step 1 below.

### Step 1: wire tokens into Tailwind (index.css only)

```css
@import "tailwindcss";
@import "./styles/tokens.css";

@theme inline {
  /* Ledger names */
  --color-bg: var(--bg);
  --color-surface: var(--surface);
  --color-surface-2: var(--surface-2);
  --color-border: var(--border);
  --color-border-subtle: var(--border-subtle);
  --color-text-primary: var(--text-primary);
  --color-text-secondary: var(--text-secondary);
  --color-text-tertiary: var(--text-tertiary);
  --color-accent: var(--accent);
  --color-accent-hover: var(--accent-hover);
  --color-accent-subtle: var(--accent-subtle);
  --color-on-accent: var(--on-accent);
  --color-success: var(--success);   --color-success-bg: var(--success-bg);
  --color-warning: var(--warning);   --color-warning-bg: var(--warning-bg);
  --color-danger: var(--danger);     --color-danger-bg: var(--danger-bg);
  --color-info: var(--info);         --color-info-bg: var(--info-bg);
  --color-interview: var(--interview); --color-interview-bg: var(--interview-bg);

  /* Legacy aliases: old utilities pick up Ledger automatically */
  --color-bg-primary: var(--bg);
  --color-bg-secondary: var(--surface);
  --color-bg-tertiary: var(--surface-2);
  --color-fg-primary: var(--text-primary);
  --color-fg-secondary: var(--text-secondary);
  --color-fg-muted: var(--text-tertiary);
  --color-fg-inverse: var(--on-accent);
  --color-accent-dim: var(--accent-hover);
  --color-accent-bg: var(--accent-subtle);
  --color-border-light: var(--border);

  --font-sans: var(--font-family-sans);
  --font-mono: var(--font-family-mono);
  --radius-sm: var(--radius-badge);
  --radius-md: var(--radius-control);
  --radius-lg: var(--radius-card);
  --radius-xl: var(--radius-modal);
  --shadow-sm: var(--shadow-sm);
  --shadow-md: var(--shadow-md);
  --shadow-lg: var(--shadow-lg);
}

body { background: var(--bg); color: var(--text-primary); font-family: var(--font-family-sans); }
```

Delete the old hex `@theme` block when you add this. `inline` is required so the utilities resolve `var()` at use time, which is what makes `[data-theme]` switching work. The font tokens are named `--font-family-*` so they don't refer to themselves when mapped to Tailwind's `--font-sans` and `--font-mono`.

### Step 2: replace arbitrary hexes (codemod table)

| Old class / hex | New utility | Note |
|---|---|---|
| `bg-[#0B0B10]`, `bg-[#0A0A0A]` | `bg-bg` | |
| `bg-[#14141C]`, `bg-[#1A1A1A]` | `bg-surface` | |
| `bg-[#1C1C27]`, `bg-[#252525]` | `bg-surface-2` | |
| `border-[#2A2A38]`, `border-[#2A2A2A]` | `border-border` | Use `border-border-subtle` for row dividers |
| `text-[#F2F2F7]`, `text-white` | `text-text-primary` | |
| `text-[#9A9AB0]` | `text-text-secondary` | |
| `text-[#6B6B80]` | `text-text-tertiary` | Check that the background is bg or surface |
| `bg-[#A855F7]` (button) | `bg-accent text-on-accent hover:bg-accent-hover` | Only the screen's primary button |
| `bg-[#A855F7]` (logo, decoration) | `bg-text-primary` or neutral | Accent is not for decoration |
| `text-[#A855F7]` (active icon) | `text-accent` | Allowed (active nav) |
| `text-[#A855F7]` (links, headings, counts) | `text-text-primary` / `underline` | Remove accent |
| `bg-[#A855F722]`, `bg-accent-bg` | `bg-accent-subtle` (selected) or `bg-surface-2` (active nav) | |
| `outline-[#A855F7]` | `outline-accent` | Make it 2px with offset 2 |
| `#22C55E` / `#F59E0B` / `#EF4444` / `#38BDF8`, `#3B82F6` | `success` / `warning` / `danger` / `info` | Tints become `bg-*-bg` |
| `rounded-lg` (8) on controls | `rounded-md` (6) | Cards keep `rounded-lg` (8) |
| `rounded-xl` (12) on cards | `rounded-lg` (8) | Modals keep `rounded-xl` |

Find the remaining hexes with `rg -o '\[#[0-9A-Fa-f]{6,8}\]' frontend-src/src | sort | uniq -c`. When it returns nothing, the migration is done.

### Step 3: theme toggle and fonts

- Add a theme setting (System / Light / Dark) that sets or removes `document.documentElement.dataset.theme`, saved in localStorage.
- Set it before React mounts, from an inline script in `index.html`, so the page doesn't flash the wrong theme.
- Install the Geist fonts.

### Step 4: page by page

Rework pages to the component specs above as you touch them, following `ck-design-to-code`. Don't do a big-bang rewrite. The legacy aliases keep the untouched pages coherent. Update `designs/coolkit_screen.pen` variables to match these tokens.
