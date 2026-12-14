# Brief template for editor / expert-editor
<!-- Jarvis fills the brackets and pastes the whole thing into the agent's prompt. Short: ~15 lines.
     Sub-agents do not see your memory: every hard rule they need must be written here. -->
**Goal**: [video, account, version] → output `media/<account>/exports/<account>_YYYY-MM-DD_N_vX.mp4`
**Inputs**: voice [path], script [path], recipe [brain/recipes/…], feedback [file or list]
**Keep from the previous version**: [what the user liked]
**Change**: [numbered list, 1 piece of feedback = 1 line]
**Account rules**: [3-5 rules from the account sheet: music or not, art direction, call to action,
minimum length, subtitles]
**Always**: 1080x1920, ~6 Mbps (`-b:v 6M -maxrate 7M -bufsize 12M`), H.264 High level 4.2, AAC,
`+faststart`; safe zones free (bottom 22 %, top 7 %, right-hand buttons); cut right after the last
word; heavy commands through `bin/heavy`; delete nothing (move to `trash/`).
**Voice-over, always**: cut every silence longer than 0.3 s and speed the voice up if it is too slow
(`python3 tools/voice_derush.py voice.mp3 voice_clean.wav [--speed 1.1]`), then check with
`silencedetect` (d=0.3) before delivering.
**End**: run `python3 tools/delivery_check.py <output> [--min-duration 60] [--fps 60]`, look at the
`_zones.jpg` sheet with Read, and return the report below.

Report (8-10 lines): files produced; the "Result" line of delivery_check + every remaining WARNING;
safe zones ("nothing in the zones" or the moments that overflow); feedback applied n/N (not done or
partial, with the reason); not checked (real listening, meaning of the pictures…); observed level
N2 or N3 (expert-editor).
