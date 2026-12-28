# long-videos

An unattended pipeline that writes, voices, renders and posts long documentaries. It runs on GitHub Actions, not here.
**This repository is public.** Settings, episode history, logs and the full description of the pipeline are in the private
repository, `<this repository>-private`; read its README before changing how a stage works.

## Rules

- Work on `main` and push there.
- Nothing here may name the channel, an episode or its topic: not in code, prompts, tests, comments or commit messages. Use
  neutral examples. Git hooks (`.githooks/check.py`) block a commit or push with words they recognise, only when the private
  repository is checked out beside this one. They don't see `gh` calls (comments, releases). Before the first commit of a
  session, `git config core.hooksPath` must print `.githooks`; if not, run `git config core.hooksPath .githooks`. Never skip
  them with `--no-verify`.
- Pushing to `main` changes the next night's run. Run the full tests first.
- A prompt and the code behind it change together: a new shot kind, pose or field goes into the prompt (`write.py`), the lint
  (`shots.py`), the renderer and a test.

## Tests

```bash
python3 -m pytest -q -n 4                         # everything: 2-3 minutes
python3 -m pytest -q tests/test_music_plan.py     # one file
ruff check .                                      # real errors only (ruff.toml)
```

- Setup, if packages are missing: `pip install -r requirements.txt pytest-xdist && npm ci && (cd remotion && npm ci)`.
  Without the npm packages the 3D scene and browser tests skip silently, so look at the skip count: 13 skips (Blender) is normal.
- The same hooks run Ruff on a commit's Python files, and the type check when it changes `remotion/src/`.

## What costs money

Never run these to try something out; ask first.

| Command | Spends |
|---|---|
| `python -m longform make`, `plan`, `prepare`, `render`, `finish`, or `stage` with a writing stage | Claude usage (`render` and `finish` have it look at the frames) |
| `make`, `prepare`, `render` or `stage <slug> voice` with `TTS_PROVIDER=elevenlabs` | ElevenLabs credits, by the character |
| `python -m longform.cinema build`, `modal ...` | Modal GPU time and Claude usage |
| Starting the workflows **Make episode** or **Post episode** | All of these; posting puts a video on YouTube |

Saved work is what keeps a rerun free: voice takes (`audio/take-*`), 3D shots, and segments cached by signature. Changes to
those keys or signatures can make a whole episode be paid for again.

## Map

`python -m longform` (`longform/__main__.py`) runs the stages; each writes a file in `episodes/<slug>/`, and a stopped run goes on
at the first one missing.

| Where | What |
|---|---|
| `longform/write.py`, `humanize.py`, `sums.py` | Topic, research, outline, script, fact-check, and the prompts |
| `longform/shots.py`, `variety.py`, `looks.py` | Shot rules and lint; what makes episodes differ |
| `longform/voice.py`, `delivery.py`, `sound.py` | Narration, music and effects |
| `longform/segments.py`, `render.py` | Beats to segments, the cache, joining and mixing |
| `longform/visual_check.py` | Claude looks at the frames and repairs broken beats |
| `longform/cinema.py`, `blender/` | 3D shots, built by Claude and rendered at Modal (`blender/README.md`) |
| `longform/llm.py` | Every Claude call: subscription first, API as the fallback |
| `longform/config.py` | Settings, all environment variables |
| `remotion/src/` | Low-poly scenes (React, Three.js) |
| `scenes/board.html`, `diagram.html` | The board and the full-screen graphics (HyperFrames) |
| `.github/workflows/` | `make-episode` (prepare, render on up to 12 machines, finish), `cinema` (3D shots), `post-episode`, `cleanup-runs` |

After changing the pipeline, have the `pipeline-reviewer` agent look at the diff before pushing.
