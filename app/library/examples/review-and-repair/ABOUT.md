# Two reviews, you choose, one repair
**Take it when** something exists and may have mistakes: code, a document, a configuration.

What it shows: two readers at the same time with different questions; the user decides between finding and repairing; the writer remembers its list when it repairs (card `writer`, same session); the last look is done by somebody new (card `reviewer`).

**Change:** what each reader looks at (no overlap, together everything; here: the money and the rest of `project/invoice.py`), the files, the test command. No tests there? Take the step `tests` out and let `check` follow `fix`.

In a real run of 21 Dec 2026 (Sol 6.2 low in the user's place, Claude opus low as writer and reviewers) 5 agent sessions ended right in 1 min 46 s: the readers found ten mistakes in `invoice.py` (among them the VAT rounded to whole units and no due date for December), the user chose the five worst, the tests passed, and the fresh reader said PASS at the first look.
