# Sound effects

Every sound effect in the videos is a recording (nothing is synthesized). The ones that may be shared are here; the rest are in `sfx/` in the private repository, laid out the same way, and both are used. One folder per effect; put one or more files in it (wav, mp3, ogg or flac). Several files take turns, so a sound doesn't repeat. Each is cut to 2.5 seconds (a camera flash to 0.45) and levelled automatically. An effect whose folder is empty or missing plays nothing.

Effects are accents: the pipeline keeps them apart (each kind has a minimum gap, and no two play within 0.8 s), so a video has roughly one every 5 seconds.

| Folder | Plays when |
|---|---|
| `whoosh/` | A whip pan (at most one every 12 seconds) |
| `impact/` | A chapter card or the title card lands (a low boom or hit) |
| `pin/` | A photo is pinned to the board (a thumbtack in cork) |
| `slap/` | A number, chart, clipping, tag or list lands on the board (paper on a surface) |
| `stamp/` | A rubber stamp ("BANKRUPT", "FRAUD") |
| `scratch/` | Handwriting appears (pen or marker on paper) |
| `typewriter/` | A timeline appears, or a document's lines are typed (a few typewriter keys) |
| `cash/` | A dollar figure lands (a till or coin) |
| `click/` | A sticky note, quote, label or checklist pops up; a news line, message, window or comic panel comes in |
| `flash/` | A photo flashes onto the board (with a white camera flash on screen) |

`click/` and `flash/` are cut from two Pixabay sounds (a mouse click, a camera flash): the click split into its press and release plus a slightly higher press, the flash trimmed to the shutter and its tail, filtered and a slightly lower copy added.

This repository is public, so here only add sounds you may redistribute: CC0 / public domain (e.g. Freesound filtered to CC0) or the Pixabay Content License. Not YouTube Audio Library sounds, whose terms don't allow sharing the files.
