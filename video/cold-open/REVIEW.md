# Review: cold open v4 (21 Dec 2026)

Render: `renders/cold-open-v4.mp4`, 35.93 s (v3: 38.4 s), 1920 x 1080, 30 fps. v3, v2 and draft 1 are kept (`drafts/v3/` holds v3's source).

## What changed from v3 (the user: "speed it up a bit, while still staying pleasant to hear")
- Nothing on screen or in the words changed. The voice is 1.165x (v3: 1.12x, a 4% step) and the sentence pauses are about a quarter shorter; the beat before "That's why we built TestNinja" stays at 0.34 s.
- `tools/retime.py` moves every scene, animation and sound-effect hit onto the new voice through the speech segments, so each event still lands on its word. Frames were compared against v3 at matching moments.
- The tempo was solved so the music's drop and climax are exactly 12 bars apart. The music is now one continuous clip (no repeated bar), plus the song's last bar. Kick timing checked: first kick 1 frame after the first cut, the climax's first kick on the intro's first frame, and an unbroken beat into the ending.
- Measured: -13.6 LUFS, true peak -1.1 dBTP, no clipping. **Measured, not heard.**

## v3 review (still applies)

Render: `renders/cold-open-v3.mp4`, 38.4 s, 1920 x 1080, 30 fps. v2 (`renders/cold-open-v2.mp4`, 35.7 s) and draft 1 are kept.

## What changed from v2 (the user's notes)
- **Music re-cut to its strong parts.** v2 started in the track's quiet intro and never reached its climax. v3 is three downbeat-cut clips: the build lands its drop on the first cut, groove A runs under the bugs, the kick-less melodic part sits under the review and stats, the climax drops on the intro, and the song's own last bar ends it under the closing line. Kick spacing was checked across both edits on a simulated stem (0.55-0.6 s, no gaps).
- **Louder bed, carved.** 0.6 under the voice (v2: 0.22) with a carve that dips 1-2.5 kHz and ducks only while Mike speaks, so the groove swells in the pauses. The music now sits about 6 dB under the voice (v2: about 12 dB).
- **Support tickets are back.** New narration line "Within hours, support tickets pile up." (Mike, take B), over two support inboxes filling with real complaints about both bugs, counts to 312 and 187 open.
- The intro's macro pan is 0.8 s (was 1.0) so the closing line holds 2 s.

## What changed from draft 1 to v2
- **Voice:** ElevenLabs "Mike - Animation, Explainers & Gaming", eleven_v4. The opening line was regenerated with the spelling "Ease-Nook's" because Whisper heard take A's IPA version as "Eznik's"; take B of that line transcribes as "EaseNook's" and is spliced in (`tools/build-vo.py`).
- **No laptop zoom:** the hook blurs out cleanly into the pull request.
- **Riley:** now Fluent "woman technologist" (medium tone) with a 3D thumbs-up badge, in S2 and S4. The old pose is gone.
- **No sound on "every check passes".** The sparkle is removed.
- **New ending:** code review reads the code and can't catch what only breaks in use; AI writes the code and opens the PRs (Octoverse 2026, text only, no logo); QA has to catch up; "That's why we built TestNinja".
- **Intro clip:** snapcn "Announce Title" remade in brand colours (black, #FF7F22, #F94E1C, white; no glow, no violet).
- **Mobile example:** a grocery app (no brand name on screen). PR GRO-311 adds an address picker; `placeOrder()`, untouched, reads `options.addressId` while the PR sends `deliveryAddressId`, so the order goes to the default address. Real app in `~/Developer/grocery-app` (8 passing tests), captured at 402 x 874 @3x, shown in a rebuilt iPhone 16 Pro frame. The user turned down the first idea ($50 typed, $5,000 confirmed) as too comic.
- **Pace:** 47.5 s down to 35.7 s. The fallout scene (order counter, support inbox, facepalms) is cut. The voice is 1.12x with tightened sentence pauses.
- **Music:** the user's "Afro Wave Dynamics", entered at 5.15 s so its drop lands on the cut to Friday.

## What was measured, and what was only looked at
- `hyperframes check` (v3): OK. Lint, runtime, layout, motion, contrast and audio show no errors.
- Looked at (v3): the beat sheet, all seven seams (the two tickets seams fixed to blur in and out), and frames pulled from the final MP4.
- Audio, measured on the v3 render: −13.4 LUFS integrated, true peak −1.1 dBTP, no clipping; per-second mix level stays within 1–2 dB of the voice during speech, −14 to −15 dB RMS under the intro. **Measured, not heard.** The music edits were checked by their kick timing, not by ear.
- The "Easenook" pronunciation was checked by transcript only (Whisper medium.en: "EaseNook's").

## Warnings kept on purpose
- `text_below_floor`: diff lines, PR meta and app text are 19–24 px. They are product texture; titles, rings and pills carry the story.
- `line_unread` on "9:00 AM" (0.66 s), "It can't catch…" (2.6 s) and the intro's "That's why we built" and macro line: each is spoken as it shows, and the snapcn shots are cut fast by design.
- `line_unread` on individual tickets: the inbox is a pile-up meant to be scanned, not read line by line.
- `duplicate_media_discovery_risk`: the bot sticker and the TestNinja icon each appear twice in one scene.

## Weakest shots and what to change with more time
- S4 (grocery) packs the PR, three checks and four phone states into 6.25 s. It reads at full speed, but a stranger may miss the green ring on "Home" (0.35 s).
- Phone taps have no on-screen touch cue, only a soft click; the state changes carry them.
- The close is plain by design (logo + one line on black). A product shot behind it would be stronger, but that belongs to the next segment.
- After the music's last bar stops (37.2 s) the close holds about 1 s in near silence before the cut.
- The intro's rush is a scale + rake tween, not snapcn's sampled motion blur.

## Not built
- A Studio preview handoff (`npx hyperframes preview --background`) was skipped. Open it with `npm run dev` or `hyperframes open .` to keep editing.
