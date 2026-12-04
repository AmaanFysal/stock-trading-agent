---
name: brain-report
description: >-
  Full research report: runs the brain (scan, news, entry, exit plan, time machine, SEC earnings, Congress trades), then Claude reads
  the news and the articles behind it, checks them against the time machine's numbers, writes
  analysis.json, and rebuilds the PDF with a "News check" section. Use when the user says "run a report",
  "brain report", "run the brain with the news check", "full report", or "check the news against the brain".
  Arguments pass through to `brain run` (e.g. --tickers BE,TSLA or --symbols BE,TSLA,NVDA). Pass
  `latest` or a runs/<stamp> folder to add the news check to an existing run without running the brain again.
---

# brain-report

The brain does the numbers: scan hits, a plan, 10,000 replays and the real history of the
setup. All of that comes from the last 60 days of price bars. News is what those bars cannot see:
earnings last night, an offering, a downgrade, a sector selloff. This skill is the step where
Claude reads the news and says, per ticker, whether it agrees with the simulation, conflicts with
it, or changes what the simulation can say.

Work from the folder this repo was cloned into (the one with `pyproject.toml` and `src/brain`).

## Steps

0. **If a run stops on a missing skill, `pdftotext` or the SEC User-Agent**, run
   `uv run brain setup`: it names what is missing and the fix (the README's Install section has
   the steps). Missing optional items only skip their sections.

1. **Run the brain**, unless the arguments name an existing run (`latest` or `runs/<stamp>`):
   ```bash
   uv run brain run --no-open $ARGUMENTS
   ```
   A full-universe scan takes about 5 minutes: run it in the background and wait for it. Note the
   `runs/<stamp>` folder it prints.

2. **Read the run's facts**:
   ```bash
   uv run brain context runs/<stamp>
   ```
   Per ticker you get the scan hit, the plan, the time machine's odds, verdict and history, today's
   move, `actual_so_far`, `key_numbers` from the daily bars, `sec` (the last five reported quarters
   from SEC EDGAR with links to the latest 10-Q/10-K and earnings 8-K), and every headline and SEC
   filing from the last 24 hours, each with a link. `congress_trades` lists every House member trade
   in the ticker disclosed in PTRs filed over the last 180 days (trader-pelosi), with the PDF link.

   A daily-mode run (outside the ORB window, including after the entry cutoff) still gives a ticker
   whose opening-range breakout fired today the plan, the time machine and `actual_so_far`: it is a
   replay of today.

3. **Read the stories that matter**, for each ticker:
   - Every SEC filing (`kind: filing`), especially those marked `important`.
   - The `sec` block: read the quarters (revenue growth, margins, net income, EPS) and open the
     earnings 8-K press release (`filings.earnings_8k.exhibit`) when the latest quarter matters to
     today: results in the last few weeks, guidance named in a story, or a story that cites the
     numbers. Report the filed figures, not a headline's version of them. Also open the EDGAR 8-K
     list (`https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK=<cik>&type=8-K&count=10`)
     and say whether anything was filed since the latest earnings 8-K.
   - `congress_trades`: report each disclosed trade as filed (member, owner, buy or sell, shares or
     options with strike and expiry, trade date, filing date, amount range) in `summary` or the
     flags and counterpoints. These are background, not today's news: a trade is weeks or months
     old by the time it is filed, so it never decides `vs_simulation` or a `news_effect` direction.
     Note `unread_filings` when it is not zero: those scanned filings may hold trades not listed.
   - Anything tagged earnings, guidance, analyst, legal, regulatory, halt or offering.
   - Anything that explains today's move. A move of 3% or more with no headline is worth saying.

   Open the 2 to 4 most relevant articles with WebFetch, plus the filings. Fetch in parallel when you
   can. Never summarise a story you could not read: list it as a headline only (`read: false`). If a
   site blocks you, move on.

4. **Check what already happened.** When the run started after the entry, `actual_so_far` reads
   today's bars after it: `stop`, `target` or `both` means the trade the odds describe is already
   settled, so state that outcome plainly and do not describe the price as still above or below a
   level. `open` means only the bars since the entry are known; the odds still start at the entry.

   **Check how much the simulation can say, before reading it against the news.** Each ticker's
   `time_machine.how_much_to_trust_it` lists the limits. Two matter most:
   - The verdict compares the target's share with a no-edge run of the same plan. Runs made before
     that change judged against 1 in 1+R, which leans toward the stop when few replays reach a side;
     `how_much_to_trust_it` says so for those. Then use `avg_R_all_replays` for direction.
   - "Too few replays reached the target or the stop" means the simulation has no lean to compare.
   - A history average R within noise of zero means the rule's past shows no edge either way.

   **Then compare the news with the simulation.** The time machine assumes today behaves like the
   last 57 or so sessions. Ask what the news changes:
   - **`conflicts`**: the news points the other way from the verdict, or makes the stop or target far
     more or less likely than the pool suggests. Example: an analyst upgrade and a sector rally
     against "leans toward the stop".
   - **`not_comparable`**: the news means today is unlike the pool, so the odds say less than they
     appear to. Examples: earnings last night or tonight, a halt, an offering priced this morning,
     or a gap far outside the 90% range.
   - **`aligned`**: the news fits what the simulation shows. Example: a sector-wide selloff and
     "leans toward the stop", on an untilted verdict.
   - **`unclear`**: the news points both ways (a downgrade and a sector rally), or the stories that
     would decide it could not be read.
   - **`no_news`**: nothing in the last 24 hours touches the stock.
   - **`no_simulation`**: the ticker has no `time_machine` block (no breakout fired today, the
     entry never triggered, or a stage failed), so there are no odds to compare. A daily-mode ticker
     that has a `time_machine` block gets a normal label. Still write the summary, driver, flags,
     counterpoints and catalysts; leave `news_effect` empty.

   Guard against confirming the verdict:
   - `aligned` and `conflicts` need at least one source you read. Headlines alone are `unclear`.
   - Before choosing `aligned`, write down the strongest item that points the other way (an upgrade,
     a beat, a peer rally). If it carries real weight, the label is `unclear`.
   - A price move that happened before the entry is already in the bars the plan was built on. It
     is not fresh evidence for the verdict.
   - A move far outside the pool (a 40% run in a week, the day after earnings) is `not_comparable`,
     even when the direction matches.

   Check timing against the plan. Mark a catalyst `inside_trade: true` when it lands between the
   entry time and the plan's `flat_by`, such as an earnings call this afternoon or a Fed speaker at 2 PM.

   **Then go number by number.** For each of `target_first`, `stop_first`, `neither` and `avg_R`,
   say which way the news points against what the time machine shows:
   - `higher` or `lower`: a story you read gives a concrete reason this session should differ from
     the pool on that number, such as selling across the sector that continues into the afternoon,
     an event inside the trade window, or a halt. Name the source in `source` (a URL listed in
     `sources` with `read: true`); without one the report marks it "no source read".
   - `no_effect`: you looked and the news does not touch it.
   - `cant_tell`: the news points both ways, or the decisive story could not be read.

   Rules for this table:
   - A direction, never a number. Do not write "about 60%" or "+0.3R": there is no data to compute it.
   - Target first, stop first and neither add up to 100%, so they cannot all move the same way.
     If the stop is more likely, say what gives (target or neither).
   - Average R follows the outcome shares. Do not set it against them without saying why.
   - The same guards as above apply: a move that happened before the entry is already in the plan,
     and each `why` names the strongest point against its own direction.
   - If `actual_so_far` is `stop`, `target` or `both`, still fill the table: the report notes that
     it describes the replay, not what is still to come.

5. **Write `runs/<stamp>/analysis.json`** in exactly this shape:
   ```json
   {
     "written_by": "Claude (brain-report skill)",
     "written_at": "2026-12-04 13:40 ET",
     "overview": "2-3 sentences across all tickers: the common driver today, anything unusual.",
     "tickers": {
       "BE": {
         "summary": "2-4 factual sentences: what happened, with numbers from the sources.",
         "driver": "One line: what is moving the stock today, or 'no news found'.",
         "vs_simulation": "aligned | conflicts | not_comparable | unclear | no_news | no_simulation",
         "vs_simulation_why": "1-2 sentences tying the news to the verdict and odds.",
         "catalysts": [
           {"type": "earnings|guidance|offering|analyst|deal|legal|regulatory|people|halt|macro|sector|product|other",
            "what": "Q4 results", "when": "2027-02 (no date given)", "inside_trade": false,
            "source": "https://..."}
         ],
         "risk_flags": ["short interest 8% of float", "up 47% in a week before today"],
         "counterpoints": ["Zacks upgrade to Strong Buy (headline, not read)"],
         "sources": [{"title": "...", "url": "https://...", "read": true}],
         "news_effect": [
           {"number": "target_first | stop_first | neither | avg_R",
            "effect": "higher | lower | no_effect | cant_tell",
            "why": "1-2 sentences: the reason from the source, and the strongest point against it.",
            "source": "https://... (one of the read sources)"}
         ]
       }
     }
   }
   ```
   Cover every ticker in the run. Keep `vs_simulation` to one of the six values. Give
   `news_effect` one row for each of the four numbers on every ticker with a time machine. `risk_flags` and
   `counterpoints` together should show what points each way; leave either empty only when nothing
   was found, not to make the story cleaner.

6. **Rebuild and open the PDF**:
   ```bash
   uv run brain report runs/<stamp>
   ```
   If the note on page 1 says fields were dropped, fix analysis.json and rebuild.

7. **Tell the user**, briefly: the run folder, then per ticker the verdict and the news check in one
   line each. Lead with any `conflicts` or `not_comparable`.

## Rules

- **Facts only.** Report what was published, with the source and its numbers. Never say a stock
  will go up or down, and never say buy, sell or take the trade. The news check says how the news
  relates to the simulation, not what to do.
- **Never invent or embellish** a story, a quote, a number or a date. If a date is unknown, say so.
- **Both sides.** Report what cuts against the verdict as plainly as what supports it. Do not
  label a ticker from a headline you could not read.
- **Filings beat headlines.** When an 8-K and a headline disagree, the 8-K is what the company told the SEC.
- **Never change the brain's numbers.** Do not edit timemachine.json, plan.json or any other file
  the skills wrote. Only write analysis.json.
- **Congress trades are disclosures, not signals.** Never say or imply a member had inside
  information, or that following their trades pays. Amounts are ranges, never one figure.
- Research only. Nothing here sizes, risk-checks or places an order.
