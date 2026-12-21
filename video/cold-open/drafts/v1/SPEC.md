# Cold open: "Every check passed"

GOAL:    The viewer feels it: every check passed and the bug still shipped, because every check read the code and nobody used the app.
OUTPUT:  HyperFrames, 1920 x 1080, 30 fps
TIME:    47.5 s x 30 = 1425 frames. Narrated: the voice (take A, 45.2 s) is the clock. Music bed under it at ~0.14.
LOOK:    Two worlds.
         Store world: warm paper ground #EFE7DB, the real Easenook site in a plain browser window 1520 wide at (200, 40),
         URL pill only (no traffic lights), shadow 0 30px 80px rgba(40,30,20,.18).
         Dev world: editor ground #14161B filling the frame, code JetBrains Mono 25 px, added lines #1E3A2A / #8BE5AE.
         Ink #1F1B16. Status green #22A06B for checks, bug red #E5484D. No orange (kept for TestNinja later).
         Display: Inter 900, 72-96 px, -2% tracking; labels Inter 700 28-34 px.
         Characters: Fluent Emoji 3D stickers (Microsoft, MIT) 180-230 px, white speech bubbles r22, Inter 700 30 px.
OBJECTS: the real store pages (home, checkout states, confirmation), the real promo code and diff, the real test output,
         a coding-agent editor, a PR card, a checks list, support messages, a counter.
MOTION:  arrivals expo.out 0.5-0.7 s; camera power2.inOut 0.6 s; stickers spring back.out(1.6) on scale only;
         exits 40% shorter. Cursor 60 px, enters from off-screen, its click causes the next frame.
SHOTS:   0.0-4.6   hook: store home "Winter Sale starts tomorrow", Thu 4:12 PM chip, Sam pops in; zoom through his laptop.
         4.6-10.2  build: the agent writes promo.js; PR #482 card lands on "pull request".
         10.2-21.4 checks: the diff left, checks right, each lands on its word (AI review, tests, pipeline, Riley approves);
                   "Every check passed" gathers the ticks into one big check.
         21.4-32.0 launch: Fri 9:00 AM, live banner; checkout, the cursor types WINTER20, Apply; punch-in on the summary;
                   discount -$24.00 lights green, Total $120.00 rings red, Maya frowns.
         32.0-36.6 fallout: support messages stack in, counter to 1,247 orders charged full price, SEV-1, facepalms.
         36.6-47.5 twist: code right / page wrong side by side, cart.js reads amountOff; end title
                   "Every check read the code. Nobody used the app."
BANNED:  dark void with small floating UI; glow; mesh gradients; glass cards; three cards in a row; everything fading up;
         titles drifting after landing; logo docked in a corner; click rings; breathing loops on UI.
QA:      2.5 s Sam + bubble readable; 8.8 s PR card; 17.8 s four green checks; 20.0 s big check; 28.2 s discount row lit;
         30.8 s total ringed red with Maya; 34.0 s counter + messages; 38.5 s code vs page; 45.0 s end title.
