# MemoryOS — Design System

*Single source of truth for the live visual system in `memoryos/frontend/src/index.css` and UI components.*

## 1. Design Concept: "Bioluminescent Midnight"

MemoryOS uses a deep abyssal ocean aesthetic drawn from bioluminescent marine visuals: rich midnight-navy surfaces paired with smooth indigo-violet-to-azure blends and crisp white typography. Backgrounds remain calm and plain (no decorative grid overlays or flashing status dots) so dense project conversations, extracted facts, code blocks, and files remain effortless to read for long sessions across desktop, tablet, and smartphone screens.

## 2. Color Palette

| Token | Value | Role |
|---|---|---|
| `--color-ink` | `#020916` | Deep abyssal base background (`radial-gradient(ellipse at 50% 0%, #091538 0%, #020916 68%)`) |
| `--color-surface` | `#07122b` | Cards, panels, modals, right sidebar, assistant chat bubbles (`rgba(12, 26, 62, 0.94)` → `rgba(6, 15, 36, 0.98)`) |
| `--color-surface-raised` | `#0e1e48` | Inputs, dropdown hover states, secondary cards |
| `--color-text-primary` | `#f5f7ff` | Primary headings, labels, chat content |
| `--color-text-muted` | `#b8c4e0` | Secondary copy, timestamps, metadata |
| `--color-recall` | `#6cb6ff` | Sky-azure accent — active links, highlights, focus borders, source counts |
| `--color-recall-bright` | `#a6d4ff` | Inline code highlight & bright accent hover |
| `--color-purple` | `#d6b8e0` | Pearl-lilac accent — version badges (`v2+`), hero text blends, hover edge sheen |
| `--color-healthy` | `#67d5f7` | Soft cyan — healthy memory status & positive save confirmation |
| `--color-stale` | `#ebd0a7` | Warm pearl — stale fact indicator `(Stale)` |
| `--color-conflict` | `#f8a5b8` | Soft orchid-rose — error banners & destructive action controls |

### Blended Gradient Tokens
- **Primary Buttons & User Avatars:** `linear-gradient(135deg, #53457d 0%, #2e3e91 50%, #0d68b9 100%)` with pure `#ffffff` text and `1px solid rgba(214, 184, 224, 0.28)` border
- **User Chat Bubble:** `linear-gradient(135deg, #3c3473 0%, #1d4294 52%, #0d68b9 100%)` with `#ffffff` text and dark translucent attachment sub-cards (`rgba(2, 9, 22, 0.58)`)
- **Timeline Vertical Line:** `linear-gradient(to bottom, #d6b8e0, #6cb6ff, rgba(13, 104, 185, 0.14))`

## 3. Typography

| Role | Typeface | Used For |
|---|---|---|
| Display | **Space Grotesk** | Brand wordmark, titles, section headings |
| Body | **Inter** | Chat messages, inputs, buttons, metadata |
| Data / Mono | **JetBrains Mono** | Inline code, fenced code blocks, version tags |

### Responsive Auth Brand Hierarchy
- `.auth-brand` (**MemoryOS**): `56px` desktop → `46px` tablet → `36px` mobile (`font-weight: 700`)
- `.auth-tagline`: `24px` desktop → `20px` tablet → `16px` mobile (`font-weight: 500`, strictly smaller than `.auth-brand`)
- Auth hero displays only the brand name and tagline without extra descriptive paragraphs or bullet lists, allowing `/login` and `/register` to fit cleanly inside a single phone screen without vertical scrolling.

## 4. Clean Surfaces & Status Indicators

- **No Background Grid or Floating Orbs:** Plain fixed radial background across all pages.
- **No Glowing Status Dots:** Do not place animated `.pulse` dots next to the website name, project names, active indicators, or upload confirmations. Status states are communicated cleanly through typography, color contrast, and crisp badges (e.g., `(Stale)`, `v2` `.version-badge`, and explicit confirmation banners).
- **Accessibility:** Keyboard focus rings use `var(--color-recall)` (`#6cb6ff`), destructive/error states pair icon + explicit text messages, and `prefers-reduced-motion` is respected.

## 5. Responsive Layout & Modal Rules

| Breakpoint | Behavior |
|---|---|
| **Desktop (`> 960px`)** | Split-screen auth hero + card, multi-column projects grid (`repeat(auto-fill, minmax(min(100%, 280px), 1fr))`), permanent right `280px` Memory sidebar in chat |
| **Tablet (`<= 960px`)** | Stacked centered auth hero & form, **🧠 Memory** header toggle opens a slide-over drawer (`chat-sidebar--open`) with backdrop overlay |
| **Smartphone (`<= 640px`)** | Compact single-screen auth hero, wrapping `.app-header` and `.file-row` layouts, `100dvh` chat shell (adapts to mobile keyboards/browser chrome), hidden decorative message avatars (`.chat-avatar`), `92%` max-width chat bubbles, mobile modal padding (`20px 18px`) |
| **Compact Phone (`<= 440px`)** | Secondary navbar badge/text labels collapse to icons (`.hide-on-xs`), username pill truncates cleanly (`.user-pill-name`) |

- **Viewport-Safe Modals:** `.modal-overlay` supports `overflow-y: auto` and `.modal-card` enforces `max-height: calc(100dvh - 32px)` (`24px` on phones) + `overflow-y: auto`. **Profile Settings** (`ProjectsPage.tsx`) uses a balanced two-column grid (`Account Details` + `Change Password`) with a compact `Danger Zone` footer row so the entire dialog fits on screen at once on desktop and wraps cleanly on mobile.

## 6. Implemented Phase 3 UI Components

- **Memory Health Dashboard (`/health/:projectId`, `HealthPage.tsx`):** Overall Health, Coverage Score, Freshness % (`fresh_facts / total_facts`), unresolved conflict count & compressed episode summary, on-demand self-healing scan trigger, side-by-side conflict resolution cards (`Keep Fact A`, `Keep Fact B`, `Update Value`, `Dismiss`), knowledge gap cards (`Clarify in Chat →`), stale fact restoration (`Mark Fresh`), and compact workspace header `🩹 Health` navigation (using `#6cb6ff` / `#d6b8e0` / `#ebd0a7` / `#f8a5b8` tokens without glowing dots).
- **Reusable Context-Aware Feedback Components (`FeedbackFormContent.tsx`, `FeedbackModal.tsx`, `FeedbackPage.tsx` at `/feedback`):** Viewport-safe `.modal-overlay` / `.modal-card` container and dedicated Feedback Center sharing one form component and subtle contextual page/project banner:
  - `LoginPage`: unobtrusive `Contact / Feedback` link inside `.auth-card` footer preserving single-screen mobile layout (`source_page = LoginPage`, unauthenticated allowed, no project context)
  - `RegisterPage`: bottom-left `.register-help-link` (`"Need help with something? ↗"`) redirecting cleanly to `/feedback?source=RegisterPage`
  - `ProjectsPage`: `💬 Feedback / Help` entry inside the user profile dropdown menu alongside `Profile Settings` and `Sign Out` (`source_page = ProjectsPage`, optional project selector)
  - Workspace Headers (`ChatPage`, `FilesPage`, `TimelinePage`, `HealthPage`): compact `.btn-ghost` `Feedback` trigger using `.hide-on-xs` responsiveness (`source_page` auto-set, active `project_id` + `project_name` auto-attached, no project selector rendered)

## 7. Upcoming UI Work (Phase 4–5)

- **Admin Feedback Dashboard (Phase 4):** RBAC-guarded searchable & filterable feedback management table and status workflow (`New` / `In Progress` / `Resolved`).
- **Enterprise & Ecosystem Views (Phase 4–5):** Organization switcher, RBAC member controls, Tier-4 Knowledge Graph view, and GitHub / Jira / Notion sync status cards.
