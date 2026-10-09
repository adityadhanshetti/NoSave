# NOSave Design System — "Quiet Vault"

A dark, warm, architectural design system with one electric accent, designed to feel private, fast, and trustworthy.

---

## 1. Core Principles
- **100% Local-First & Air-Gapped**: Zero external CDNs, Google Fonts, or cloud telemetry. All assets, fonts (`@fontsource`), and icons (`lucide-react`) are bundled locally.
- **Architectural Restraint**: Low-contrast alpha borders, generous 4px grid spacing, no gimmicky gradients, no generic blue-grey "enterprise" styling.
- **Visible Privacy**: The local promise is visible and felt through on-device badges, storage meters, and honest microcopy.

---

## 2. Design Tokens

### Dark Theme (Default)
```css
:root {
  /* Surfaces (warm near-black with faint green tint) */
  --bg:            #0C0D0B;
  --surface-1:     #121310;
  --surface-2:     #181A15;
  --surface-3:     #1F211B;
  --overlay:       rgba(8, 9, 7, 0.72);

  /* Text */
  --text:          #ECEAE0;
  --text-muted:    #9A988B;
  --text-faint:    #6F6D62;

  /* Borders (alpha-based, organic) */
  --border:        rgba(236, 234, 224, 0.08);
  --border-strong: rgba(236, 234, 224, 0.16);

  /* Accent: "Signal Lime" — Single brand color */
  --accent:        #B8F25B;
  --accent-hover:  #C9F67F;
  --accent-ink:    #0C0D0B;   /* Text on accent */
  --accent-soft:   rgba(184, 242, 91, 0.12);
  --accent-ring:   rgba(184, 242, 91, 0.45);

  /* Status */
  --success:       #5FD39A;
  --warning:       #F2B84B;
  --danger:        #F26B5B;
  --info:          #8FB8F2;

  /* Radius */
  --r-sm: 6px;
  --r-md: 10px;
  --r-lg: 14px;
  --r-xl: 20px;
  --r-pill: 999px;

  /* Elevation */
  --shadow-1: 0 1px 0 rgba(255,255,255,0.03) inset, 0 1px 2px rgba(0,0,0,0.4);
  --shadow-2: 0 8px 30px rgba(0,0,0,0.45);

  /* Motion */
  --ease: cubic-bezier(0.2, 0.8, 0.2, 1);
  --t-fast: 120ms;
  --t-base: 200ms;
  --t-slow: 360ms;
}
```

### Light Theme (`[data-theme="light"]`)
```css
[data-theme="light"] {
  --bg:            #F4F3EE;
  --surface-1:     #FAF9F5;
  --surface-2:     #FFFFFF;
  --surface-3:     #EDECE5;
  --overlay:       rgba(20, 20, 16, 0.4);
  --text:          #1A1A16;
  --text-muted:    #5C5B52;
  --text-faint:    #8A887C;
  --border:        rgba(26, 26, 22, 0.10);
  --border-strong: rgba(26, 26, 22, 0.20);
  --accent:        #3E7A0A;
  --accent-hover:  #336608;
  --accent-ink:    #FFFFFF;
  --accent-soft:   rgba(62, 122, 10, 0.10);
  --accent-ring:   rgba(62, 122, 10, 0.40);
  --success:       #187A50;
  --warning:       #7F5900;
  --danger:        #C23B2B;
  --info:          #2F5FA8;
  --shadow-1: 0 1px 2px rgba(26,26,22,0.08);
  --shadow-2: 0 8px 30px rgba(26,26,22,0.12);
}
```

---

## 3. Typography Scale & Families

All fonts are bundled locally via `@fontsource` packages:
- **UI Sans**: `Geist Sans` (fallback: Inter, system-ui)
- **Mono / Data**: `Geist Mono` (fallback: ui-monospace) — uses tabular numbers (`font-variant-numeric: tabular-nums`)
- **Display / Editorial**: `Instrument Serif` (fallback: Georgia)

| Role | Font Family | Size / Line Height | Weight | Tracking | Usage |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **Display** | Instrument Serif | 48px / 1.05 | 400 | -0.02em | Hero & empty-state headlines ("Nothing leaves this device.") |
| **H1** | Geist Sans | 32px / 1.15 | 600 | -0.02em | Primary view headlines |
| **H2** | Geist Sans | 24px / 1.20 | 600 | -0.015em | Section headings |
| **H3** | Geist Sans | 18px / 1.35 | 600 | normal | Card titles, group headers |
| **Body** | Geist Sans | 15px / 1.60 | 400 | normal | Main chat content, prose |
| **Small** | Geist Sans | 13px / 1.50 | 450 | normal | Secondary descriptions, inputs |
| **Micro Label** | Geist Mono | 11px / 1.30 | 500 | +0.06em | Uppercase badges, timestamps, tags, metrics |

---

## 4. Components & Primitives

- **Buttons**:
  - `btn-primary`: Background `--accent`, text `--accent-ink`, hover `--accent-hover`, focus ring `0 0 0 3px var(--accent-ring)`.
  - `btn-secondary`: Background `--surface-2`, border `--border`, hover `--surface-3`.
  - `btn-danger`: Red tinted background, text `--danger`.
- **Inputs & Selects**:
  - Background `--surface-1`, border `--border`, focus ring `0 0 0 3px var(--accent-ring)`.
- **Panels & Cards**:
  - Background `--surface-1`, 1px alpha border `--border`, radius `--r-md` / `--r-lg`.
  - Subtle hover transition: `translateY(-1px)`, border `--border-strong`.
- **Signature Elements**:
  - `On-Device Status Chip`: Static green dot + "ON DEVICE · 0 NETWORK CALLS".
  - `Command Palette (Cmd+K)`: Keyboard navigation for quick workspace jumps and local actions.
  - `Storage Meter`: Thin bar displaying local files and chunks stored in PostgreSQL pgvector.
  - `Vault Empty State`: Instrument Serif headline with subtle radial ambient glow.
  - `Wipe Confirmation`: Modal requiring typed confirmation ("WIPE") before deleting data.

---

## 5. Rules: DO & DON'T

| DO | DON'T |
| :--- | :--- |
| Use warm neutrals (`#0C0D0B`) with subtle green tint | Do NOT use pure `#000000` or cold blue-grey palettes |
| Use Signal Lime (`#B8F25B`) as the single accent color | Do NOT introduce second or third accent colors (purple, pink) |
| Bundle all fonts and assets locally (`@fontsource/*`) | Do NOT link Google Fonts or external CDNs |
| Use tabular numbers for metrics and stats | Do NOT use proportional numbers in data tables |
| Respect `prefers-reduced-motion` and `prefers-color-scheme` | Do NOT use looping or distracting ambient animations |
| Use honest microcopy ("Saved locally on this device") | Do NOT use buzzwordy AI clichés ("Magical AI Brain") |
