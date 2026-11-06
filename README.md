# YouTube Clipper MVP

Local-first YouTube clipping app for macOS.

Flow:
1. Paste a YouTube URL.
2. Backend downloads the video with yt-dlp.
3. Whisper creates a timestamped transcript.
4. The AI model scores interesting transcript windows (100% AI score); the local
   heuristic (signals A–G) is used only when AI is unavailable. A second AI pass then
   re-ranks the shortlist head-to-head (see *Clip scoring* below).
5. User selects a clip.
6. FFmpeg renders a 1080x1920 vertical MP4 with burned-in captions.

> Use only videos you own or have permission to download/edit. Respect YouTube's Terms and copyright.

## Requirements

- macOS 13.0 or newer (the launcher, bundled Python, and ffprobe are built with
  `minos` 13.0; in-app window recording needs ScreenCaptureKit)
- Python 3.11+
- Node.js 20+
- ffmpeg
- yt-dlp

Install:

```bash
brew install ffmpeg yt-dlp
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements.txt

cd frontend
npm install
cd ..
```

## Build the macOS app

```bash
./scripts/build_app.sh
open dist/MenoClipper.app
```

The script produces `dist/MenoClipper.app`, a self-contained bundle. Opening it starts
the backend and frontend, then opens the UI in your default browser at
http://127.0.0.1:3000. There is no separate window and no setup step.

A menu-bar icon (**M**) stays while the app runs:

- **Buka MenoClipper** — open the UI in the browser again
- **Muat Ulang Server** — restart both servers
- **Buka Folder Log** — `~/Library/Logs/MenoClipper/`
- **Buka saat login** — start MenoClipper automatically when you log in (toggle)
- **Keluar MenoClipper** — stop both servers and quit

Quitting from the menu (or force-quitting the app) stops both servers.

What goes inside:

- `Contents/Resources/frontend` — Next.js standalone server
- `Contents/Resources/backend` — FastAPI app
- `Contents/Resources/venv` + `python` — Python runtime with only the packages the
  backend imports (`scripts/slim_venv.py` prunes the rest)
- `Contents/Resources/bin` — `node`, `ffmpeg` (libass), `ffprobe` + its dylibs
- `Contents/MacOS/MenoClipper` — Swift launcher (menu bar, opens the browser)

User data stays outside the bundle. `Contents/Resources/defaults.json` records the
project `data/` folder captured at build time; override it with `MENOCLIPPER_DATA`.

Logs: `~/Library/Logs/MenoClipper/`.

The bundle is signed with a local self-signed certificate, not notarized. Create it once
with `./scripts/make_signing_cert.sh`; keeping the same certificate means macOS
permissions (Screen Recording) survive rebuilds. On another Mac, right-click → Open (or
`xattr -dr com.apple.quarantine MenoClipper.app`). It is also built for the architecture
of the machine that runs the build.

Run backend:

```bash
source .venv/bin/activate
uvicorn backend.main:app --reload --port 8000
```

Run frontend in another terminal:

```bash
cd frontend
npm run dev
```

Open http://localhost:3000

## Environment

Copy `.env.example` to `.env`.

AI scoring is optional but recommended. Without an API key (or when the provider returns
an error such as `HTTP 429`), the app still works and falls back to the local A–G
heuristic, and the UI says so in the analysis notice.

## Clip scoring

Scoring runs in two stages.

1. **Per-clip scoring.** Candidates are sent to the AI in small batches. Each clip gets
   five dimensions scored 0–10 — hook strength, emotional peak, standalone clarity, share
   trigger, rewatch value — and the total (0–50) is scaled to 0–100. The prompt is
   explicitly calibrated: the model is told its scores will be compared against clips from
   other batches, must not inflate scores to pass a threshold, and is given a strict
   example (`9/7/9/8/6 = 39/50`, not 48).
2. **Cross-batch re-rank.** Batch scores are produced independently and are not
   comparable, so one extra cheap call acts as a judge over the shortlist
   (`clip count × 2` candidates). It sees duration, topic, reasoning, and the first/last
   220 characters of each clip — never the old scores — and returns only an ordering.
   That order is stored as `judge_rank` and decides which clips are selected.

If the judge call fails for any reason (timeout, malformed JSON, no key), ranking falls
back to the raw scores and nothing is lost. `score` and `ai_score` are always kept as
computed; the judge changes order only.

When AI is unavailable, `score` is the local A–G heuristic and `scoring_mode` is
`"local"`; when AI is used it is `"ai"`. Both are stored per clip for debugging. If only
some batches succeed, the analysis notice says how many clips were AI-scored, so a mixed
AI/local ranking is never presented as fully AI.

## Clip boundaries

Every candidate window must end on a sentence that is actually finished. A compact
closure score (punctuation, hanging prepositions/conjunctions/modals, transitive verb
suffixes, trailing numbers, closing particles) decides whether a segment may end a clip;
if no candidate passes, the old punctuation/pause rule is used so the list is never empty.

On top of that, windows that start mid-thought ("Karena…", "Tapi…") are shifted back up
to three segments when duration allows, and an end that lands right before a payoff
("ternyata…", "akhirnya…", "…juta") is extended over it, within the clip duration limit.
AI-suggested end times get the same closure check: if the suggested last segment hangs,
the next finished segment within 8 seconds is used instead.

Each segment also carries `nrg` / `nrg_peak` (RMS energy normalized per video, 0–1) for
new transcriptions. It is only supporting evidence for the AI and never changes the
score weights.

## Studio clips (`/obs`)

Besides YouTube clips, the app can record a window and render a 9:16 clip from that recording:

1. Open `/obs`, pick a window, and record (ScreenCaptureKit).
2. Mark IN / OUT on the recording.
3. Pick a layout, subtitles, language, and optional source watermark.
4. Render, inspect the preview pop up, and optionally copy the file to the output folder.

Layouts: landscape + blur, center crop, talking head, multicam auto, 2 speaker,
media share, **media share auto**, and reaction custom.

**Media share auto** tracks the picture-in-picture window (the video being watched)
across the clip and renders one area per segment, so the PiP stays framed even when
it moves during the live stream. The UI shows the detected segments plus sample
frames with the area box drawn, so results can be checked before rendering.

## Studio requirements

The studio features need the bundled ScreenCaptureKit helper
(`backend/window_capture.swift`, built on first use) and an ffmpeg build with libass
for burned-in captions (`~/bin/ffmpeg-ass/ffmpeg` here).

## Current state

`PROGRESS.md` is the working log: what is finished and tested, what is pending, known
constraints, and the checklist for a new session. Read it before changing anything —
several behaviours there look like bugs but are deliberate.

Clip selection now includes calibrated AI scores, a cross-batch judge, sentence-closure
boundaries with start/payoff adjustment, and optional audio-energy signals. The bundle in
`dist/` needs a rebuild (`./scripts/build_app.sh`) to pick up code changes.

