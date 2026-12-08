# MemoryOS — Frontend

Responsive React web client for **MemoryOS**, the persistent AI workspace.

🌐 **Live:** [https://memory-os-gamma.vercel.app](https://memory-os-gamma.vercel.app)

## Tech Stack

- **React 19** + **TypeScript 6** + **Vite 8**
- **Tailwind CSS v4** (`@tailwindcss/vite`) + custom responsive layout rules in `src/index.css`
- **TanStack Query (`@tanstack/react-query`)** — cached workspace overview, files, sessions, and timeline queries with background prefetching
- **Zustand** — lightweight auth (`authStore.ts`) and active chat session/attachment state (`chatStore.ts`)
- **ReactMarkdown** + `remark-gfm` + `remark-math` + `rehype-katex` — formatted markdown, code blocks, and math rendering
- **Axios** — shared API client (`src/api/client.ts`) with JWT Bearer injection and auth-route-safe interceptors

## Pages & Responsive Behavior

| Page | Route | Features |
|---|---|---|
| Login | `/login` | Compact split/stacked hero (**MemoryOS** brand + tagline), single-screen fit on phones, validated email/password sign-in |
| Register | `/register` | Matching compact hero, name/email/password validation, single-screen mobile layout |
| Projects | `/projects` | Adaptive card grid (`minmax(min(100%, 280px), 1fr)`), create/rename/delete project modals, profile menu + 2-column viewport-clamped **Profile Settings** modal |
| Chat | `/chat/:projectId` | `100dvh` layout, inline multi-file attachments (with direct **Download** & **Remove** buttons), drag-and-drop composer, cycling thinking indicator, markdown answers, desktop sidebar + tablet/mobile **🧠 Memory** slide-over drawer |
| Files | `/files/:projectId` | Drag-and-drop `.pdf`, `.docx`, `.pptx`, code, and text upload, supported-formats drawer, wrapping mobile rows, **Version History** modal + AI diffs + download/delete |
| Timeline | `/timeline/:projectId` | Filterable chronological event timeline across conversations, file uploads/updates, and extracted facts |

## Design System

- **Palette (Bioluminescent Jellyfish):** Abyssal base (`#020916`) with smooth top radial fade (`#091538` → `#020916`), indigo-navy surfaces (`#07122b`, `#0e1e48`), blended violet-cobalt-azure actions (`#53457d` → `#2e3e91` → `#0d68b9`), sky-azure (`#6cb6ff`) & pearl-lilac (`#d6b8e0`) accents, and crisp white text (`#f5f7ff` / `#b8c4e0`).
- **Clean Surfaces:** Plain atmospheric background (no grid overlay or glowing status dots) and viewport-clamped scrolling modals (`max-height: calc(100dvh - 32px)`).
- **Typography:** `Space Grotesk` (display), `Inter` (body), `JetBrains Mono` (code/mono).
- **Breakpoints:** Desktop (`> 960px`), Tablet (`<= 960px` — stacked auth + slide-over Memory drawer), Smartphone (`<= 640px` & `<= 440px` — single-screen auth hero, compact headers, wrapping file rows).

## Folder Structure

```text
frontend/
├── public/
│   └── favicon.svg        # Jellyfish-gradient SVG emblem
├── src/
│   ├── api/client.ts      # Axios instance + auth/projects/chat/files/memory API clients
│   ├── lib/
│   │   ├── fileUtils.ts   # Shared file icon, size, and date formatters
│   │   └── queryClient.ts # Shared TanStack Query defaults
│   ├── pages/             # LoginPage, RegisterPage, ProjectsPage, ChatPage, FilesPage, TimelinePage
│   ├── store/             # authStore.ts, chatStore.ts
│   ├── App.tsx            # Router + protected routes
│   ├── index.css          # Theme variables, components, responsive rules
│   └── main.tsx           # QueryClientProvider + app bootstrap
├── index.html
├── package.json
└── vercel.json
```

## Scripts

```bash
npm install
npm run dev      # Start local Vite dev server
npm run lint     # Run oxlint checks
npm run build    # Typecheck (tsc -b) + Vite production build
npm run preview  # Preview built dist bundle
```

## Environment Variables

```bash
# .env.local (local development)
VITE_API_URL=http://localhost:8000

# Production (Vercel)
VITE_API_URL=https://memoryos-production-cf09.up.railway.app
```

## What's Next (Frontend Roadmap)

- **Phase 3 UI — Memory Health & Self-Healing:** Conflict review/resolution modal & badges, staleness warnings (`is_stale` + TTL details), Memory Health Dashboard view (coverage score, freshness %, conflict count, consolidation controls), and proactive knowledge-gap prompts inside chat.
- **Phase 4–5 UI:** Organization switcher, RBAC team member settings, and external integration status views (GitHub / Jira / Notion).
