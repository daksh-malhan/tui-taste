---
name: verify
description: How to run and drive tui-taste end-to-end for runtime verification (pty + pyte, no tmux on this machine).
---

# Verifying tui-taste at the terminal surface

No tmux installed. Drive the real app on a pty and render frames with `pyte`:

1. `pip install --target <scratchpad>/pylibs pyte` (keep project venv clean).
2. Spawn `.venv/bin/python -m tui_taste` with **stdin, stdout AND stderr on the
   pty slave** — Textual renders to stderr here; stdout-only capture stays blank.
   Env: `TERM=xterm-256color`, `COLORTERM=truecolor`. Set winsize via
   `TIOCSWINSZ` on the slave (120×35 works).
3. Feed master reads into `pyte.ByteStream(Screen)`; `screen.display` is the
   frame, `screen.buffer[r][c].fg` gives truecolor hex (e.g. DIM = `6e6650`).
4. A working driver script pattern lives in the session scratchpad as
   `drive_tui.py` (rewrite from this recipe if gone).

Gotchas:
- Boot screen auto-dismisses in ~1.6 s — snapshot within 1 s or you'll only see
  the landing deck. Any key skips it.
- Landing animations (orbit timer, BootScreen) are gated off when
  `app.is_headless` — Textual's `run_test()` pilot can NOT observe them; the
  pty path is required.
- Mouse: inject SGR sequences on the master. Move `\x1b[<35;COL;ROWM`, click
  press/release `\x1b[<0;COL;ROWM` + `...m`, drag motion (button held)
  `\x1b[<32;COL;ROWM`, 1-based screen coords. The DEEP FIELD panel spans
  ~cols 33–89 at 120 wide (nav panel 30 + margins) — events outside it never
  reach `_Starfield`.
- Resize: `TIOCSWINSZ` on the master + `SIGWINCH` to the process group, and
  `screen.resize()` on the pyte side.
- Clean exit: type `quit` + `\r` on the landing command line; expect code 0.

Flows worth driving: boot → deck; planets move over ~2 s (orbital motion);
top-down default = markers only bright PRIME `f0e6c8`; click empty sky →
helm mode (border subtitle shows "w/s tilt · a/d spin · q back"); `s` keys
pitch the camera → DIM `6e6650` far-side markers appear over a ~14 s sweep;
`d` yaws (field re-plots, planets persist); `q` releases helm and the
command line types again; click a `◐ name` docks the collective; `q` in the
collage undocks; 80×24 resize.
