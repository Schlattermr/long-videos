# 3D shots built in Blender ("cinema shots")

Each episode gets a few 3D shots designed and built for it alone, after the cinema skill's method:
agree on a picture, build to it, prove it with a test frame, then render. They are built on your own
PC (a GitHub self-hosted runner), because GitHub's machines have no GPU.

```
prepare (cloud)     one Claude call picks the stretches of narration that get a shot and writes their
                    briefs; Cloudflare paints a reference frame for each  → cinema/plan.json
blender (your PC)   per shot, a short Claude Code session writes build.py with kit.py, renders test
                    frames, compares them with the reference, fixes (at most 2 rounds); then Blender
                    renders it on the GPU (EEVEE) → cinema/<shot>/clip.mp4
render (cloud)      the 12 machines render every beat as before, the shots' beats included
finish (cloud)      each delivered shot replaces its beats' picture; a missing or failed shot simply
                    leaves the normal visuals
```

The code: `longform/cinema.py` (planning, the build sessions, rendering, splicing) and
`blender/kit.py` (the toolkit every shot is built with: how, never what). `blender/benchmark.py`
times a PC.

## Setting up your PC (once)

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
   - `CINEMA_SHOTS` = how many shots an episode gets (0 or unset = off; start with 6-8 on Pro)

## Settings

| Variable | Default | |
|---|---|---|
| `CINEMA_SHOTS` | 0 in the workflow (off) | shots per episode |
| `CINEMA_MODEL` | sonnet | the model that builds shots |
| `CINEMA_FIX_ROUNDS` | 2 | test frames after the first |
| `CINEMA_MIN_S` / `CINEMA_MAX_S` | 6 / 12 | a shot's length in seconds |
| `CINEMA_IMAGES` | 12 | Cloudflare reference frames per episode at most (~1,200 of the free 10,000 daily neurons) |
| `CINEMA_MAX_TURNS` | 40 | Claude Code turns per shot at most |

## What it costs

Each shot's Claude session is logged in `cinema/results.json` and the job's log: turns, minutes,
test frames, tokens and the API-equivalent cost. The sessions run on your subscription
(`CLAUDE_CODE_OAUTH_TOKEN`), never your API key; if a usage limit is reached the job waits for it to
reset (up to 3 days) instead of failing. claude.ai → Settings → Usage shows the effect on your plan.

## Trying one shot by hand

With an episode folder that has `cinema/plan.json` (from a `prepare` run):

```
python -m longform.cinema build <slug> s01
```
