# 3D shots built in Blender ("cinema shots")

Each episode gets a few 3D shots designed and built for it alone, after the cinema skill's method:
agree on a picture, build to it, prove it with a test frame, then render. GitHub's machines have no
GPU, so Blender runs on rented GPUs at [Modal](https://modal.com).

```
prepare (cloud)     one Claude call picks the stretches of narration that get a shot and writes their
                    briefs; Cloudflare paints a reference frame for each  → cinema/plan.json
blender (cloud)     a few shots at once: one short Claude call writes build.py with kit.py; the code
                    renders test frames; another short call checks them against the reference and
                    answers OK or small edits (at most 3 rounds); then Blender renders it, every run in
                    Cycles on its own GPU at Modal → cinema/<shot>/clip.mp4
render (cloud)      the 12 machines render every beat but the planned shots' own, which they leave empty
finish (cloud)      each delivered shot is laid over its beats; the beats of a missing or failed shot are
                    rendered here with their normal visuals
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

Claude builds `CINEMA_BUILDERS` shots at once. Each Blender run (a shot's test frames, or 60 frames of
its final render) goes to its own L4 GPU at Modal, up to `CINEMA_GPUS` at once; the Claude calls and
ffmpeg stay on GitHub's machine. Measured there: 6.8 s a 1080p frame in
Cycles (64 samples, with haze), 1.1 s in EEVEE.

GitHub stops a job at 6 hours, so each blender job has a 320-minute budget: no shot is started in its
last 60 minutes, and a Claude usage limit is not waited out past it. Shots it couldn't fit are set
aside (as is a shot that Modal could not run at all: an outage, or its spending limit), and a second job (then a third) carries on where it stopped, waiting the limit out first:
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
| `CINEMA_SHARE` | 0 (unused) | share of the episode to cover, up to 0.9, the cold open's and the outro's own shots included; wins over `CINEMA_SHOTS` (0.5 of 14 minutes is about 47 shots in all) |
| `CINEMA_MODEL` | claude-sonnet-5-6 | the model that builds shots |
| `CINEMA_FIX_ROUNDS` | 3 | fix rounds after the first test |
| `CINEMA_MIN_S` / `CINEMA_MAX_S` | 6 / 12 | a shot's length in seconds |
| `CINEMA_RENDERER` | intro | `intro`, `cycles` or `eevee`. See "Cycles for the opening, EEVEE for the rest" |
| `CINEMA_CYCLES_SAMPLES` | 48 | Cycles samples (with denoising) |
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
about 40 L4-hours. In Cycles a 9-second shot takes about half an hour of GPU time to render and up to as much again in
tests: an estimate from the measured seconds a frame, 10-12 GPU-hours for 12 shots.

The blender job's log tells about how much Modal credit was used: a line for each shot (final renders, previews, tests) and a
total at the end, also shown on the run's page. It is estimated from machine time and Modal's list prices (`PRICES` in
`modal_render.py`), because only Modal's Team plan can report the bill itself; the exact figure is at modal.com, Usage and
Billing. One real run, all in Cycles, came to about $0.65 a shot.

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

## Cycles for the opening, EEVEE for the rest

The opening's shots (`intro1`, `intro2`...) are tested and rendered in Cycles: real light, reflections, haze and depth of
field. Every other shot is tested and rendered in EEVEE, about six times faster and cheaper; with its ray-traced
reflections on (`kit.start()`), the same shots side by side differ little, except where there is a lot of metal, glass or
fine detail. The whole-shot preview is always in EEVEE: it is looked at for movement and flicker, not for its light.

`CINEMA_RENDERER` (a repository variable) changes that: `cycles` for every shot, `eevee` for none.

For a shot in Cycles `longform/cinema.py` sets `CINEMA_ENGINE=CYCLES` and `kit.start()` switches it on: OptiX, else CUDA,
48 samples, adaptive, denoised, the final render in 60-frame chunks (a chunk per GPU, so one stays inside Modal's hour).
A run that finds no GPU Cycles can use is done in EEVEE there and then, and a shot whose Cycles render does not deliver (a
timeout, a damaged frame, a blank or far too dark result) is rendered again in EEVEE; the log says so ("the Cycles render
did not deliver"). Text that can't be read in the Cycles render is put right first (a dark card behind it, or left out) and
the shot rendered in Cycles once more: two full renders at most. Check a run's log for `CYCLES on OPTIX` and the seconds per frame.

Flicker is smoothed only in the stretches where the camera holds still: smoothed while it moved, lettering smeared. If Modal
has switched the workspace off (its monthly credit or spending limit is used up), the job stops asking at once, the shots left
are the normal graphics, and the run's log says so.

## The channel's look

Each shot's brief carries the episode's look (`longform/looks.py`: wall and floor colours, accent, board) as a rule
above the cinema skill's own colour advice, and the finished clip is tinted toward the look's colour (`look.json`,
`cinema.tint_filter`, about half the look's `tintK`) so the 3D shots sit with the Remotion scenes.

## Which beats get a shot

The planner is shown a tag on lines that suggest a kind of picture (`[figure]` a number that moves, `[document]`, `[collapse]`,
`[reach]`; `cinema._TAGS`) and the recipe menu names each recipe's file, so figures go to the chart and money recipes,
papers to the archive and case-file recipes, collapses to the domino and chain recipes, and spread to the map and
network recipes. It is a hint: a line that shows its narration literally still wins.

## Sound

The shots are silent, but what pops in during one is not: `kit.pop` writes each pop to `sound.json`
(a click for a label, a till for a dollar figure, a paper slap for a card or object), `cinema.sound_events` places
them on the episode's timeline, and `render.mix` lays them over the shot's stretch, which loses the sound effects
the replaced beats would have made. [librosa](https://librosa.org) finds each music track's beats (`sound.beat_times`) and
`sound.snap_to_beats` moves an effect onto a beat when one is within 0.12 s. Without librosa the effects keep their times.
