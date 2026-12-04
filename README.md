# stock-trading-agent

One command chains the [day-trader skills](https://github.com/Jakeschincariol/day-trader-skill)
for Claude Code into a research pipeline and writes a PDF report with charts. A Claude Code skill
then reads the news and SEC filings behind each pick and checks them against the simulation's
numbers.

It does research only: nothing is sized, risk-checked or placed, and nothing in it is financial advice.

Built on [Jakeschincariol/day-trader-skill](https://github.com/Jakeschincariol/day-trader-skill)
(MIT). The skills are not copied here: the brain runs them from `~/.claude/skills`.

## Install

Paste this into Claude Code:

```
https://github.com/AmaanFysal/stock-trading-agent

set this up
```

Claude follows the setup steps below. The only thing it asks you for is a name and email for the
SEC, which requires one from every client.

### Setup steps (for Claude, or by hand)

1. **uv**: if `uv --version` fails, install it: `curl -LsSf https://astral.sh/uv/install.sh | sh`
   (or `brew install uv`).
2. **The day-trader skills**, if `~/.claude/skills/trader-scanner` does not exist:
   ```bash
   git clone https://github.com/Jakeschincariol/day-trader-skill.git /tmp/day-trader-skill
   mkdir -p ~/.claude/skills && cp -r /tmp/day-trader-skill/trader-* ~/.claude/skills/
   ```
   Installed as a plugin (`/plugin install day-trader-skill@day-trader-skill`) also works: the
   brain finds the skills in the plugin folder.
3. **This repo**:
   ```bash
   git clone https://github.com/AmaanFysal/stock-trading-agent.git
   cd stock-trading-agent && uv sync
   ```
4. **pdftotext**, for Congress trades: `brew install poppler` (macOS) or
   `sudo apt install poppler-utils` (Linux). Optional: without it that section is skipped.
5. **SEC User-Agent**, for SEC filings and reported numbers. Ask the user for their name and email,
   then: `uv run brain setup --sec-user-agent "Their Name their@email.com"`. Optional: without it
   those sections are skipped. It is saved in `trader/config.json`, which git ignores.
6. **Check**: `uv run brain setup` prints OK, MISSING or OPTIONAL per item with the fix, and
   "Ready." when a run can start.
7. **Use it**: open Claude Code in the `stock-trading-agent` folder (the `/brain-report` skill
   lives in the project) and run `/brain-report BE`, or `uv run brain run BE` for the PDF without
   the news check.

## Run

```bash
uv run brain run BE TSLA                          # research these tickers only (fast)
uv run brain run                                  # full-universe scan, top 5 hits (about 5 minutes)
uv run brain run --tickers BE                     # always include BE, plus the top 5 hits
uv run brain report runs/2026-12-04_1600          # rebuild a PDF from a saved run, no network
uv run brain context latest                       # the facts the news check reads, as JSON
```

Other flags: `--top N`, `--symbols A,B`, `--watchlist FILE`, `--mode orb|daily`, `--max-confirm N`, `--no-open`.

In Claude Code, from this folder, `/brain-report BE` runs the brain and the news check together.

## The chain

The mode comes from the NYSE clock (holidays and early closes included).

| Step | Skill | ORB mode (9:50 AM to 3:30 PM ET) | Daily mode (any other time) |
| --- | --- | --- | --- |
| Scan | trader-scanner | opening-range breakouts | daily setups from closes |
| Pick | | the tickers you named, then the freshest breakouts | the tickers you named, then the most traded hits |
| News | trader-news | headlines and 8-Ks from the last 24 hours, today's move | same |
| Congress | trader-pelosi | House trade disclosures filed in the last 180 days that name a pick | same |
| Entry, exit, time machine | trader-entry, trader-exit, trader-timemachine | the breakout, the plan and 10,000 replays | a replay of today's breakout, when one fired before the cutoff |
| Actual outcome | | what the bars after the entry already show | same |
| Daily bars | | key numbers: changes, range, volume, RSI, 6-month high and low | same, plus a 3-month chart |
| SEC | trader-analyst | the last five reported quarters and links to the 10-Q and earnings 8-K | same |

Picks are a ranking by recency or trading volume, not a recommendation. A stage that fails for one
ticker is recorded and the other tickers carry on.

## The news check

`.claude/skills/brain-report/SKILL.md` is a Claude Code skill, picked up when Claude Code runs from
this folder. Claude:

1. Runs the brain and reads `brain context`.
2. Reads the filings and the 2 to 4 most relevant articles per ticker. A story it could not read is
   listed as a headline only.
3. Labels each ticker against the simulation: `aligned`, `conflicts`, `not_comparable`, `unclear`,
   `no_news` or `no_simulation`.
4. Goes number by number (target first, stop first, neither, average R) and says which way the news
   points: higher, lower, no effect or can't tell, with the source. A direction, never a new number.
5. Writes `analysis.json` and rebuilds the PDF.

The report flags a direction or a label that rests on headlines alone, and three outcome shares that
all point the same way (they add up to 100%).

## The PDF

- **Page 1:** scan counts, one row per ticker (today's move, odds, average R, history, actual outcome,
  verdict), average R per ticker with its noise range, Congress counts and the news check summary.
- **Per ticker:** today's 5-minute chart with the plan's levels, the plan, the actual outcome, the
  time machine (verdict, outcome split, fan chart, close distribution, history), key numbers, SEC
  quarters, Congress trades, the news check with the per-number table, and the last 24 hours of news.

Each run is saved in `runs/<date>_<time>/` with every skill's JSON next to the PDF.

## Data and limits

- Yahoo Finance data is free and unofficial. It can lag and is never real time.
- The time machine is built from the last 60 days of 5-minute bars. It is a simulation, not a prediction.
- Congress disclosures are filed up to 45 days after a trade, amounts are ranges, and scanned paper
  filings and Senate reports are not read.

## Tests

```bash
uv run pytest
```

The tests are offline: they build reports from a saved real run (`tests/fixtures/run-orb`) and
synthetic data, and drive the pipeline with fake skills.

## License

MIT, see [LICENSE](LICENSE). The day-trader skills it runs are a separate project under their own MIT license.
