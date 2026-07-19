# Landing page — alternative layout mockups

Rough ASCII mockups only. Nothing built. Pick one (or mix) and I'll implement.
Current shipped design is **A** for reference. Terminal ~80×24 assumed.

---

## A · Centered card (CURRENT)

```
┌──────────────────────────────────────────────────────────────┐
│                                                                │
│                ═══════ ◉ TUI-TASTE ═══════                     │
│                ████████╗ █████╗ ███████╗████████╗███████╗      │
│                   ██║   ██╔══██║╚════██║   ██║   ██╔══╝        │
│                   ██║   ██║  ██║███████║   ██║   ███████╗      │
│                a cosmos collective terminal · est. 2026        │
│                ✦ · · · · · · · · · · · · · · ✦                 │
│                        ▸ NEW                                   │
│                        ▸ LOAD                                  │
│                           ▹ uncdax                             │
│                        ▸ HELP                                  │
│                ◈ instagram  ⌂ github  ✦ cosmos                 │
│                                                                │
│           n new   l load   h help   ↵ select   q quit          │
└──────────────────────────────────────────────────────────────┘
```
One framed box, everything centered. Calm, focused. LOAD expands inline.

---

## B · Neofetch split (logo left, meta right)

```
┌──────────────────────────────────────────────────────────────┐
│   ████████╗ █████╗ ███████╗    │  tui-taste v0.1               │
│      ██║   ██╔══██║╚════██║    │  ───────────────              │
│      ██║   ██║  ██║███████║    │  collectives : 3              │
│      ╚═╝   ╚═╝  ╚═╝╚══════╝    │  images      : 214            │
│                               │  last        : uncdax         │
│   a cosmos collective term    │                               │
│                               │  ▸ NEW   ▸ LOAD   ▸ HELP       │
│   ◈ ig  ⌂ gh  ✦ cosmos        │                               │
├───────────────────────────────┴───────────────────────────────┤
│  n new · l load · h help · q quit                              │
└──────────────────────────────────────────────────────────────┘
```
Left = identity, right = live stats + menu. Info-dense, "system report" vibe.
(This is the split you disliked — included for contrast. Stats replace the
screenshot, so it reads as data not decoration.)

---

## C · Boot-log then menu (BIOS scroll)

```
┌──────────────────────────────────────────────────────────────┐
│  TUI-TASTE BIOS v0.1                                           │
│  > memory ................ OK                                  │
│  > manifest .............. 3 collectives                       │
│  > cosmos link ........... ready                               │
│  > render pipeline ....... ok                                  │
│                                                                │
│           ████████╗ █████╗ ███████╗████████╗███████╗          │
│              ██║   ██║  ██║███████║   ██║   ███████╗          │
│                                                                │
│  select:  [ NEW ]   [ LOAD ]   [ HELP ]                        │
│                                                                │
│  READY ▌                                                       │
└──────────────────────────────────────────────────────────────┘
```
Fake boot sequence up top (could animate line-by-line), title mid, menu as a
horizontal button row. Strong retro-computer feel. Blinking `▌` cursor.

---

## D · Full-bleed banner + horizontal menu

```
┌──────────────────────────────────────────────────────────────┐
│                                                                │
│     ████████╗ █████╗ ███████╗████████╗███████╗                 │
│     ╚══██╔══╝██╔══██╗██╔════╝╚══██╔══╝██╔════╝                 │
│        ██║   ███████║███████╗   ██║   █████╗                   │
│        ██║   ██║  ██║███████║   ██║   ███████╗                 │
│                                                                │
│              a cosmos collective terminal                      │
│                                                                │
│    ┌────────┐   ┌────────┐   ┌────────┐                        │
│    │  NEW   │   │  LOAD  │   │  HELP  │                         │
│    └────────┘   └────────┘   └────────┘                        │
│                                                                │
│    ◈ instagram   ⌂ github   ✦ cosmos                           │
└──────────────────────────────────────────────────────────────┘
```
No outer frame — banner breathes edge to edge. Menu as 3 boxed tiles in a row.
Poster-like, bold.

---

## E · Sidebar nav + preview pane

```
┌──────────┬───────────────────────────────────────────────────┐
│  TASTE   │                                                     │
│          │     ████████╗ █████╗ ███████╗████████╗███████╗     │
│ ▸ new    │        ██║   ██║  ██║███████║   ██║   ███████╗     │
│ ▸ load   │                                                     │
│   uncdax │     a cosmos collective terminal · est. 2026        │
│   trip   │                                                     │
│ ▸ help   │     select a collective on the left, or n to make   │
│          │     a new one.                                      │
│ ◈ ⌂ ✦    │                                                     │
├──────────┴───────────────────────────────────────────────────┤
│  n new · l load · h help · q quit                              │
└──────────────────────────────────────────────────────────────┘
```
Persistent left rail (nav + collectives always visible, no expand/collapse),
right pane for title / hints / future preview. Most "app-like".

---

## F · Minimal prompt (CLI splash)

```
┌──────────────────────────────────────────────────────────────┐
│                                                                │
│   ┌─ tui-taste ────────────────────────────────────────────┐  │
│   │  ████████╗ █████╗ ███████╗████████╗███████╗            │  │
│   │     ██║   ██║  ██║███████║   ██║   ███████╗            │  │
│   └────────────────────────────────────────────────────────┘  │
│                                                                │
│   collectives: uncdax · trip · food                            │
│                                                                │
│   taste> _                                                     │
│   type  new <name> · open <name> · help · quit                 │
│                                                                │
└──────────────────────────────────────────────────────────────┘
```
Typed command line instead of a menu. Power-user feel; `taste>` prompt takes
`new x` / `open uncdax`. Least clicky, most keyboard.

---

## quick compare

| | vibe | menu style | extra |
|---|---|---|---|
| A current | calm, focused | vertical, inline expand | framed box |
| B neofetch | data-dense | inline row | live stats |
| C boot-log | retro computer | button row | boot animation |
| D banner | bold poster | boxed tiles | edge-to-edge |
| E sidebar | app-like | always-visible rail | preview pane |
| F prompt | power-user | typed commands | no buttons |

Say which one (or "C menu + A frame", etc.) and I'll build it.
```
