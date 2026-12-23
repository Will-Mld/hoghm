# How Hoghm makes its own next version
Two loops. The outer one is a small program without agents that lives apart from the versions and survives a bad one. The inner one is a Hoghm plan like any other, with agents, in the panel of an IDE.
```
OUTER LOOP: HOME/keeper, no agents, survives crashes; a release never replaces it
│
├─► starts the INNER WORKFLOW (this plan, in IDEA, with the version that counts)
│     BEGIN: own branch, version number
│     HOW DID IT GO? (Terra) ◄─talk─► WHERE IS IT WEAK? (Sol 6.2)
│     LIST of at most 7 points (Sol 6.2)
│     ⏸ YOU CHOOSE
│     CHANGE (Sol 6.2)
│     RISK (Sol 6.2) ◄─talk─► DOCUMENTATION AND MARKETPLACE PAGE (Sol 6.2)
│  ┌► NOTHING PRIVATE? THEN COMMIT, on the round's branch
│  │   └► BUILD ─► MARKETPLACE: page, links, JetBrains' verifier
│  │        └────► IDEA TEST ─► ALL TESTS here ∥ the other system ─► REAL CODEX
│  │                                  └► ALL GREEN FOR THIS ZIP?
│  └─ REPAIR (Sol 6.2) ◄─ no, at most 3 times ── FINAL REVIEW (Opus 5.5)
│     TRIAL: a small real job in its own home
│     KIT: everything for the Marketplace in one folder, nothing is uploaded
│     EVIDENCE ─► ⏸ YOUR OK ─► OFFER
│     beside all of it: SUPERVISOR (Opus 5.5, no step)
│
├─► checks the offer itself ─► puts it in, ON TRIAL ─► HEALTHY? ── no, or silence ─► the version before counts again
│                                                       └─ yes ─► it counts, and the round's branch becomes part of main
└─► LOOKS BACK (docs/rounds) ─► next round
```
- `short.json` the plan; `release.py` one command for each step; `inner.py` what the outer loop starts; `talk.py` the test with the real Codex; `trial.json` the small real job.
- What differs from PC to PC stands in `.release/place.json` (not in Git; pattern: `place.example.json`); the outer loop in `HOME/keeper/loops/NAME/loop.json` (pattern: `loop.example.json`; `protected` names who judges the work, `mayAdd` what may be new there).
- **The pages in `docs`** (open points, rounds, releases, what a version must be able to do) are working notes. `.gitignore` keeps them out of Git, so they stay in the folder where the rounds run. Without that line they are saved in Git.
- **Work that is made already**, too big for one step 'change': `release.py check-plan FILE` writes the same plan without its first half. It begins at the documentation and the commit. `round.json` then names the `version`, `"check": true` (so that `inner.py` starts this plan) and, under `judges`, the commit from which on the tests are not changed any more. When there is a list `docs/ACCEPTANCE-VERSION.md`, the step 'accept' goes through it line by line; what nothing shows is red.
- The supervisor needs a card in your own Library, `agents/supervisor.json` with `"listens": true`. Without one, take the line `"supervisor"` out of `short.json`.
- **No agent runs a test or decides whether one has passed.** The tests, `idea-plugin-tests` and this folder can't be changed by the work, only new `tests/test_NAME.py` are allowed: the commit refuses anything else. Should the work have changed that check itself, the outer loop still sees it: it compares `protected` by itself, with the program that was there before.
- What can't be tested on a machine ends with the word "untested", never green.
- Start: `python HOME/keeper/keeper.py loop start NAME`; `loop where NAME` says where it is and for what it waits; `loop stop NAME`.

## Nothing private goes into Git
- `private.py` looks before every commit of this plan, at the files and at the message: keys, tokens, passwords, addresses, folders of a user, ids of chats, and the user's own words. It names the place and the kind, never the value. When it can't check, nothing is committed.
- For commits by hand the same check is a hook, switched on once in each copy: `git config core.hooksPath tools/release/hooks`.
- The user's own words stand in `.release/private-words.txt`, one regular expression in each line. It never goes into Git.
- `private-ok.txt` names what may stay although it looks private. The agents can't change it.
- The Library that comes with Hoghm is in `app/library/`. The user's own one (in the Hoghm home or in a project's `.hoghm`) never goes into Git.

## The official source
`main` holds only versions that have passed everything. Nobody commits there directly. A round works on its branch; when its version counts, `main` moves on and gets the tag `hoghm-VERSION`. When the loop runs on another machine, it leaves `.release/main.bundle` there; in the official copy: `git fetch main.bundle main --tags`, `git merge --ff-only FETCH_HEAD`, then `python tools/release/private.py --all`.

**This plan never pushes.** It commits here and moves `main` here. A push to GitHub is made by hand, when the user says so: after `private.py --all`, `git push https://github.com/Will-Mld/hoghm.git main`.

## For the Marketplace
The plan prepares; it never uploads. `marketplace.py` checks the page against JetBrains' approval guidelines and runs their Plugin Verifier against every IDEA that `place.json` names. The folder `.release/dist/marketplace` then holds the ZIP (not signed), the texts, the tags, the notices, the verifier's report, and `READ-FIRST.md` with what only the user can do: the licence, signing, the links, the upload.
