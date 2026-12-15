# 3D shots built in Blender ("cinema shots")

Each episode gets a few 3D shots designed and built for it alone, after the cinema skill's method:
agree on a picture, build to it, prove it with a test frame, then render. GitHub's machines have no
GPU, so Blender runs on rented GPUs at [Modal](https://modal.com).

```
prepare (cloud)     one Claude call picks the stretches of narration that get a shot and writes their
                    briefs; Cloudflare paints a reference frame for each  → cinema/plan.json
blender (cloud)     a few shots at once: one short Claude call writes build.py with kit.py; the code
                    renders test frames; another short call checks them against the reference and
                    answers OK or small edits (at most 3 rounds); then Blender renders it in EEVEE,
                    every run on its own GPU at Modal → cinema/<shot>/clip.mp4
render (cloud)      the 12 machines render every beat as before, the shots' beats included
finish (cloud)      each delivered shot replaces its beats' picture; a missing or failed shot simply
                    leaves the normal visuals
```

The code: `longform/cinema.py` (planning, the build sessions, rendering, splicing),
`blender/kit.py` (the toolkit every shot is built with: how, never what), `blender/modal_render.py`
(Blender at Modal) and `.github/workflows/cinema.yml` (the blender jobs).

## Setting up (once)

1. modal.com → sign up (Starter plan) → set a spending limit in the workspace's settings.
2. Modal → Settings → API Tokens → New token; add both parts as repository secrets `MODAL_TOKEN_ID`
   and `MODAL_TOKEN_SECRET`.
3. The cinema skill's copy: upload its folder to the private repository as `skills/cinema-skill/`
   (SKILL.md and references/). The plans pick from its recipes; without it shots are designed freely.
4. Repository variables (Settings → Secrets and variables → Actions → Variables): `CINEMA_SHOTS` = how
   many shots an episode gets (0 or unset = off; start with 2), or `CINEMA_SHARE` = the share of each
   episode to cover (e.g. `0.5`), which works out the count.

Nothing else: each run deploys the renderer to Modal itself.

## How it runs

Claude builds `CINEMA_BUILDERS` shots at once. Each Blender run (a shot's test frames, or 90 frames of
its final render) goes to its own L4 GPU at Modal, up to `CINEMA_GPUS` at once; the Claude calls and
ffmpeg stay on GitHub's machine. Measured: 1.1 s a 1080p frame (the old PC's RX 580: 3.8 s).

GitHub stops a job at 6 hours, so each blender job has a 320-minute budget: no shot is started in its
last 45 minutes, and a Claude usage limit is not waited out past it. Shots it couldn't fit are set
aside, and a second job (then a third) carries on where it stopped, waiting the limit out first:
about 18 hours in all. The finish waits for them. Shots still not built keep the beats' normal visuals.

## Settings

| Variable | Default | |
|---|---|---|
| `CINEMA_SHOTS` | 0 in the workflow (off) | shots per episode |
| `CINEMA_BUILDERS` | 3 | shots Claude builds at once |
| `CINEMA_GPUS` | 10 | Blender runs at Modal at once, each on its own GPU (the Starter plan allows 10) |
| `CINEMA_MODAL_GPU` | L4 | the Modal GPU (T4 is cheaper and slower) |
| `CINEMA_OUTRO` | 1 | the outro always gets its own shot, designed for the episode (its title as the end card), even with `CINEMA_SHOTS` at 0; `0` keeps the plain board outro |
| `CINEMA_INTRO` | 1 | the cold open gets its own shots (`CINEMA_INTRO_SHOTS`, 3: one per line, the opening sting included, up to `CINEMA_INTRO_MAX_S`, 24 s, in all) showing what the episode is about, in place of the 1.2 s cartoon-scene sting; `0` keeps the old opening |
| `CINEMA_SHARE` | 0 (unused) | share of the episode to cover, up to 0.9; wins over `CINEMA_SHOTS` (0.5 of 14 minutes is about 47 shots) |
| `CINEMA_MODEL` | sonnet | the model that builds shots |
| `CINEMA_FIX_ROUNDS` | 3 | fix rounds after the first test |
| `CINEMA_MIN_S` / `CINEMA_MAX_S` | 6 / 12 | a shot's length in seconds |
| `CINEMA_IMAGES` | one per shot, up to 45 | Cloudflare reference frames per episode at most (each ~100 of the free 10,000 daily neurons) |

## What it costs

Each shot is about 3-5 short Claude calls, each starting fresh with a small prompt (the fixed rules and
toolkit list come first, so later calls read them from the cache). Nothing re-reads a long session.
Each shot is logged in `cinema/results.json` and the job's log: calls, test rounds, minutes, tokens
and the API-equivalent cost. The calls run on your subscription
(`CLAUDE_CODE_OAUTH_TOKEN`), never your API key; if a usage limit is reached the jobs wait for it to
reset (about 18 hours at most, see above) instead of failing. claude.ai → Settings → Usage shows the
effect on your plan.

Modal: a test run of 3 minutes on an L4 cost $0.06. The Starter plan includes $30 of compute a month,
about 40 L4-hours; half of an episode in shots is about 4 GPU-hours.

## Trying one shot by hand

With an episode folder that has `cinema/plan.json` (from a `prepare` run):

```
python -m longform.cinema build <slug> s01
```

It needs `claude`, ffmpeg, `pip install modal` with `modal setup` done, and the renderer deployed
(`modal deploy blender/modal_render.py`).

## Text that can't be read never airs

Every text in a shot (any FONT object, made with `kit.text` or plain bpy) is checked every third frame while it
is shown: wholly inside the frame, facing the camera (35 degrees at most), letters at least 38 px high, and
nothing in front of it (`kit.text_report`, written to `text_report.json`). Its contrast against what is right
behind it is measured in the rendered pixels (at least 3:1). Claude is shown every fault in its tests; a shot
with any fault left is not rendered, and a render with one is not used (its beats get their normal graphic).
