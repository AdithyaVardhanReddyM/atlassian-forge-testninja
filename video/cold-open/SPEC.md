# Cold open v3: "Every check passes"

GOAL:    In under 40 s the viewer sees two real bugs pass every check (one web, one mobile), sees the support tickets pile up,
         hears why code review can't catch them while AI ships more code than ever, and lands on TestNinja's title.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps.
TIME:    38.4 s x 30 = 1152 frames. Narrated: the voice (assets/voice/vo.wav, 34.37 s) is the clock; word timings in
         assets/voice/vo.transcript.json.
VOICE:   ElevenLabs "Mike - Animation, Explainers & Gaming" (cBTYF7NiJbR8Bvmdeuse), eleven_v4. Take A, with take B of the opening
         line spliced in (it says "EaseNook's" clearly) and the tickets line ("Within hours, support tickets pile up.", take B) inserted
         after "The order goes to Work.". Pauses tightened (P2 sets when the intro lands), sped to 1.12x, -16 LUFS. Rebuild: tools/build-vo.py.
MUSIC:   The user's "Afro Wave Dynamics" (assets/music/afro-wave.mp3), 105 BPM, bar 2.2857 s. Sections (measured): silence 0-4.6,
         quiet intro and build 4.6-13.76, groove A 13.76-32.05 (kick), melodic part without kick 32.05-41.19, climax 41.19-59.45
         (kick), end. Three clips cut on downbeats with 40 ms crossfades:
           music-1 from 10.807 s: the build under the hook, the drop on the first cut (2.95), groove A, then the melodic part;
           music-2 at 25.79 from 34.312 s: one melodic bar repeated, so the climax drops on the intro (32.67);
           music-3 at 34.933 from 57.17 s: the song's last bar; it stops at 37.21 under the finished closing line.
         Bed 0.8 in the build, 0.6 under the voice with a carve (strength 0.4: dips 1-2.5 kHz and ducks only while Mike speaks),
         0.85 for the intro's music-only part. Measured: -13.4 LUFS, true peak -1.1 dBTP.
LOOK:    Store world: paper #EFE7DB, the real Easenook site in a plain browser window 1440 wide at (420, 64), URL pill only.
         Dev world: #14161B, code JetBrains Mono 19-22 px (texture). Grocery world: #ECEEEA with the real app in an iPhone 16 Pro.
         Tickets and review: #F4F3F0. Stats: charcoal #111215. Status green #22A06B, bug red #E5484D.
         TestNinja colours (#FF7F22 / #F94E1C, black, white) appear only in the intro clip.
         Display Inter 900 64-100 px, -2.5 to -4.5% tracking; labels Inter 700 28-40 px.
         People: Fluent Emoji 3D stickers (MIT). Riley is "woman technologist" (medium tone) with a 3D thumbs-up badge.
PHONE:   iPhone 16 Pro frame rebuilt as inline SVG from the user's component: 200 x 400 viewBox drawn at 2.25x (450 x 900 px),
         body #303333, black bezel, side buttons, screen rect x 14.08 y 12.81 171.98 x 374.37 rx 24.62 (screen images clipped to it),
         Dynamic Island 54 x 15.8 at y 17.5. Screens are real captures of ~/Developer/grocery-app at 402 x 874 @3x
         (tools/capture-phone.mjs).
SHOTS:   0.00-2.95   hook: Easenook home, "Thursday 4:12 PM", "Winter Sale starts tomorrow". Clean blur-out (no laptop zoom).
         2.95-8.61   checks: PR #482 by a coding agent; diff left with a reading bar; AI review, unit tests, Riley tick on their words;
                     "All checks passed", then "Merged into main". No sound on "every check passes".
         8.61-11.87  Friday (hard cut on the music's drop): checkout with WINTER20 applied; punch-in; discount ringed green,
                     Total $120.00 and Pay ringed red, "Should be $96.00".
         11.87-18.12 grocery: "Same week / A grocery app", PR GRO-311 with three checks; on the phone: Change, pick Home, checkout says
                     Home (green ring), Place order, "Delivering to Work" (red ring), "Should be Home".
         18.15-21.46 tickets: two support inboxes (Easenook, grocery app), newest ticket on top pushing the rest down, seven each,
                     counts climbing to 312 and 187 open. Real complaints about each bug. Blurs in and out.
         21.46-26.93 review: "Code review reads the code." over both approved diffs; "It can't catch what only breaks when you use
                     the app." as both broken screens arrive under them, ringed red.
         26.93-32.67 stats (text only, no GitHub logo): 40%+ of PRs start as a coding agent's first draft (17% in March);
                     3.5M merged a day (1.3 billion this year). "QA has to catch up." Source line: GitHub Octoverse 2026, 28 Oct 2026.
         32.67-38.40 intro, snapcn "Announce Title" remade, on the music's climax: "That's why we built" rushes past on black (0.4 s),
                     lands on orange and tears off left; "TestNinja" assembles on white on the voice's "TestNinja"; macro pan across
                     the line with the logo crossing the other way (0.8 s, on the last bar's downbeat); close: logo + "AI QA for
                     every pull request", built last word first, swept from orange to white. Holds 2 s. The video cuts here.
BANNED:  laptop zoom; sparkle on "every check passes"; Riley's arms-over-head pose; glow; mesh gradients; glass cards; indigo or
         violet; orange before the intro; three cards in a row; titles drifting after landing; click rings; breathing loops.
QA:      2.6 s hook readable; 7.6 s three ticks + "All checks passed"; 11.4 s total ringed red; 16.5 s phone says Home;
         17.9 s "Delivering to Work" ringed; 21.3 s both inboxes full; 25.9 s code vs app; 32.3 s stats + "QA has to catch up.";
         34.2 s "TestNinja"; 37.5 s closing line.
