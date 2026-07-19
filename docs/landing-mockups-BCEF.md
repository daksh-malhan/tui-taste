# Landing mockups — B · C · E · F (detailed)

Two variants + a state each, so you can see how they move. Rough ASCII, nothing
built. Amber-CRT flavor. ~78 cols. Sample data: collectives `uncdax · trip ·
food`, 214 images.

---

# B · Neofetch split

### B1 — stats block (logo left, system report right)

```
╔══════════════════════════════════════════════════════════════════════════╗
║  ████████╗ █████╗ ███████╗████████╗███████╗   ┌── report ───────────────┐ ║
║  ╚══██╔══╝██╔══██╗██╔════╝╚══██╔══╝██╔════╝   │ version   0.1           │ ║
║     ██║   ███████║███████╗   ██║   █████╗     │ collectives  3          │ ║
║     ██║   ██╔══██║╚════██║   ██║   ██╔══╝     │ images       214        │ ║
║     ██║   ██║  ██║███████║   ██║   ███████╗   │ last       uncdax       │ ║
║     ╚═╝   ╚═╝  ╚═╝╚══════╝   ╚═╝   ╚══════╝   │ read-only   no          │ ║
║                                              └─────────────────────────┘ ║
║  a cosmos collective terminal                                             ║
║  ◈ instagram   ⌂ github   ✦ cosmos            ▸ NEW    ▸ LOAD    ▸ HELP    ║
╟──────────────────────────────────────────────────────────────────────────╢
║  n new · l load · h help · q quit                                         ║
╚══════════════════════════════════════════════════════════════════════════╝
```

### B2 — swatch bar instead of a stat box (more decorative, less data)

```
╔══════════════════════════════════════════════════════════════════════════╗
║  ████████╗ █████╗ ███████╗████████╗███████╗                               ║
║     ██║   ███████║███████╗   ██║   █████╗      tui-taste · v0.1            ║
║     ██║   ██║  ██║███████║   ██║   ███████╗    3 collectives · 214 imgs    ║
║                                                                           ║
║  ▚▚▞▞ ████ ▓▓▒▒░░  ← palette pulled from your newest collective            ║
║                                                                           ║
║   ▸ NEW      ▸ LOAD      ▸ HELP        ◈ ig   ⌂ gh   ✦ cosmos              ║
╟──────────────────────────────────────────────────────────────────────────╢
║  n new · l load · h help · q quit                                         ║
╚══════════════════════════════════════════════════════════════════════════╝
```
Trade-off: B1 = informative dashboard. B2 = keeps the split but swaps the cold
stat table for a color swatch, so it feels less like a config screen.

---

# C · Boot-log then menu

### C1 — boot lines settle, menu appears (idle state)

```
┌──────────────────────────────────────────────────────────────────────────┐
│  TUI-TASTE BIOS v0.1  —  (c) 2026 uncdax                                   │
│                                                                            │
│  > cpu ................... ok                                              │
│  > memory ................ 640K ok                                         │
│  > manifest .............. 3 collectives found                             │
│  > cosmos uplink ......... ready                                           │
│  > render pipeline ....... half-block · truecolor                          │
│                                                                            │
│              ████████╗ █████╗ ███████╗████████╗███████╗                    │
│                 ██║   ███████║███████╗   ██║   █████╗                       │
│                 ╚═╝   ╚═╝  ╚═╝╚══════╝   ╚═╝   ╚══════╝                     │
│                                                                            │
│     ▶ NEW        LOAD        HELP                    ← ▶ marks selection    │
│                                                                            │
│  READY ▌                                                                   │
└──────────────────────────────────────────────────────────────────────────┘
```

### C2 — LOAD selected, collectives drop as a boot sub-list

```
┌──────────────────────────────────────────────────────────────────────────┐
│  TUI-TASTE BIOS v0.1                                                       │
│  > manifest .............. 3 collectives found                             │
│                                                                            │
│              ████████╗ █████╗ ███████╗████████╗███████╗                    │
│                 ██║   ███████║███████╗   ██║   █████╗                       │
│                                                                            │
│       NEW      ▶ LOAD       HELP                                           │
│       > mount collective:                                                  │
│           [0] uncdax    98 imgs                                            │
│           [1] trip      61 imgs                                            │
│           [2] food      55 imgs                                            │
│                                                                            │
│  SELECT 0-2 ▌                                                              │
└──────────────────────────────────────────────────────────────────────────┘
```
Boot metaphor carries into LOAD: collectives look like drives being mounted,
numbered for quick keyboard pick. Blinking `▌` cursor throughout. C1 could
animate the dotted lines in one at a time on first paint.

---

# E · Sidebar rail + pane

### E1 — idle (rail always shows collectives; pane greets)

```
┌────────────────┬───────────────────────────────────────────────────────────┐
│  ◉ TASTE       │                                                             │
│                │    ████████╗ █████╗ ███████╗████████╗███████╗              │
│  ▸ new         │       ██║   ███████║███████╗   ██║   █████╗                 │
│  ▾ load        │       ╚═╝   ╚═╝  ╚═╝╚══════╝   ╚═╝   ╚══════╝              │
│    · uncdax    │                                                             │
│    · trip      │    a cosmos collective terminal · est. 2026                 │
│    · food      │                                                             │
│  ▸ help        │    ← pick a collective, or press  n  for a new one          │
│                │                                                             │
│  ◈ ⌂ ✦         │                                                             │
├────────────────┴───────────────────────────────────────────────────────────┤
│  ↑↓ move · ↵ open · n new · h help · q quit                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```

### E2 — a collective highlighted (hover/focus), pane shows a mini card

```
┌────────────────┬───────────────────────────────────────────────────────────┐
│  ◉ TASTE       │   uncdax                                                    │
│                │   ─────────                                                 │
│  ▸ new         │   98 images · last add 2d ago                               │
│  ▾ load        │   tags: film, dusk, neon                                    │
│  ▐ uncdax ▐    │                                                             │
│    · trip      │        ↵  open this collective                              │
│    · food      │        w  add a cosmos link                                 │
│  ▸ help        │                                                             │
│                │                                                             │
├────────────────┴───────────────────────────────────────────────────────────┤
│  ↑↓ move · ↵ open · n new · h help · q quit                                 │
└─────────────────────────────────────────────────────────────────────────────┘
```
Rail never collapses — collectives are one keystroke away. Pane earns its keep
by previewing the highlighted collective (counts/tags), so no wasted space and
no screenshot needed.

---

# F · CLI prompt

### F1 — prompt idle with hints

```
┌──────────────────────────────────────────────────────────────────────────┐
│                                                                            │
│   ┌─ tui-taste ──────────────────────────────────────────────────────┐    │
│   │  ████████╗ █████╗ ███████╗████████╗███████╗                       │    │
│   │     ██║   ███████║███████╗   ██║   █████╗                          │    │
│   │     ╚═╝   ╚═╝  ╚═╝╚══════╝   ╚═╝   ╚══════╝                        │    │
│   └───────────────────────────────────────────────────────────────────┘    │
│                                                                            │
│   collectives:  uncdax · trip · food                                       │
│                                                                            │
│   taste> ▌                                                                 │
│                                                                            │
│   commands:  open <name> · new <name> · ls · help · quit                   │
│                                                                            │
└──────────────────────────────────────────────────────────────────────────┘
```

### F2 — mid-type with inline autocomplete ghost

```
┌──────────────────────────────────────────────────────────────────────────┐
│   ┌─ tui-taste ──────────────────────────────────────────────────────┐    │
│   │  ████████╗ █████╗ ███████╗████████╗███████╗                       │    │
│   │     ██║   ███████║███████╗   ██║   █████╗                          │    │
│   └───────────────────────────────────────────────────────────────────┘    │
│                                                                            │
│   taste> open un▌cdax          ← ghost-completes to a real collective      │
│                                                                            │
│   matches:  uncdax                                                         │
│   ↹ tab to accept · ↵ to open · esc to clear                               │
│                                                                            │
│   history:  ls · open trip · new food                                      │
│                                                                            │
└──────────────────────────────────────────────────────────────────────────┘
```
Keyboard-first. `open `/`new ` autocomplete against the manifest (tab to
accept). `ls` prints collectives. Fastest for power users, but discoverability
leans on the hint line — worth keeping the command list visible.

---

## picking

- **B** if you want the landing to *report* (stats/dashboard).
- **C** if you want *theatre* (boot animation, drives mounting).
- **E** if you want *navigation* (collectives always in reach, app-like).
- **F** if you want *speed* (type, don't click).

Can also splice: e.g. **C boot-log header + A centered card**, or **E rail + F
prompt in the pane**. Say the word and a number and I build it for real.
```
