# Help Media Builder

Build-time tooling only. The miniapp needs no Python, Playwright or ffmpeg at runtime.
The output is H.264 MP4, PNG posters matching the video dimensions, and UTF-8 WebVTT.
MP4 files are local build artifacts. Run the full build after a fresh clone to
generate the videos before previewing or packaging the help library.

## Windows Commands

Run from the repository root. The builder starts a loopback-only demo server.

```powershell
$env:PYTHONIOENCODING = 'utf-8'
python -m pip install -r tools/help_media/requirements.txt
npm install --prefix .cache/help-media-runtime gsap@3.14.2
python tools/help_media/build.py --check
python tools/help_media/build.py
python tools/help_media/verify.py --decode
```

The installed Edge browser is used in headless mode. Node is used only to evaluate
FAQ declarations in a new, empty VM context. Set `HELP_MEDIA_NODE` to override the
default Codex-provided Node executable path.

For a quick visual review, pass `--only` with a question substring or asset ID.
`--staff-only` renders staff guides into the same preview directory. Partial
builds write to `tools/help_media/.cache/rendered`. Use `--fresh` to recapture
source screens and `--gsap` to use an existing local `gsap.min.js`.

## HyperFrames walkthroughs

Every guide uses the same HyperFrames composition. It shows the captured viewport
and highlights the relevant control. Short transitions lead into each chapter.
The reading time includes an extra 1.5 seconds per chapter. Mobile-only guides
use a portrait composition. The receipt, student card, and delivery guides capture
the full workflow in a single demo session per guide.

The generated projects in `tools/help_media/.cache/compositions` can also be
opened with the HyperFrames CLI. The batch renderer samples the GSAP timeline
during transitions and holds the final image for the rest of each chapter.
It encodes those frames with FFmpeg and writes the revised chapter times to WebVTT
and the help catalog.

## Sources and Contract

- `extract_faq.cjs`: reads current FAQ metadata, without calling application code.
- `scenarios.py`: explicit staff shot lists and reviewed DOM selector aliases.
- `scenario_family.py`: independently maintained family-safe shot lists.
- `review_family.py`, `review_staff.py`: explicit, topic-specific video scripts
  reviewed independently from the longer FAQ text; `review.py` requires full coverage.
- `screens.py`: actual miniapp DOM rendered with demo or browser-memory fixtures.
- `external.py`, `templates/external.html`: marked reconstructions of external
  mail, MAX, spreadsheet and device screens, with no working invitations.
- `assets/parent-invitation.png`: the supplied real email screenshot used for
  parent registration (overview, then a close-up of the actual invitation link).
  The personal QR, recipient name and pupil records are covered before import;
  the unredacted source is never shipped. This email is not a reconstruction.
- `capture.py`: local-only request guard, visible-target checks and viewport captures.
- `capture_hyperframes.py`: multi-step demo walkthroughs for the three guided flows.
- `hyperframes.py` and `templates/hyperframes.*`: layout, transitions, posters and MP4 encoding.
- `build.py`: chapter timing, captions and catalog output.
- `verify.py`: current FAQ coverage, roles, captions, media structure and decoding.

Generated `app-help-media-catalog.js` declares `HELP_MEDIA_CATALOG` keyed by the
**exact current FAQ question**. Each record has `id`, `title`, `duration` in
seconds, video dimensions, an asset version, and `steps: [[seconds, title, text], ...]`. The matching files are
`assets/help/guides/<id>.mp4`, `.png` and `.vtt`. `HELP_TOP_GUIDES` supplies native
picker metadata and explicit audiences; every top guide includes `staff`.

Coverage is driven by `item.video === true`, not by a historical FAQ count. The
builder rejects missing reviews, missing or off-screen targets and staff screens
inside a family-visible recording. Video chapters are intentionally shorter than
FAQ answers: no automatic outcome repetition or common support tutorial is added.
Each troubleshooting plan contains only its own checks and relevant next action.
Steps marked as clicks must target a clickable control.

## Safety and Limitations

Only the unsigned `demo=1` local routes are opened. All backend endpoints,
non-GET requests and external hosts are blocked. Browser contexts are disposable.
Nothing is sent to MAX, email, the signed database, production or a VPS.

Forms unavailable in demo (including import preview, invitation results, owner
tickets, notification preferences and some confirmations) use **the real app
markup with isolated in-memory fixtures**, marked as reconstructions. External
apps are illustrative reconstructions, not pixel-exact recordings of a specific
MAX/mail/Excel version. Account-check panels are explanatory, not a role-picker
screen in MAX. Mail invitations use the underlined word `ссылке`; all displayed
addresses in reconstructed screens use `example.invalid`. The supplied email
retains public school contacts as image pixels, with personal data and its QR
covered. Other QR images are deliberate non-working examples.

The final focused step explains what a user must verify. Reconstructed confirmations are
not evidence that a backend write, delivery or real support submission occurred.
The dedicated support guide covers sending and the example confirmation number;
other clips do not repeat that entire flow. Clips are silent; captions and chapter text carry
the instructions. Runtime controls, role filtering and autoplay policy are owned
by the miniapp, not this builder.

Ignored `.cache/` contains disposable source shots, frame sequences
and request audit. No auth credentials or signed sessions are used or stored.
