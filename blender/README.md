# 3D shots built in Blender ("cinema shots")

Each episode gets a few 3D shots designed and built for it alone, after the cinema skill's method:
agree on a picture, build to it, prove it with a test frame, then render. GitHub's machines have no
GPU, so Blender runs on a rented GPU at [Modal](https://modal.com) (the default), or on your own PC.

```
prepare (cloud)     one Claude call picks the stretches of narration that get a shot and writes their
                    briefs; Cloudflare paints a reference frame for each  → cinema/plan.json
blender (cloud)     per shot, one short Claude call writes build.py with kit.py; the code renders test
                    frames; another short call checks them against the reference and answers OK or
                    small edits (at most 2 rounds); then Blender renders it in EEVEE, every run on
                    a GPU at Modal (or on your PC) → cinema/<shot>/clip.mp4
render (cloud)      the 12 machines render every beat as before, the shots' beats included
finish (cloud)      each delivered shot replaces its beats' picture; a missing or failed shot simply
                    leaves the normal visuals
```

The code: `longform/cinema.py` (planning, the build sessions, rendering, splicing) and
`blender/kit.py` (the toolkit every shot is built with: how, never what). `blender/modal_render.py`
is the Blender at Modal. `blender/benchmark.py` times a machine; the "Modal GPU benchmark" workflow
runs it at Modal (`blender/modal_benchmark.py`).

## Rendering at Modal (the default)

Each Blender run (a shot's test frames, or 45 frames of its final render) goes to its own L4 GPU at
Modal, up to `CINEMA_GPUS` at once; the Claude calls and ffmpeg stay on GitHub's machine. Measured:
1.1 s a 1080p frame (your RX 580: 3.8 s). A test run of 3 minutes cost $0.06; Modal's Starter plan
includes $30 of compute a month, which covers about 4 GPU-hours of shots an episode, every week.

1. modal.com → sign up (Starter plan) → set a spending limit in the workspace's settings.
2. Settings → API Tokens → New token; add both parts as repository secrets `MODAL_TOKEN_ID` and
   `MODAL_TOKEN_SECRET`.
3. Set `CINEMA_SHOTS` (or `CINEMA_SHARE`) as below, and put the cinema skill's copy in place (step 4
   below). Nothing else: the workflow deploys the renderer.

GitHub's machines stop a job at 6 hours, so there the shots have a 320-minute budget: no shot is
started in its last 45 minutes, and a Claude usage limit is not waited out past it. Shots not built
keep the beats' normal visuals. For a big `CINEMA_SHARE` on a plan with tight limits, your PC waits
limits out for up to 3 days.

## Setting up your PC instead (optional)

Set the repository variable `BLENDER_REMOTE` = `pc`, then:

1. Install, in PowerShell (one at a time; you need Blender 5.3 too):
   `winget install Git.Git`, `winget install Python.Python.3.12`, `winget install OpenJS.NodeJS.LTS`,
   `winget install Gyan.FFmpeg`, then in a new window `npm install -g @anthropic-ai/claude-code`.
2. GitHub → this repository → Settings → Actions → Runners → New self-hosted runner → Windows x64.
   Run the commands it shows. In `config.cmd`: labels `blender`; "run as a service" **N** (a service
   has no desktop session, and EEVEE needs one for the GPU). Start it with `C:\actions-runner\run.cmd`
   (a shortcut to it in `shell:startup` starts it at every login).
3. Settings → Actions → General → "Fork pull request workflows from outside collaborators" →
   "Require approval for all external contributors" (the repository is public: no one else's code
   should ever reach your PC).
4. The cinema skill's copy: upload its folder to the private repository as `skills/cinema-skill/`
   (SKILL.md and references/). The plans pick from its recipes; without it shots are designed freely.
5. Repository variables (Settings → Secrets and variables → Actions → Variables):
   - `BLENDER_EXE` = `C:\Program Files\Blender Foundation\Blender 5.3\blender.exe`
   - `CINEMA_SHOTS` = how many shots an episode gets (0 or unset = off; start with 2, then 6-8 on Pro),
     or `CINEMA_SHARE` = the share of each episode to cover (e.g. `0.5`), which works out the count

## Settings

| Variable | Default | |
|---|---|---|
| `CINEMA_SHOTS` | 0 in the workflow (off) | shots per episode |
| `BLENDER_REMOTE` | (Modal) | `pc` = build and render on your PC's self-hosted runner instead |
| `CINEMA_GPUS` | 6 | Blender runs at Modal at once, each on its own GPU (the Starter plan allows 10) |
| `CINEMA_MODAL_GPU` | L4 | the Modal GPU (T4 is cheaper and slower) |
| `CINEMA_SHARE` | 0 (unused) | share of the episode to cover, up to 0.9; wins over `CINEMA_SHOTS` (0.5 of 14 minutes is about 47 shots) |
| `CINEMA_MODEL` | sonnet | the model that builds shots |
| `CINEMA_FIX_ROUNDS` | 2 | fix rounds after the first test |
| `CINEMA_MIN_S` / `CINEMA_MAX_S` | 6 / 12 | a shot's length in seconds |
| `CINEMA_IMAGES` | one per shot, up to 45 | Cloudflare reference frames per episode at most (each ~100 of the free 10,000 daily neurons) |

## What it costs

Each shot is about 3-5 short Claude calls, each starting fresh with a small prompt (the fixed rules and
toolkit list come first, so later calls read them from the cache). Nothing re-reads a long session.
Each shot is logged in `cinema/results.json` and the job's log: calls, test rounds, minutes, tokens
and the API-equivalent cost. The calls run on your subscription
(`CLAUDE_CODE_OAUTH_TOKEN`), never your API key; if a usage limit is reached the job waits for it to
reset (up to 3 days) instead of failing. claude.ai → Settings → Usage shows the effect on your plan.

## Trying one shot by hand

With an episode folder that has `cinema/plan.json` (from a `prepare` run):

```
python -m longform.cinema build <slug> s01
```
