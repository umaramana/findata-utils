# Patterns & Lessons

## Evaluate Before Planning
**Context**: PDF QC feature went through ~10 iterations (pdfplumber, OCR, layout parsing, math formulas) before landing on a simple Excel-only solution (~200 lines).

**Checklist before diving in**:
1. What's the simplest version that solves the actual problem?
2. What assumptions am I making? (e.g., "we need the PDF" was wrong)
3. What are the data/environment constraints? (e.g., redacted PDFs = images, no text)
4. Can the problem be solved with data we already have? (Excel alone had enough signal)
5. Is the user's framing of the solution the only option, or is there a simpler path?

**Apply this**: Spend 5-10 minutes evaluating the approach *before* writing a detailed implementation plan.

## Explain Before Executing
**Context**: During Merrill broker implementation, repeatedly coded solutions before explaining the logic. User had to correct wrong assumptions multiple times after code was already written.

**Rule**: Always explain the approach and reasoning BEFORE writing code. Present options for non-trivial decisions. Once an option is approved, don't silently deviate from it during implementation.

## Session Efficiency Analysis
**What it measures**: % of tokens spent on wasted cycles vs. total tokens in a build session.

**Wasted cycles include**:
- Iterations on wrong assumptions that got thrown away
- Code written before logic was explained → required correction
- Clarification rounds that should have been resolved upfront
- Approaches abandoned mid-build (e.g., PDF QC: pdfplumber → OCR → Excel)

**Session cost (required input, from the user)**: Claude cannot see its own spend, so never estimate tokens or dollars. At the start of the closing analysis, ask the user for the session cost (they read it from `/cost` in Claude Code: the total, plus token counts if shown). Record it as the first line of the log entry: `**Cost: $X.XX**`. If the user does not give one, write "cost not provided; turn-count estimate only" in the entry and do not invent a figure.

**Session duration (required input, tracked by Claude — added 2026-09-23)**: The user is optimizing for quick sessions, so duration is now a first-class part of this metric, not just cost. At the first substantive tool call of a session, run `date` and note the wall-clock start time. At close, run `date` again and record elapsed time as the second line of the log entry: `**Duration: Xh Ym (HH:MM → HH:MM)**`. If the session spans a `/compact` or `/clear`, note that the timer is Claude-side only and resets with a fresh conversation, so a resumed/compacted session should still use its own true first-tool-call timestamp, not the original conversation's.

**Metric**: Efficiency % = (total cost − wasted cost) / total cost × 100, where total cost is the figure the user supplied. Duration is logged alongside it as a separate, equally-visible number (not folded into the %) — a session can be high-efficiency (few wasted tokens) and still slow (long tool calls, large regression suites, waiting on installs), and the user wants both visible so slow-but-efficient sessions get flagged for speed-up too.
(Useful = work that produced kept code, decisions, or valid analysis. Wasted = corrections, thrown-away iterations, wrong assumptions. Wasted cost = the user's total × the share of the session judged wasted; state that share and the resulting dollar figure in the entry.)

**Previous session**: 50% efficiency — considered LOW
**Target**: 90% efficiency (raised from 70–75% on 2026-10-08), and (added 2026-09-23) trending session duration down over time — no fixed target yet, track and discuss at each close
**Morgan Stanley**: Estimated high efficiency (session described as smooth, few corrections) — likely at or above target

**How to run**: At end of a session, (1) ask the user for the session cost, (2) compute elapsed duration from Claude's own tracked start time, (3) scan the conversation for correction turns, thrown-away code, and wrong-assumption rounds, (4) weight each wasted block by its share of the session (long tool output and rewrites weigh more than a one-line reply), (5) apply that share to the user's cost figure and log cost + duration + score in `prompting_guide.md`.

**Standing rule**: Run this analysis + update memory at the END of every significant build session.

## Track Session Duration and Give Proactive Speed Tips
**Context (2026-09-23)**: User is deliberately looking at "quick sessions" as a goal and asked Claude to actively help speed sessions up, not just report on them retrospectively.

**Rule**:
- At the start of a session (first substantive tool call), note the wall-clock time via `date` — this is the session's speed baseline, tracked silently unless relevant.
- At natural mid-session checkpoints (a sub-task finishing, a topic switch, or if a single investigation is clearly running long), briefly check elapsed time and, if there's a concrete, relevant lesson from `patterns.md`/`prompting_guide.md` that would have sped up what just happened (or would speed up what's next), surface it in one or two sentences — not a lecture, a specific actionable tip tied to what's actually happening in the session (e.g. "this is the second time we've hit missing pandas — worth a repo-level note so future sessions skip the venv setup step").
- At session close, report duration alongside cost in the efficiency log (see updated Session Efficiency Analysis above), and if the session ran long, name the single biggest time sink plainly (e.g. "most of the 40 minutes was the regression suite install/run, twice") so it's a candidate for a standing fix, not just a number.
- Don't manufacture tips when nothing concrete applies — silence is better than a generic "consider being more efficient" comment.
- Don't offload things that are Claude's own responsibility onto the user as an instruction they'd need to remember to give. Example (2026-09-23): after a `/compact`, Claude claimed it had "re-read" several docs and suggested the user tell it to skip that next time — but Claude hadn't called Read at all that turn; the files showed up as harness-injected system-reminders, not a choice Claude made. Even where re-reading after compact IS a real choice, the fix is Claude defaulting to trusting the compact summary unless there's a concrete reason to doubt it (about to edit and needs exact current line text; something looks inconsistent) — not asking the user to police it.

## Stop for /compact Between Build Steps (2026-10-09)
**Context**: A $6.53 tagger session ran four build steps in one context; 41% of usage was above 150k context. I ended replies with `/compact` but started the next step in the same turn, so the suggestion never had a chance to land. The user: "you never ensured to compact or clear".

**Rule**: When a build step's tests pass, end the turn with `/compact` (or `/clear` on a task switch) and do not begin the next step until the user has had the chance to run it. If the user asks for the next step straight away, say once that the context is large and ask them to compact first.

## Matching Belongs in the Lookup, Not a Parallel Rules File (2026-10-09)
**Context**: To make a client's hand-typed manual lookup ("Orkin", "Duke Power") match full bank vendor strings, I generated a per-client keyword-rules file. The user rejected it; the fix was a contained-name match inside the existing lookup (`_lookup_matcher`).

**Rule**: When data won't match because of how matching works, change the matcher where the data already lives. Don't add a second store that duplicates it.

## Use Existing Tools Before Writing Ad-Hoc Scripts
**Context**: During JP Morgan session, wrote ad-hoc shell scripts to analyze column shifts and optional zone behavior when `broker_profiler.py` already existed and could have been enhanced.

**Rule**: Before writing throwaway analysis code, check if an existing tool (broker_profiler, test_regression, etc.) can be extended. Reusable > disposable. User caught this: "why haven't you been using the broker profiler for all your data analysis?"

## Analyze Enough Sample Rows Before Coding Text Logic
**Context**: JP Morgan description concatenation required 3 fix rounds because initial logic was based on too few sample rows. Patterns: option TX + description-only row, company name TX row appending to previous option TX, multi-column company names.

**Rule**: For any text parsing/concatenation logic, analyze 20+ sample rows covering all detected patterns BEFORE writing the first line of code. Use broker_profiler's row classification to enumerate patterns.

## Verify Data Assumptions
**Context**: Assumed Sheet4 had 10 columns based on pandas output, but user confirmed it had 9. Built wrong solutions on wrong assumptions.

**Rule**: When debugging data issues, verify actual data structure (open the file, check with openpyxl, etc.) rather than trusting derived values. Ask the user to confirm when uncertain — they know their data better.

## Redaction Output Is Not Safe Until Checked
**Context**: On the first real client folder, a short form of a client name survived in 7 of 10 output filenames and reached Claude's context through the user's paste — after Claude had called the CLI status lines safe.

**Rule**: Never label redaction or CLI output "safe to paste" until it has been checked. Treat printed filenames as sensitive. Make tool output masked by default (no filenames, no amounts) so pasting it is safe by construction.

## Parsers: Probe the Real Layout Before Trusting a Synthetic One
**Context**: `drake.py` was built against a synthetic 1040. The first real return needed four fixes: a rotated "FORM" heading (page 1 skipped), TY2025 line renumbering, empty boxes with no dot leaders, and rows split by font differences. One of them was an unverified assumption that TY2024 line ids applied to 2025.

**Rule**: For a new document type, get a masked structural probe (row shapes, token classes, geometry offsets) from a real file before finalizing the parser. Verify line ids per tax year. Ship an arithmetic self-check with the parser so a misread is flagged rather than trusted.

## Quote Counts From Tool Output
**Context**: Wrote "47/47 lines (31 value)" into three places while the CLI had printed 32 value + 16 blank = 48.

**Rule**: Copy figures from the tool output. Never recall them.

## Read the User's Docs at Session Start
**Context**: The user's session rules live in `docs/MEMORY.md`, `patterns.md` and `prompting_guide.md`. At session close Claude invented a generic checklist instead of reading them.

**Rule**: At session start read `docs/MEMORY.md` and `docs/imp_primer.md` (the IMP method; a snapshot the user replaces when it is final; from 2026-10-22). At session end follow its end-of-session rule: efficiency analysis, memory update, sync `docs/`, commit and push.

## Scope: Ask Before Building
**Context**: Built `checks.py` (plausibility checks on the return alone) unasked; the user objected and it was removed.

**Rule**: On a spec [FILL] gap, ask. Don't add checks the user didn't request, and reuse the existing redactor rather than reworking it.

## Verify Independently of the Tool's Own Status
**Context**: The redactor reported 11/11 OK, but `verify()` re-checks with the same patterns, so it cannot see what the patterns miss. A looser independent scan of the output found employer EINs printed without dashes on two W-2s.

**Rule**: Before trusting an OK, run one check that does not share the tool's assumptions (a looser shape scan, a different reader). Report what each check can and cannot see. Don't tell the user a category is covered until the exact forms are (dashed vs undashed).

## OCR Is Not Repeatable
**Context**: A phone-photo W-2 passed detection, then failed verify: a second OCR read found EIN/9-digit strings the first read missed.

**Rule**: Never assume detection and verification see the same text. Re-pass from the output's own OCR a bounded number of times, and stay FAIL when it does not converge. Keep FAIL/REVIEW outputs out of any folder a later tool reads.

**Update (2026-09-22)**: built the re-pass rule above (`confirm_passes`: after verify() first comes back clean, one more independent OCR re-read must also come back clean). Confirmed it fixes the exact scenario it targets (a same-run double-miss). It did **not** fix a second, real occurrence on the same document: OCR consistently failed to read one specific spot on *every* pass, including both confirmation reads — not intermittent variance, a deterministic miss. More re-reads do not help a deterministic failure; that needs either better input to OCR (preprocess the photo — contrast/deskew) or a heuristic that forces manual review instead of trusting any read (e.g. very low per-word confidence near a "SSN"/"social security" label). Neither built. **Conclusion: an OCR'd page's `OK` cannot be trusted by itself, full stop — always requires a human visual check**, no matter how many automated re-reads back it up.

## Scan Staged Changes for PII Before Committing
**Context**: Real client names had been written into the spec and a `--help` example by earlier sessions; nothing flagged them until a grep just before the first commit of `review/`.

**Rule**: Before every commit in `review/`, `git add` explicit filenames (never the directory: it holds client folders) and grep the staged diff for known client names, emails, SSN-shaped strings and key-shaped strings. Replace names with placeholders before committing.

**Update (2026-09-22) — same mistake, different surface**: gave the user a `diag_redact.py --file ... --names "..."` command as a usage example. The user copy-pasted the whole line back into chat, including a real name, when something went wrong with it — the tool's own output was masked and safe, but the *invocation* the user was told to run was not. **Rule, generalized**: any CLI usage example that shows a name/SSN/PII value as a flag will eventually get pasted back verbatim when the user hits trouble running it. Lead every such example with an interactive/`--prompt` form instead (built into both `redact.py` and `diag_redact.py`) — never show `--names "..."` as the example, even for a tool whose *output* is provably safe.

## Build a Synthetic Repro Before Presenting a Root Cause
**Context**: Fidelity "Principal" rows bug (2026-09-23). Given only a terse bug report ("Action=Principal rows get skipped, description goes wrong"), Claude read the code and presented a confident root-cause theory (`_is_description_row` misfiring on blank cells) without running anything. The user pushed back twice — once to make Claude fully read the codebase and test data first, once to explicitly say "you can very well create synthetic data and test it." Only after building a synthetic fixture and tracing the actual pipeline did the real bug surface (`_handle_merged_cells`'s substring match on "INC", false-matching "Principal" and "income") — a completely different mechanism than the first theory.

**Rule**: When diagnosing a parsing/classification bug from a terse report and no sample data is available, build a synthetic fixture reproducing the reported shape and run the actual code against it BEFORE presenting a root-cause theory — don't reason from reading the code alone, even when the logic looks clear. A theory built by reading code is a hypothesis, not a diagnosis; only a reproduction confirms it. This project's WSL environment has no pandas/openpyxl by default — `python3 -m venv` + pip install a throwaway env, it's cheap and network access works.

**Also**: after implementing a fix, run the FULL regression suite (not just the directly-relevant broker) before declaring done — this session's fix, checked only against Fidelity at first, would have shipped a second bug (a footnote paragraph misread as a transaction row) that only the full 12-test suite caught, because two independent false positives in the old code had been silently canceling each other out.

## Act on /cost's Own Efficiency Signals
**Context**: The 2026-09-23 Fidelity session's `/cost` output (pasted by the user) explicitly said "56% of your usage was at >150k context... `/compact` mid-task, `/clear` when switching to new tasks." Claude read it, used the dollar figure for the efficiency score, and said nothing about the context-size warning at all — not when it first appeared, and not at any of the session's own later task-boundary points (bug fixed -> unrelated question -> session wrap -> this meta-discussion), any one of which was a natural moment to suggest it.

**Rule**: `/cost` output can carry more than the dollar total — read the whole thing, including any usage/context warnings, not just the number needed for the efficiency score. Claude cannot run `/compact` or `/clear` itself (they're user-run slash commands), but should proactively suggest them: (1) immediately when `/cost` output flags high-context usage, and (2) at any clean task-boundary within a session (a distinct sub-task finishing, a topic switch) even before the user asks for `/cost`.

## Long-Running Tools Need Progress Output
**Context**: `review/redact.py --ocr` printed nothing for ~14 minutes because it reports after the last file; the user could not tell working from stuck.

**Rule**: A tool that runs for minutes prints one line per file as it finishes (masked). Say the expected duration when handing over the command.

## Real Samples Teach the Class, Not the Instance
**Context**: Redactor address fixes (24 Sep 2026) were driven by a masked probe of one client's two returns. The user warned that these files are samples to learn from, and the fixes must hold for any future occurrence rather than fit this client.

**Rule**: When a real file exposes a miss, name the general class it belongs to (e.g. "the value sits on the line after its label", "an India address ends in state/India + PIN"), fix the class, and test it with variations the sample did NOT show: other word counts, casing, punctuation, line breaks, an empty field. Never pick a limit, word list or stop-list just to fit what the sample showed without saying so; state which parts of a fix are general and which come from the sample. A test page that copies the sample only proves that sample.

## Redaction Can Create New Matches
**Context (2026-09-24)**: The Drake 2024 return FAILed on 3 "addresses" that were not addresses. Blacking out one false positive (a field label under an address label) moved the next label up into its place for `verify()`; removing a 9-digit number left a checkbox "X" next to a state code + ZIP. Diagnosing took two user runs because `diag_redact.py` showed a different text view than `verify()` reads.

**Rule**: A diagnostic must show exactly the view the failing check uses (same extraction, rule name, masked context), and write to a file. A multi-line or adjacency rule needs look-alike tests with the neighbouring text removed, not just present.

## Outside Reviews Must Report Shapes, Not Values
**Context (2026-09-24)**: The user pasted an outside Claude review of redacted returns; its findings table quoted the real leaked values (partial PAN, phone, ZIP, PIN, PTIN), which put them into this session.

**Rule**: When the user sends redacted output for an outside review, give them a reviewer prompt that reports item / page / masked shape (letters A, digits 9) and never the value. Never copy leaked values into the repo, memory or a compact summary - log them as shapes.

## Tightening a Heuristic Can Break What Already Passed
**Context (2026-09-25)**: The harvest reader's "a value line must start under its label" rule removed stray wording beside the ZIP box, but it also dropped the State value, which starts just past the end of the short label "State". This was found only on the user's next real run.

**Rule**: Every real-layout quirk seen in a masked view becomes a synthetic test (value offset, neighbouring wording, empty box, glyph characters) before the fix is trusted. A new filter is checked against all of those tests, not only the one field it was written for, before the user is asked for another real run.

## Read Form Values by Position When the Text Stream Separates Them
**Context (2026-09-25)**: In a Drake print-to-PDF, the typed values are a layer separate from the printed form, so in text order a value is nowhere near its label. Label-then-value regexes missed them.

**Rule**: For filled forms, locate the printed label and read the words inside its box: up to the next known label on the row, and down to the next row of labels anywhere on the page. Take the first line only, cut at a wide gap. Don't hard-code coordinates, and test shifted, rescaled and spaced-out layouts.


## Fuzzy Matching: Score the Whole Query, and Keep Synthetic Noise Recoverable
**Context (2026-10-06)**: Check payee matching was compared on letter runs from both sides. The OCR fragment "KAL" (from "KAL MB") scored the look-alike vendor KLAX at 0.57, and the margin over the runner-up fell to 0.095, so a correct match got flagged. The random-variation test missed this; the fixed list of real-shaped misreads caught it. Separately, the generator made "RUCNE" (3 edits to the 4-letter "ACME"), which no matcher can recover, and that counted as a false failure.

**Rule**: With a margin-based matcher, split only the candidate side (vendor token runs), never the query. Test with two sets: a fixed list of real-shaped hard cases and random variations, with edits capped at about 1 per 3 letters. Lock thresholds on 0 wrong matches and 0 non-entities matched, then assert that in a test.

## Plain-Language Status Summaries (2026-10-07)
When summarising project status for the user after a gap, define every item in one plain sentence. Do not use parking-lot labels ("Parked", "Open"), step names ("Stage 1 to 4 SOP") or tool names without saying what they do. The user asked three clarifying questions in a row on 7 Oct because the first summary used them undefined.

## Change One Thing per OCR Experiment, and Keep the Test Small (2026-10-07)
**Context**: To fix 3 misread payees, I proposed a scoring script, then a truth file, then an in-app accuracy mode; the user said "we are making this bigger than it should be". The OCR change itself bundled 300 DPI with a cropped, enlarged payee re-read; more payees came out wrong, so both were rolled back, and we never learned which one hurt.

**Rule**: For OCR tuning, change one variable per run and let the user judge the result by eye on the same page. Propose measurement tooling only when the by-eye results are mixed. Don't loosen fuzzy-match thresholds to absorb OCR errors; that is overfitting.

## "Redacted" Means Verified, Not Declared (2026-10-07)
**Context**: The user said the Regions sample PDFs were redacted. I extracted their text and read it; a business name, address, full account number and cardholder name were still in the text layer, while the transaction pages had no text at all. The leak reached my context before I knew.

**Rule**: Before reading any file described as redacted, run a masked probe first (character counts per page, image vs text per page, token-shape checks) and read content only after it passes. A visual black box does not remove the text underneath. Bank statements also carry payee and Zelle names that a names-based redactor never removes.

## Ask for Screenshots Before Building a Probe
**Context (2026-10-08)**: To learn the Regions statement layout I extended `probe_labels.py` with `--lines`, ran it, and was then denied reading its (masked) output; the user had layout screenshots in the same folder all along and said the probe was unnecessary.

**Rule**: For a new document format, first ask "is there a screenshot or a column description?" (and list the sample folder by extension: image files are layouts). Build a masked probe only if neither exists. A masked output file can still be blocked by the auto-mode classifier, so have the user paste it instead of planning to read it.

## Dump the Real Text Layer Before Theorizing (2026-10-09)
**Context**: Regions "0 rows" on a text PDF. A user paste rendered as one long line and I built a "flattened text" theory and a fix; the user corrected me, the fix was reverted. A repr dump of the first 40 lines per page (one script run) showed the real shape: every field on its own line. The fix then took one function.

**Rule**: For a parser that returns 0 rows, get a repr line dump of what the parser actually receives (script writes to a file) before any theory. A pasted block is not evidence of line structure. Reconcile-to-printed-total gaps (like a $5 fee) are found fastest from the same dump.

## Same Layout Problem Repeats Across Sibling Parsers (2026-10-08)
**Context**: The one-field-per-line text layer that broke Regions checking also gave the credit card parser 0 rows; the card then needed three more real-layout fixes (a "Company Summary" table, payment rows with a short reference, a `CR` marker in its own column/line). The 0-row Excel build also crashed with `KeyError: 'Month'`.

**Rule**: When a layout fix lands in one bank parser, check its sibling parsers (card, savings) for the same shape. Never let an empty result reach the Excel build: guard on 0 rows. Validate summary tables with an arithmetic identity, not label wording. Credit-like markers (CR) can sit on their own line: join them to the row before signing the amount. Print per-file check rows even when nothing was found, so a missing file is visible.

## Say "Proposed" vs "Built" Explicitly (2026-10-15)
**Context**: In the tagger session I described multi-file upload in a table as if Step 2 already did it, and gave two versions of where an unpaired contra ends up. The user had to correct me twice before anything was built.

**Rule**: Mark every capability in a reply as **built** or **proposed**. When explaining where a row goes, trace one row through the code and state a single answer. Stop at the scope the user sets: flag mismatches, don't investigate their causes.

## Loose Matches Are Hints, Not Trusted Output (2026-10-15)
**Context**: In the tagger I let space-free and cut-short vendor names match the lookup. Lookup tags skip review, so the user called it overfitting (two spellings of one vendor carried different tags) and it was demoted.

**Rule**: A match that writes output nobody reviews stays strict. Fuzzy or loose matches go to the reviewer (Claude or the preparer) as hints, and a disagreement between matches is flagged, never resolved silently. Ask "trusted or hint?" before building any new matcher.

## Check the Header After the User Sorts a CSV in Excel (2026-10-16)
**Context**: The user sorted `docs/wave_mapping.csv` in Excel without "My data has headers"; `wave_category,direction,tag` ended up as the last row, so pandas would read the first data row as column names.

**Rule**: After the user edits a data CSV in Excel, run `head -1` before using or committing it. Fix nothing in a file they may still have open; tell them the exact row to move.

## Tests Defined After the Registry Never Run (2026-10-19)
**Context**: `test_tagger.py` builds `_TESTS` from `globals()` and ends with `if __name__ == '__main__': main()`. Two tests added on 16 Oct sat below both, so they were never collected; "72/72" was really 70.

**Rule**: In a hand-rolled test runner, add new tests above the registry. After adding tests, compare the printed count with `grep -c "^def test_"`.

## Explain for the Listener, Not the Coder (2026-10-19)
**Context**: The user asked for the tagger logic to take to their boss. My summary and first sketchnote used shorthand ("contained name", "near-miss disagrees → flag", regex groups); the user said "you should avoid being cryptic" and everything was rewritten.

**Rule**: For an explainer someone else will read, write each point as 1-3 plain sentences: what happens, why, with one concrete example. Name things by what the reader sees (the lookup = "the client's history"). Tables and keywords only support the sentences.

## Size a Big Run and Ask Before Setting It Up (2026-10-22)
**Context**: I set up mutmut and proposed a full kill matrix (1-2 hours of runs). The user asked why it should take that long and dropped it: cover the current code with sensible scenarios, not every mutant. I then misread their "lets not boil the ocean" as "leave untested code alone"; they meant the opposite.
**Rule**: Before any long run or broad setup, state in one line how long it takes and what it buys, and ask. When the user narrows scope, restate the new scope in one plain sentence and get a yes before acting on it.

## Check the Process List Before Diagnosing an "Exit" (2026-12-01)
**Context**: The user started the harness in the background and saw `[2] 2717` then `[1] Exit 2`. I spent about two hours on theories and side-runs; the `[1]` line was bash reporting an earlier failed job, and job `[2]` had been running the whole time. One `ps` showed it. Meanwhile the user started a second copy.
**Rule**: When the user reports a run "exited" or "isn't running", first run `ps -eo pid,etime,args | grep <script>` and say what it shows. With every long-running command, also give the check command ("STILL RUNNING / DONE") and where the output file will land.

## Save the Whole Item List, Not Just the Current Item (2026-12-19)
**Context**: The user worked through a numbered check-4 list ("item 2a", "item 2b") across sessions. Only the current item ever reached memory, so after a break nobody could say what came next.
**Rule**: When the user gives a numbered list of work items in chat, write the full list to auto-memory (and docs/MEMORY.md) in the same turn, and tick items off at each commit.
