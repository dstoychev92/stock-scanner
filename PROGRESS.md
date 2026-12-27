# Progress

Read this at the start of a session. It is updated at the end of every stage.

## Where we are

| Stage | What | State |
|---|---|---|
| Setup | Repository, `.gitignore`, `CLAUDE.md`, README | Done (2026-12-23) |
| 1 | Price download and cache for the universe | Done and approved (2026-12-23) |
| 2 | Signals, score and a plain results table | Done and approved (2026-12-23), pull requests 2 to 5; layout for 1600 px in 6 |
| 9b | Alerts for held stocks (added by the user, see below) | Done on 2026-12-26 (pull requests 33 and 34) |
| 3 | Backtest statistics | Done and approved (2026-12-23), pull requests 7 to 9. The weight study found no weights that hold up (see "Stage 3c"); the user chose to go on with the ratings marked as not confirmed |
| 4 | Fundamentals, earnings dates and news for the top 20 | Done and approved (2026-12-23), pull requests 10 and 11 |
| 5 | Explanation step with the Claude API, including the scoreable outlook | Done and approved (2026-12-24), pull requests 12 to 14, with sample explanations only. The real Claude API has not been called |
| 6 | History log, outcome filling and the track record page | Done (2026-12-24) in pull requests 15 and 16, approved by the user. No outcome is known yet; the first can be filled after the close of 2026-12-29 |
| 7 | On-demand stock check | Done (2026-12-24) in pull requests 17 and 18, approved by the user. Checks are written by the sample writer; the real Claude API has not been called |
| 8 | Stock details panel with the "More" button | Done (2026-12-24) in pull requests 19 and 20, approved by the user. Texts are samples; the real Claude API has not been called |
| 8c | Chance of gain (added by the user on 2026-12-24): a fitted model, kept as evidence only because its check failed; three strategy ratings in place of the two timing ratings; a plan of how to act per strategy with its test on past prices; the screens | Done on 2026-12-25 (pull requests 22 to 26) |
| 8h | Warning signs: red badges beside the green ones (asked for by the user on 2026-12-26, before stage 9) | Done on 2026-12-26 (pull request 27) |
| 9 | Portfolio: recording buys and sells, positions, profit and loss, index comparison | Done on 2026-12-26 (pull requests 28 to 30) |
| 10 | Learning from results: calibration feedback, monthly weight and lesson proposals with the user's approval | Done on 2026-12-26 (pull requests 35 and 36); waiting for the user's approval |
| 11 to 14 | See "Build stages" in the brief | Not started |

Next step: wait for the user's approval of stage 10, then stage 11 (trained and
untrained tracks with the Compare view). The user answered the open points of
stage 10 on 2026-12-27: the navigation moved into a sidebar on the left (see
"After stage 10"), the uncertainty of a live difference with daily scans and
the backtest result per part are accepted as they are. The lead recommended to
change nothing about the three open points of stage 8c (see "After stage 10");
the user has not answered that yet.
The first review is made by the first scan run after 2026-12-29, when the first
outcomes are known.
Ideas of the user for later are under "Ideas for later".

Rule from the user (2026-12-23), in force until the user lifts it: no call that
spends Claude API credit. The key is in `.env` (the user put it there), but
`[explain] provider` stays `"sample"` and nobody, lead or subagent, runs the real
Anthropic client, not even to try it. Everything is tested against fakes. When
the user allows it: set `provider = "anthropic"` in `config/settings.local.toml`,
run `explain run --tickers` for one stock first, and check the points listed
under "Stage 5", "Not verified".

## Decisions

Answers from the user (2026-12-23):

- Market: US stocks only for now. The user is in Bulgaria and trades through
  Interactive Brokers Ireland, which offers US and European shares; the limit is
  the free data (Finnhub's free plan covers US stocks only). Ticker form,
  currency and trading calendar are kept configurable so European exchanges can
  be added later.
- Holding period: weeks. The brief's 5, 20 and 60 session backtest windows
  stand as written.
- Default universe: S&P 500 + 400 + 600 (preset `sp1500`, 1,502 stocks).
- Python: 3.12, installed through `uv` (Homebrew). The system Python is 3.9 and
  is not used.

Answers from the user during stage 2 (2026-12-23):

- Two timing ratings, both shown and clearly labelled. "All groups" is the
  brief's formula: the weighted average of the six signal groups. "Best entry"
  treats breakout, pullback and momentum as alternative ways to enter: the best
  of the three counts, averaged with trend, volume and relative strength. In
  both, a group's score is the share of its signals that are active. The table
  sorts by "All groups" by default. Stage 3's backtest by rating band decides
  which one to trust.
- UI technology: React + FastAPI, replacing the brief's Streamlit and Plotly.
  The user wants an app-like UI (select, click, panels); Streamlit reruns the
  page on every click and cannot put buttons in table rows. Python keeps all
  calculation and storage behind a thin local API; the screens are a React +
  TypeScript app in `web/` (Vite, Tailwind with shadcn/ui, TanStack Table,
  Lightweight Charts for prices).

Answers from the user for stage 5 (2026-12-23 and 2026-12-24):

- Paying for the explanations: the app uses an API key of a Claude Console
  account, billed separately from any Claude plan. Estimated at about 1 USD per
  trading day on Claude Sonnet 5.6 for about 25 stocks. The user's Team plan has
  a monthly API credit, but only its owner can link it; the user created a key
  in their own Console account instead.
- Models: Claude Sonnet 5.6 (the default, as in the brief), Claude Haiku 5.5 and
  Claude Opus 5.6 can be chosen in the settings.
- While real calls are off, the app shows sample explanations written by code
  from the same input, marked as samples and never counted in a track record.
- The base rate beside an outlook comes from the past days with the same active
  signal groups as the stock has today; all stock-days when there are fewer
  than the minimum number of cases.
- The invalidation level is the nearest support: the highest of the latest swing
  low, the breakout level (when a breakout signal is active) and the average the
  stock bounced from (when a pullback signal is active) that lies below the close.
  Refined by the lead in pull request 14 (told to the user, who may reverse it):
  the swing-low candidate is the lowest low since the latest swing low, because
  the swing low itself was already closed below for 182 of 835 stocks.

Design decisions taken by the lead for stage 6 (2026-12-24):

- The log is its own append-only table with a self-contained snapshot per row;
  the database refuses updates and deletes of it. Outcomes live in a second
  append-only table, so filling one in never touches a log row.
- A pipeline run adds a row for each top stock and each tracked stock (in a top
  group during the last 60 sessions), unless the newest row of that stock and
  scan date says the same. When a day has several outlooks of one stock by one
  model, the track record counts the earliest.
- An outcome is the return from the close of the log date to the close N sessions
  later, on prices adjusted for splits and dividends as in the backtest.
- Sample explanations never count as outlooks of the AI model. The base rate
  alone is scored for every logged top stock and horizon, whoever wrote the text.
- Figures from fewer than 30 cases are shown with their number of cases and
  marked as too few to conclude from, as the brief says for this page.

Answers from the user for stage 7 (2026-12-24):

- Reaction to a news day: the first figure is the return from the close before
  the news to the close of the news session; the second is the return over the 3
  sessions after that close (not the whole move from before the news).
- While the market is open a check uses finished sessions only: signals, reaction
  figures and the outlook are as of the last closed session. The price so far
  today is shown beside them with its time; the model does not see it.

Design decisions taken by the lead for stage 7 (2026-12-24):

- A check is an explanation with three more parts. The model answers with every
  field of an explanation (so the details panel of stage 8 can show a check as
  the stock's explanation, and the history log stores its outlook like any
  other) and adds: what happened (news by topic, items cited by id), how the
  price reacted, what to watch next. The check has its own instructions with
  their own version.
- Any ticker the price source knows can be checked. A stock outside the preset
  gets its prices, and with a Finnhub key its figures, earnings date and news,
  downloaded on the click. A stock that fails the universe filters has no rating
  and no base rate: its check shows the news and the reaction figures computed in
  code and says why, and no model is called.
- The stock's own data is fresh (to the last closed session). What needs the
  whole market (market conditions, quality ranks, backtest statistics) comes from
  the newest stored scan and backtest, each with its date.
- The news session of an item is the first session that closes after it was
  published. One row of figures per news session. A figure whose sessions are not
  finished does not exist yet; it is never computed from part of a session.
  Volume is compared with the mean of the 20 sessions before the news session.
- The quote comes through the price source interface, is shown with its time and
  is never stored in the price cache or given to the model.
- A check is reused for `[check] cache_hours` while the last closed session is the
  same. "Refresh" downloads again; if the input document is then identical to the
  stored one, the stored answer is kept and no model is called.
- Checks have their own daily cost limit, apart from that of the daily run, so
  that neither can use up the other's. Provider, model and effort are those of
  `[explain]`.
- Every newly written check adds a row to the history log with the source "check
  on demand". A checked stock is not tracked for 60 sessions because of that.
  Which outlooks count for the track record is unchanged.

Answers from the user for stage 8 (2026-12-24):

- The "Company" text of the details panel comes from the business description
  that Yahoo publishes: its first two sentences, cut by code, with industry,
  size, country and employees as facts. No AI model. (Finnhub's free profile has
  no description.)
- Opening the details never starts the AI step. A stock without a written
  assessment shows a button that runs the check of stage 7 for it. (The brief
  says that opening runs it; the user chose the button because browsing would
  otherwise cost a call per stock.)

Design decisions taken by the lead for stage 8 (2026-12-24):

- Company profiles sit behind their own small interface with a Yahoo adapter,
  are stored append-only in `data/app.sqlite` and are refreshed weekly together
  with the company figures. A check downloads the profile of its stock when it
  is missing or old, so a stock outside the preset has one too.
- The size class of a company (mega, large, mid, small, micro) comes from its
  market value with thresholds in the settings.
- The panel shows the newest written text of the stock: the daily explanation of
  the shown scan or a check as of that scan date or later, with the date of its
  data and the time it was written.
- A row keeps opening the details on a click; a "More" button at its end does the
  same, as the brief asks. Excluded stocks get details too: company, why they
  are excluded, chart, and the check button.

Answers from the user for stage 9 (2026-12-24, stage not started):

- All purchases of a stock form one position with an average buy price; each
  purchase keeps its own snapshot; a partial sale is valued at the average price.
- Any US stock the price source knows can be recorded. A held stock outside the
  preset is added to every daily run as an extra row (rated, explained, logged,
  marked as held) and does not enter the backtest statistics.

Requested by the user on 2026-12-24, decided on 2026-12-25 (stage 8c):

- The request: "We need to set the '0-100' rating for a stock based on the
  probability that it will go up (make a profit)", and a column that says in
  short whether the prediction is about a short profit or one that may take
  longer.
- What the stored backtest said (scan of 2026-12-21): the share of past cases
  with a gain is 52.6% after 5 sessions, 54.2% after 20 and 56.3% after 60 for
  all stock-days. By combination of active signal groups the 20-session share of
  the 1,320 rated stocks lies between 50.9% and 73.1%, for 8 of 10 stocks between
  52.9% and 56.7%, with only 34 different values. That cannot rank stocks.
- The user's answers:
  - The chance is estimated by a model fitted in code on the indicator values
    of the past and tested on later years; no AI model.
  - The table shows two ratings: "Good signs" (the Best entry buy rating) and
    "Chance of gain" with its time span. The All groups rating moves into the
    details.
  - The time span is short (about a week), medium (about a month), long (about
    three months) or very long (a year and more, asked for by the user).
  - It is built now, before the portfolio.

Design decisions taken by the lead for stage 8c (2026-12-25):

- The chance of a horizon is the probability that the close that many sessions
  later is above today's close, on adjusted prices, as the outlooks and the
  outcomes of the history log define it. Horizons: 5, 20, 60 and 252 sessions, a
  setting of their own; the horizons of the backtest stay 5, 20 and 60.
- The model is a scorecard: every indicator value falls into one of a few ranges
  and each range adds or takes away a fixed amount (a logistic regression on
  binned, scale-free values). So the app can show what raises and what lowers the
  chance of a stock. One model per horizon.
- It is checked by walking forward: fitted on the years before a year, with a gap
  so that no outcome reaches into it, and judged on that year. The check compares
  it with always saying the plain share of gains, and shows whether stated
  chances came true (calibration). A horizon whose check fails is still shown,
  marked as not confirmed.
- The time span of a stock is the horizon at which its chance is furthest above
  the normal chance of that horizon; none when no horizon stands out. The rating
  shows the chance at that horizon and its distance from normal beside it.
- The fitted model is stored and reused; it is fitted again when it is older than
  a setting. Daily runs only apply it, so a number means the same on every day
  until the next fit.
- The written explanations and the AI outlooks are not changed in this stage: the
  base rate beside an outlook stays that of the same signal groups. Whether the
  model's chance should replace it is decided after the check on later years.
- The chance values of a stock are stored in the history log from now on, so that
  they can be scored against what happened.

What the check of the chance model showed, and what the user decided (2026-12-25):

- The model failed its check at all four horizons: on the test years 2020 to
  2026 its Brier score was 0.08% to 0.11% worse than always stating the share of
  gains of the training data, and among the stocks of one day it ranked no better
  than chance (within-day AUC 0.47 to 0.50). Higher stated chances did not come
  true more often. Shuffled outcomes gave zero skill and a planted leak was
  detected, so the check itself works. Nothing was tuned on the results.
- The user's idea, a breakout from a long low base (breakout signal active, no
  close of the 120 sessions before above the level, their mean close in the lower
  half of the two-year range; about 7,200 cases): gains in 48.8% of cases after 5
  sessions against 53.0% for all stock-days, 50.3% against 54.4% after 20, 52.2%
  against 56.4% after 60, 60.2% against 60.8% after 252. One definition, fixed
  before outcomes were seen.
- The user decided: the chance model is kept as evidence only. It is no rating,
  no column and no sort order. Its check gets a page, its figures appear in the
  details of a stock marked "not confirmed", and they are logged daily and scored
  against the outcomes. It is fitted again regularly on everything known by then
  and the check is repeated each time, so that it can show if it ever holds up
  (the user: "the model should keep track of when those hold up and train
  itself").
- The user's design for the time span instead: three ratings per stock from 0 to
  100, one per strategy (short-, medium- and long-term), each a checklist of good
  signs for that kind of trade, checked in the backtest at its own time span. The
  main row of the table shows the strategy that fits the stock best and its
  rating; the row can be expanded to show all three. These replace the two
  ratings "All groups" and "Best entry".

Asked for by the user on 2026-12-25, after the result of the check:

- "Each strategy row should have a button that will give you more info on how to
  act - buy/sell price suggestions, stop-loss, etc., which should be in relation
  to the respective strategy." The levels come from fixed rules in code, never
  from the AI model (the brief forbids it a price target). The user chose that
  every plan comes with a test of how the same rules did on the past prices.

Stage 8c, the chance model as merged (2026-12-25):

- `chance fit` on the real database: 67 s; no horizon confirmed (pooled skill
  -0.11%, -0.08%, -0.11%, -0.09%; AUC among the stocks of a day 0.497, 0.493,
  0.488, 0.469). `scan run --no-update --no-company` took 56 s without a refit.
- The rule for "confirmed" was made stricter before anything passed: the stocks of
  one day must be ranked better than by drawing lots (within-day AUC above 0.51
  pooled and above 0.5 in two thirds of the test years). With outcomes shuffled
  within each day the earlier rule had confirmed pure noise once in 12 tries.
- Every refit repeats the check on mostly the same years. A single later
  "confirmed" is weak evidence; it should hold over several fits and agree with
  the logged chances scored against outcomes before anybody relies on it. The
  code does not enforce that.
- "Train itself" means: each refit learns from all prices cached by then. The
  scored log only judges the model.
- Known: on a day with a refit `scan run` stores the scan twice. A check on
  demand that reuses its stored text logs no new entry, so no chance either. The
  log holds outcomes for 5, 20 and 60 sessions only, so the chance for 252
  sessions is logged but not scored. Peak memory of a fit is about 4.6 GB.
- The database is at version 12 (models, the chance per scan row and per log
  entry). Backup before it: `data/backups/app-before-stage-8c.sqlite`.

Stage 8c, the plans and the strategy ratings as merged (2026-12-25):

- The plan engine (`stock_scanner/plans/`, pull request 23). Its rules and numbers
  were committed before the first run on real prices and not changed after it.
  With a stand-in entry signal (the old Best entry rating at least 70) no plan
  beat just holding the same purchases: short-term +0.02% against +0.29% over 10
  sessions, medium-term +1.07% against +3.05% over 60, long-term +4.13% against
  +11.96% over 252. The worst twentieth of the results was milder with the plan:
  -8.1% against -11.9%, -12.1% against -27.8%, -20.2% against -37.8%. So the
  plans limit a single loss and do not earn more. One correction after the
  results were seen: a session that opens at or above the sell level is sold at
  the open (169 of 460,372 trades changed at most; no conclusion changed).
- Known weakness of the medium-term plan, left as committed and to be put to the
  user: the stop is often at the minimum risk of 3%, so 64% of the trades in any
  stock ended at the stop, after a median of 8 sessions.
- The three strategy ratings (pull request 24) replace "All groups" and "Best
  entry" everywhere. Definitions in `[strategies]`, committed before any backtest
  of them. None is confirmed by the backtest: the rank correlation of the rating
  bands with the mean return is -0.90 for short-term at 5 sessions, -0.82 and
  -0.52 for medium-term at 20 and 60, -0.08 and +0.18 for long-term at 60 and
  252. In the past a higher short-term rating was followed by slightly lower
  returns. The highest long-term bands did better over a year (+4.2 points over
  SPY), but the pattern is not monotonic and rests on few separate years.
- Decisions by the lead: a strategy fits a stock from a rating of 60 on (a stock
  in an uptrend with buying volume but without an entry trigger has a short-term
  rating of 50 and is no short-term case); equal ratings are ordered by the mean
  of the three ratings, then by ticker; the weight study (`backtest weights`) is
  removed with the ratings it studied; old scans and backtests are no longer
  shown, old history entries and checks keep their ratings under the names "All
  groups" and "Best entry" marked as retired.
- Real scan of 2026-12-21: best strategy short-term for 166 stocks, medium-term
  18, long-term 94, none 1,042. The short-term rating has five possible values
  and 52 stocks reach 100, so the top of the default order is all short-term.
  39 top stocks get news, explanations and log entries (22 before): more model
  calls per run once a real model is switched on.
- Found and fixed on the way: several web requests that opened a database not
  yet migrated raced and one failed. Two separate processes can still race.
- The database is at version 13. Backup before it:
  `data/backups/app-before-stage-8d.sqlite`.

Stage 8c, the plans in the app (pull request 25, 2026-12-25):

- A plan is tested on the days on which its strategy fitted the stock by its
  signs (signs part of the rating at least `[strategies] min_rating`, 60; past
  company quality is not known). The choice was committed before the run.
- Real result, same purchases, plan against just holding: short-term +0.10%
  against +0.24% over 10 sessions (96,963 purchases; worst twentieth -8.1%
  against -10.6%); medium-term +0.94% against +2.68% over 60 (26,312; -12.1%
  against -25.9%); long-term +5.63% against +13.01% over 252 (7,711; -18.7%
  against -40.9%). The median trade of every plan lost money. The entry signal
  adds little: the same rules in any stock gave +0.12%, +0.95% and +4.11%.
- The test runs in the pipeline after the backtest (about 24 s; `scan run
  --no-update --no-company` now takes about 85 s) and is stored with the
  backtest run. The plans of one stock are computed on demand as of the scan
  date. The database is at version 14; backup before it:
  `data/backups/app-before-stage-8f.sqlite`.
- Known: foreign keys are not enforced in the app's databases.

Stage 8c, the screens (pull request 26, 2026-12-25):

- Scanner: one rating per row, that of the best-fitting strategy (or of the
  strategy the list is ranked by), with its backtest mark on the row. A click
  expands the row to the three strategies: rating as a number and a bar with the
  line at 60, the mark, the checklist of components with what each adds, and the
  button "How to act". "More" opens the details. A filter by best strategy. Open
  rows, the filter and the chosen plan are in the address.
- "How to act" in the details: the plan of the chosen strategy (buy limit,
  stop-loss or exit level, sell level, time limit, each with its rule as a
  sentence; risk and reward), and directly under it, without a click, how the
  same rules did on past prices beside just holding. The levels are drawn on the
  price chart. A plan is shown also where the strategy does not fit, and says so.
- Backtest page: a kind "Plans" with the full test per strategy and per year.
- Chance of gain: a section in the details marked as evidence, and the page
  "Chance model" with the check on later years, stated chance against what
  happened, the check at each fit, the logged chances and the breakouts from a
  long low base.
- A rating just under the limit is shown with a decimal in the strategy lines
  (59.9, not 60) so that "does not fit" is not contradicted by rounding.
- Verified by the lead at 1600x900 with the real data: expanded rows, the
  details with the chance section, the Chance model page, "How to act" for TPC
  with its lines on the chart, the Backtest kind "Plans"; no console errors.
  1,389 Python and 279 web tests.
- Open points for the user:
  1. The medium-term stop is often at its minimum of 3%, so most medium-term
     trades end at the stop within days. Changing the rule after its test was
     seen needs the user's decision; a changed rule would be tested once and
     shown with the result of the old one.
  2. The top stocks are now the top 20 of each of three ratings (39 stocks on
     the real scan, 22 before): more model calls per run once a real model is
     switched on. `[company.enrich] top` can be lowered.
  3. The default list is topped by 52 stocks with a short-term rating of 100,
     because that rating has only five values.
- Known: at 1280 px the toolbar takes two rows and the market sentence in the
  header is almost gone; `plan show` in the terminal rounds a rating of 59.9 to
  "60, the strategy does not fit"; the check page does not show plans; states
  "old prices", "too few trades" and "no plan test" were seen in tests only; no
  outcome of a logged chance exists before the close of 2026-12-29.

Asked for by the user on 2026-12-26 (stage 8h):

- "give the 'sign' badges a color - good signs are colored green, where bad signs
  are colored red". All 15 signals of the scanner are good signs, so there was
  nothing to colour red. The user chose: add warning signs, computed from prices
  and shown as red badges beside the green ones, each with its own backtest
  line; and they are display only: they change no rating.
- Decided by the lead: the warning signs mirror existing good signs and use
  their settings (downtrend, death cross, weekly downtrend, breakdown, new
  52-week low, selling volume dominates, relative weakness). They enter no
  rating, no signal group score, no base rate, not the chance model and not the
  input of the AI step. A badge is never told apart by colour alone, and its
  tooltip says what followed the sign in the past, because a red badge may turn
  out not to have been a bad sign.

Stage 8h, the warning signs (pull request 27, 2026-12-26):

- Seven warning signs W1 to W7 (downtrend, death cross, weekly downtrend,
  breakdown, new 52-week low, selling volume dominates, relative weakness), each
  the rule of a good sign on mirrored prices with the same settings, in a
  registry of their own (`WARNINGS`), so that everything that rates, groups or
  learns keeps seeing the 15 good signs. Committed before their backtest.
- Display only, proven on the real data: all stored scan rows are identical
  except the new `warnings`, as are all backtest lines of signals, groups and
  rating bands, the plan tests and the chances; the AI input and its pins are
  untouched.
- What the backtest says: after every one of the seven warning signs stocks rose
  more than the average stock over 20 and 60 sessions (20 sessions: +1.29% to
  +2.89% against +1.04%). Of the 15 good signs 11 were followed by less than the
  average. The drops along the way were deeper after warning signs (-7.6% to
  -10.3% against -7.3%). Failed companies are missing from the data, which
  flatters recoveries. So the colours show the conventional reading of a sign,
  and every badge's tooltip states what followed it in the past.
- Screens: good signs green, warning signs red with a triangle (never by colour
  alone), in the table, the expanded rows, the details, the check page and the
  Backtest page; the earnings mark in the warning colour; the signals filter
  offers the warning signs and "No warning signs". The toolbar fits one row at
  1600 px with one filter set; several long filters together still wrap.
- The database is at version 15 (`warnings` in scan rows and the history log).
  Backup before it: `data/backups/app-before-stage-8h.sqlite`. `scan run
  --no-update --no-company` takes about 90 s.
- Not verified with real data: the check page with warning signs.

Ideas for later (from the user, 2026-12-26; nothing built):

- A "Replay" stage after the portfolio and the alerts: pick a stock and a past
  date, see the chart cut at that date with the signs, ratings and plans as the
  app would have shown them, then reveal what happened and where the plan ended;
  also random cases, optionally with name and date hidden. Limits told to the
  user: news exists only as far back as it was downloaded (Finnhub's free plan
  is believed to reach back about a year: to be checked), company quality has no
  history, and an AI text cannot be tested fairly on the past because the model
  may know what happened. The bulk version of this test exists already (the
  backtest and the plan test).
- From a talk about other prediction apps: the addition judged most promising is
  earnings surprises and estimate revisions (information that prices do not
  contain), then insider buying; first check what history the data source has,
  then fix the rule and test it once.
- A small watchlist for the AI step, to learn what it costs (user, 2026-12-26):
  the user cannot afford the model reading the news of 2,000 stocks. Start with
  about 20 stocks, then 50, and measure the cost per stock and per day so that
  the cost of the whole list can be estimated before anything larger is tried.
  What exists already: the model never reads the whole list; only the top
  stocks of each strategy (`[company.enrich] top`, 20 per strategy, 39 to 42
  stocks without duplicates) and the held stocks get a text, the day's cost is
  capped by `[explain] max_cost_per_day_usd`, and `explain status` shows the
  cost per day. Still to design when the user switches the model on: one number
  for "stocks with a text per run" instead of 20 per strategy, a way for the
  user to choose which stocks are watched, and a cost-per-stock figure with an
  estimate for larger lists.
- Discovery of signs by the AI (user, 2026-12-26): let the model pick stocks and
  look for what came before their past rises and falls, to find what makes a
  stock go up in the short and the medium term. The user's reason: the plans are
  fixed rules (a buy point, a stop-loss, a sell level) and prices rarely follow
  a plan. The user sees little to predict in the long term, because most stocks
  rise there. Points for the design, not decided: a model explains any past move
  convincingly in hindsight, and it may know what happened after the dates it is
  shown, so its findings count only as candidates; each candidate becomes a rule
  in code that is fixed first and then tested once on all the prices and on
  years the candidate was not found in, like every sign so far (none of the
  present signs or plans was confirmed by its test). It belongs with the
  "Replay" idea above and comes after the alerts and the stages of the brief
  unless the user moves it.
  Added by the user the same day: put each found sign to the test (find the
  points in time where it occurred and see whether the price did what was
  predicted); if it did not hold, go back and try again, until a winning pattern
  is found. "Winning" does not mean always right: it means better than the
  present strategies, which lose most of the time. Points for the design, to be
  agreed with the user when this starts: (1) trying patterns until one wins
  finds a winner by chance sooner or later (the first "confirmed" rule of the
  chance model confirmed shuffled noise once in 12 tries), so some years are
  locked away before the search starts and never looked at during it; a pattern
  found on the search years gets one test on the locked years, the number of
  patterns tried is counted and shown, and after that only the forward record in
  the history log counts. (2) "Better than now" needs one fixed measure before
  the search: not the share of winning trades alone (many small wins and a few
  large losses lose money) but also the average result after costs against just
  holding the same stock, and the worst cases. The present figures to beat are
  in the plan test: the average of every plan is positive but below just
  holding, and its median is negative.

Design decisions taken by the lead for stage 9 (2026-12-26):

- The user's records live in a database file of their own, `data/portfolio.sqlite`,
  apart from `data/app.sqlite`: what the user typed in must not depend on the
  migrations and resets of what the app computes. Transactions can be edited and
  deleted (the brief asks for it), so this file is not append-only.
- A transaction is a buy or a sale: date, price per share, shares (fractions
  allowed; the form can take an amount of money instead, which is divided by the
  price), fees, note. Stored as typed; splits after its date are applied when it
  is read.
- One position per stock by the average cost method. Buy fees are part of the
  cost; sale fees reduce the proceeds. Realised profit of a sale = proceeds less
  fees less the shares sold at the average cost. A position ends when its shares
  reach zero; a later purchase starts a new one. A change that would sell more
  than is held on a date is refused.
- The current price is the latest cached close, shown with its date. Dividends
  are not counted and the view says so. Amounts are in US dollars.
- The index comparison counts prices only on both sides: each purchase buys
  units of the benchmark with the same money at its close of that date (the last
  close on or before it), and each sale sells the same share of those units as
  of the position.
- The snapshot of a purchase holds what the app showed then: scan date, the
  three strategy ratings with base, news adjustment and final value, the best
  strategy, the active good and warning signs, the outlook of the newest written
  text if there is one, the invalidation level, market conditions, and the plan
  of the strategy the user names on the form (optional; the best-fitting one is
  offered), with its levels set from the price paid by the rules of the plan
  test. The brief's "which track the user was viewing" has no meaning before the
  tracks exist and is stored as empty. A position shows whether its stop-loss,
  sell level or time limit has been reached since, by the same rules.
- The AI step is told only that a stock is held and since when. A test proves
  that no share count and no amount of money is in its input.

Stage 9a, the portfolio engine (pull request 28, 2026-12-26):

- `stock_scanner/portfolio/` and `storage/portfolio_store.py`; commands
  `portfolio show | position | buy | sell | split | export`; the API under
  `/api/portfolio`. Money and shares are `Decimal` from input to totals and text
  in the database; rounding only on display. Cached prices are 32-bit and are
  cleaned to 7 significant digits.
- The check of the stage is `tests/test_portfolio_calculation.py`, written so
  that a person can redo it; the lead redid it with a calculator (two purchases,
  a 4-for-1 split, a further purchase, a partial sale, a second stock sold
  completely, the index comparison): all figures match.
- Found: the price source reports some spin-offs as splits (HON 0.9535, CMCSA
  1.067, FDX 1.241, DD 2.39, CTVA 6.665). Decided by the lead: a split with a
  plain ratio (smaller number at most 10, larger at most 100) is applied; any
  other is doubtful and is not applied until the user decides per split, and
  every split can be switched on or off. Known limits: rounded ratios can land
  on the wrong side (NEOG 1.333 and TDW 0.031 wait for the user although they
  may be real splits; CNX 1.2, DEA 0.4 and SAFE 0.16 are applied although they
  may not be), and splits before the first cached bar are unknown.
- A ticker that neither the price cache nor the lists know is refused with the
  advice to check the stock first, which caches its prices.
- The plan of a purchase is followed in dollars as traded, so a dividend or a
  spin-off counts as a fall; the plan test uses adjusted prices.
- Not verified: a snapshot with a real AI text; the stored invalidation level
  against later closes on real data; the API in a browser (no screens yet).

Stage 9c, the portfolio screens (pull request 29, 2026-12-26):

- "Buy" on every rated row, in the details header and on the check page; "Sell"
  on each open position and in the details of a held stock. The forms are titled
  "Record a purchase" and "Record a sale" and say that the app only records. One
  comma in a number is read as a decimal point. A form does not close by a click
  outside it.
- The Portfolio page (totals, open and closed positions, notices, notes, CSV
  links) and the page of one position (transactions with edit and delete, the
  same money in SPY, splits with their switch, "at the purchase" beside "now",
  the plan since the purchase). The held mark in the tables and the details.
- No figure is computed in the browser. A position's total result (realised plus
  unrealised) is not served by the API and so not shown.
- A position's address is the id of its first purchase and can change when that
  purchase is deleted; the page then redirects.
- Fixed on the way: after a reverse split the prefilled "all shares held" was
  not rounded and the sale was refused.
- Verified by the lead at 1600x900 on the subagent's invented portfolio (served
  from its worktree on another port, so that the user's own portfolio file
  stayed empty): the Portfolio page, a position, the purchase form; no console
  errors. 1,586 Python and 343 web tests.
- Seen in tests only: broken histories, a missing price, the empty, loading and
  error states, several purchases of one stock, an outlook in a snapshot, the
  CSV downloads. At 1280 px some plan states wrap to a third line.

Stage 9b-run, held stocks in the daily run (pull request 30, 2026-12-26):

- `portfolio/held.py` gives the pipeline the ticker and the date of the first
  purchase of every open position and nothing else. A broken history or an
  unreadable portfolio becomes a notice and never stops a run.
- A held stock of the list always gets news, an explanation and a log entry
  (reasons "held", "top stock, held", "tracked, held"). A held stock that fails
  the filters or is outside the list is rated by `unranked.py` and stored in
  `ScanResult.unranked`, never in `rows`: no rank, and invisible to the ranks,
  the backtest, the plan test, the chance fit and market conditions. Database
  version 16 (`scan_results.outside_list`, `history_log.held`, `held_only`).
- The AI input gains only `held_since`. `PROMPT_VERSION` 4,
  `CHECK_PROMPT_VERSION` 3, so every text is written once more. The model gets
  the invalidation level and no warning signs (the lead's brief had it the wrong
  way round; the subagent followed the code).
- Decisions: a log entry that exists only because the stock is held is left out
  of the scoring of logged chances; outlooks of held stocks do count in the
  track record; no chance of gain for a stock that fails the filters (the model
  was fitted to stocks that pass them).
- Verified by the subagent on a copy of the real data with three invented
  positions (AESI, last of the list; AIN, fails the filters; ASML, outside the
  list): backtest, plan test, chance evidence and all 1,310 list rows identical
  with and without them. Run 89.7 s without a portfolio, 92.8 s with the three.
  By the lead: 1,608 Python and 348 web tests; a run on the real data with the
  empty portfolio (88 s, the scan table unchanged); the three rows, their marks
  and the details of ASML in the browser, from the subagent's worktree.
- Not verified: the downloads of prices, figures, news and a profile for a stock
  outside the list (fakes only). Known limits: such a stock shows its ticker as
  name and "Unknown" as sector until the run after its first profile download; a
  check on demand does not rate a stock that fails the filters; rows without a
  rank move with the others when the table is sorted by another column.

Design decisions taken by the lead:

- Two database files. `data/prices.sqlite` is the price cache and can always be
  rebuilt by downloading again. `data/app.sqlite` holds the scan results (since
  stage 2b) and later the history log, portfolio and ledgers, which cannot be
  rebuilt. Keeping them
  apart means the cache can be deleted without touching the user's records.
- Config: `config/defaults.toml` is committed and holds every setting.
  `config/settings.local.toml` is not committed and overrides single values; the
  settings panel will write it.
- Canonical ticker form is `BRK.B`. Each provider adapter converts to its own
  form (Yahoo: `BRK-B`).
- Prices are stored as Yahoo sends them with `auto_adjust` off: open, high, low
  and close adjusted for splits only, plus the dividend-adjusted close, plus the
  dividends and splits themselves. Stage 2 must derive adjusted open, high and
  low from the ratio `adj_close / close` in one shared function.
- Adjusted prices change backwards after a split or dividend, so an incremental
  cache would go stale. The updater re-requests the last cached session on
  every run and downloads the ticker's whole history again if that session's
  prices changed or a split or dividend appeared.
- The cache refuses bad data rather than storing it: no bar without a close, no
  bar after the target session, no bar after a recent missing session (so the
  gap is asked for again), and no full refetch that is much shorter than the
  history already cached.
- Member lists come from Wikipedia's constituent tables and are committed as
  CSV files in `stock_scanner/resources/universes/`; `universe refresh` updates
  them after sanity checks.
- Pull requests are merged with a merge commit, so the commits of each stage
  stay visible on `main`.

## Stage 1: what was built

Price download and cache. Modules: `config`, `market_calendar`, `universe`,
`universe_refresh`, `prices/provider` (interface), `prices/yfinance_provider`,
`prices/store`, `prices/updater`, `prices/coverage`, `logging_setup`, `cli`. The
module map and commands are in `CLAUDE.md`.

Verified:

- ruff format and check clean; 100 tests pass without network.
- Stage check "a second run downloads only new days": tested, and run against
  the real service. 62 tickers to 17 Dec, repeat: 0 requests. Target moved to
  21 Dec: each request started at the last cached date; 59 tickers got 3 rows
  each and 3 were refetched in full because of a dividend. Repeat: 0 requests.
- Stage check "failures are retried and logged": tested (backoff delays, failed
  tickers in the status table, the report and the log), and seen for real with
  a made-up ticker.
- Full universe for real on 2026-12-23: 1,504 tickers (1,502 stocks, `SPY`,
  `^VIX`), 3,546,421 rows from 2016-12-22, 31 requests, 90 seconds, no
  failures. The cache file is about 270 MB.

## Stage 2a: signals (done)

Modules: `prices/adjust` (the one place where prices are adjusted),
`indicators`, `eligibility` (universe filters), `signals/definitions`,
`signals/rules`, `signals/engine`; command `signals show`.

How the brief's rules were read (change here first if one is wrong):

- "Within the last N sessions" includes today: 3 sessions means t-2 to t.
- T2 also requires SMA50 to be above SMA200 today. M1 and M3 do not require the
  line to still be above after the cross.
- T4, the weekly uptrend: calendar weeks; today's close stands for the current
  week; "rising" compares the 40-week average with its value at the end of the
  completed week 4 weeks earlier.
- B1 compares today's volume with the mean of the previous 20 sessions, today
  left out, and that mean must be above zero. The breakout level is the highest
  close of the previous 50 sessions.
- B3 uses the most recent breakout that is 3 to 15 sessions old. "Came within
  2%" means the lowest low since then is at most 2% above the level; "no close
  more than 2% below" is checked from the day after the breakout.
- P1 and P2: the low is within 2% of the average on either side, on any of the
  last 3 sessions.
- M2: both swing lows must lie within the last 60 sessions.
- V1: equalling the 50-session high counts, but on-balance volume must have
  moved inside the window. V2: no down-day volume with some up-day volume counts.
- R1: ranked among the stocks eligible on that day; ties share the better rank.
- A swing point is only known 5 sessions after its bar; signals use confirmed
  swings only.
- Universe filters use the price the stock really traded at on the day (later
  splits undone) and the money traded. The cached close is adjusted for later
  splits, which would otherwise be look-ahead in the backtest.

Verified: 251 tests pass, including a no-look-ahead test for every signal, the
details and the filters. On the real cache the whole universe over ten years
computes in about 17 seconds (plus 8 to load), peak memory about 800 MB. On
2026-12-21, 1,320 of 1,502 stocks pass the filters and every signal fires for a
plausible share of them. An independent day-by-day reimplementation of the 14
single-ticker rules matched on 7,200 random ticker-days.

Notes for the next parts:

- Signals are not filtered by eligibility (except R1). The rating step must
  combine them with `eligible`.
- The scan date must be the newest date that most tickers share, not the newest
  date in the cache.
- Always load a ticker's history to its newest cached bar and pick past dates
  from the result; loading with an earlier end date loses later splits and
  makes the as-traded price wrong.

## Stage 2b: ratings, market conditions and the scan (done)

Modules: `rating`, `market_conditions`, `scan`, `storage/sqlite` (shared
migration helper), `storage/app_store`, `numeric`; commands `scan run` and
`scan show`.

Decisions taken by the lead:

- Market conditions = equal-weight average of four components, each 0 to 100:
  index trend (share of: SPY above SMA50, above SMA200, SMA50 above SMA200);
  breadth (mean of the percentages of eligible stocks above their SMA50 and
  SMA200); highs and lows (new 52-week highs as a share of highs plus lows, 50
  when there are none); volatility (where the VIX stands in its 252-session
  range, low is good). If a component is unknown the number is unknown.
- Scan date = the newest date with a benchmark bar and bars for at least 90% of
  the tickers. Tickers without a bar that day are excluded as `stale`.
- A stock that fails the universe filters has no rating (not 0) and is listed
  as excluded with the reasons.
- Until fundamentals exist (stage 4) the buy rating equals the timing rating
  and is marked timing-only everywhere it is shown.
- The rating colour is computed once, in Python (`rating_color`), and will be
  served to the screens by the API.
- Scan results are append-only in `data/app.sqlite`; "latest" is the last run
  added.

Verified: 336 tests pass. Real cache, scan date 2026-12-21: 1,320 of 1,502
stocks rated in about 30 seconds; 182 excluded (traded value 158, price 20,
history 9, stale 7). Market conditions 55.5 (index trend 33, breadth 43, highs
and lows 62, volatility 84); the series shows a low of 28.6 on 15 Dec and 9 to
17 in March 2020. Two stocks' ratings were recomputed by hand from their
signals and matched.

What the first real ratings look like (for stage 3 to judge):

- "All groups" runs low: median 8, 95th percentile 39, maximum 64; 21 stocks at
  or above 50 and none at 70. "Best entry": median 12, 95th percentile 56,
  maximum 87.5; 140 at or above 50, 23 at or above 70. 304 stocks are at 0.
- Ratings are coarse (few signals per group), so there are many ties and large
  5-session jumps when one or two signals switch.
- Relative strength has a single signal, so it is all or nothing: 16.7 points
  in "All groups", 25 in "Best entry".

Notes for later parts:

- The market conditions series covers every date in the cache; the last row
  can be partial. Stop at the scan date when charting or backtesting.
- The market text says "one-year range" as fixed wording.
- `AppStore` has no update or delete method, but nothing in the database itself
  prevents a change. Stage 6 (history log) and stage 12 (ledger) need real
  enforcement.

## Stage 2c and 2d: API, app skeleton and main screen (done)

Python: `api/` (FastAPI: app, routes, schemas, convert, server), `pipeline`
(update, scan, store; shared by the CLI and the background job), `jobs` (one
background run at a time), `charts` (chart data), `about`. Web: `web/` (Vite,
React 19, TypeScript, Tailwind 4, shadcn/ui, TanStack Query, Table and Virtual,
Lightweight Charts). Commands: `app`, `api schema`; in `web/`: `pnpm dev`,
`build`, `lint`, `typecheck`, `test`, `gen:api`.

What the screen has: a one-row header with the market conditions chip (popover
with components and figures), the scan date and a Run scan button with
progress; the ranked table of all rated stocks with both rating chips, the
5-session change and the active signals; rank-by, search, sector, signal group
and minimum rating filters, kept in the address bar; an excluded view with the
reasons; a details panel with both ratings, the price chart (3 months and 1
year daily, 5 and 10 years weekly, averages, levels), the breakdown with each
part's contribution, and the indicator values.

Rules established here:

- The web app computes nothing. It sorts, filters and formats what the API
  returns; rating colours, ranks and contributions come from Python.
- API shapes are defined once in `api/schemas.py`; `web/openapi.json` and the
  TypeScript types are generated and committed; a pytest test and `pnpm
  typecheck` fail when they drift.
- No dead controls: tabs, More, Buy and Check stock appear only with the stages
  that build them.
- The app listens on 127.0.0.1 only and refuses other host names, because it
  has no login.
- Displayed numbers round halves up, in Python (`numeric.rounded`) and in the
  web formatting module, with the same test values.
- Equal ratings share the better rank (1, 1, 3).
- Chart attribution: the TradingView logo is hidden and the attribution notice
  with a link is shown under the chart, as the library's licence allows.

Verified: 397 Python tests and 71 web tests pass; ruff, ESLint, Prettier, type
checks and the build are clean. The lead checked the built app on the real data
at 1440 x 900 in dark and light mode: table, selection, chart, breakdown,
excluded view, address-bar state. The implementer also checked 1280, 800 and
400 px. On screen the numbers of SONO and BRK.B match `scan show` and
`signals show`.

Known weaknesses:

- A run started from the app against the real provider has not been exercised
  yet (tested with the fake provider only).
- The job lock covers one server process; a `scan run` in a terminal at the
  same time is not prevented. Job status is kept in memory only, and closing
  the app stops a running job.
- The server looks for `web/dist` once at start; restart it after the first
  build.
- At 1280 px with the panel open there is little room for company names.
- The market text of a stored scan uses the settings at scan time, while labels
  with average lengths use the current settings.

## Stage 3: backtest statistics (done)

Decided by the user: the app is built for windows at least 1600 px wide
(pull request 6). A case is every day a subject is active, not only the day it
switches on. A combination is the set of signal groups with at least one
active signal (64 possible).

Python: `analysis.py` (the universe is analysed once; scan and backtest both
read it, so they share one code path), `backtest/` (`outcomes`, `subjects`,
`stats`, `regimes`, `run`, `result`, `validation`, `texts`), tables
`backtest_runs` and `backtest_statistics` (migration steps 3 and 4), the
pipeline stores a backtest after every scan, commands `backtest run` and
`backtest show`, `GET /api/backtest/latest`. Web: the Backtest section
(signals, signal groups, rating bands; horizon and regime switches), "After
similar past cases" in the stock details, and a mark beside the ratings that
says whether the backtest confirms them.

Definitions:

- Entry at the next session's open; exit at the close N sessions after the
  case day (5, 20, 60); adjusted prices; largest drop from the lowest low of
  the window against the entry. A case needs its whole window before the
  as-of date. Only stock-days that pass the universe filters count.
- Every subject is compared with the baseline (all rated stock-days) and with
  the benchmark over the same windows, case by case ("vs SPY", "Beat SPY").
  The second comparison separates which stock from which days: signals fire
  on particular kinds of days, and the market's own return after those days
  differs.
- Three regimes: all days, market conditions at or above 50, below 50.
- Fewer than 30 cases: the count is stored and shown, the figures are hidden
  on the server.
- Rating validation: rank correlation between band order and result, by mean
  return and by return over the benchmark in the same days. A rating is
  "confirmed" for a horizon and regime only if both are at or above +0.5
  (`[backtest] validation_threshold`).
- Three notes are part of every display: survivorship (today's members only),
  overlapping cases, not a forecast.

Verified: 482 Python tests and 105 web tests pass. The stage's check is
`tests/test_backtest.py`: everything is computed as of a date, every bar after
it is replaced, and signals, eligibility, ratings, market conditions and all
statistics stay identical (the test fails when the as-of cut, R1's return or
the index trend are broken on purpose). On the real data the lead recomputed
"SPY itself" in plain pandas (identical); the implementer recomputed the
baseline, four signals and two bands with plain windows (identical) and one
case by hand (AAPL, 2021-07-14). Figures on screen match `backtest show`.

What the real backtest says (as of 2026-12-21, 2.3 million cases):

- Baseline +1.04 % mean after 20 sessions, SPY itself +1.12 %.
- At 20 sessions only M1, M2, M3 and R1 are above the baseline, and only M2,
  M3 and R1 beat SPY over the same days (by 0.05 to 0.12 points). Every
  trend, breakout, pullback and volume signal is below both, at every horizon
  and in every regime.
- Both ratings fail the validation at 5 and 20 sessions: higher bands did not
  do better. At 60 sessions, against SPY over the same days, higher bands did
  better in good markets (+0.86 and +0.88) but not in weak ones. 17 of 18
  checks are "not confirmed"; only Best entry, 60 sessions, good markets is
  confirmed.
- In no signal or band did more than half of the cases beat SPY.

The brief says: "If they do not, the weights are wrong and must be revised
before the rating is trusted". The user asked for a weight study (stage 3c,
below). The screens mark both ratings "Not confirmed by the backtest".

Known weaknesses:

- No significance measure. Cases overlap, so small differences may be noise.
- Today's index members only; the effect is probably largest for stocks that
  had fallen a lot.
- The weak-market regime rests on 366 days.
- The pipeline takes about 50 s instead of 33 s and about 1.9 GB of memory.
- With two navigation items the market text in the header is cut at 1600 px
  (full text on hover); more sections will need another place for it.
- Scan and backtest are saved in two transactions.

## Stage 3c: weight study (done, requested by the user)

`backtest weights` (modules `backtest/weight_fit.py`, `weight_study.py`,
`cases.py`; settings `[backtest.weight_study]`). It prints a report and
changes nothing. The stored backtest is unchanged by the shared refactor (all
909 rows identical).

Design, fixed before looking: weights are fitted on cases that end before
2023-01-01 and judged only on cases from that date on; a window that crosses
the split is in neither. No hand-picked weights, because the full-period
results had been seen: two mechanical procedures (least squares on the return
over SPY without negative coefficients; and the difference in return over SPY
between cases with and without a part active). No negative weights: they
would turn the rating into a bet on beaten-down stocks, which the brief does
not describe. A candidate passes only if, on the test period at 20 sessions,
higher bands did better by both measures, the upper half of the bands beat
the lower half, and it is confirmed or better than today's weights at 60
sessions. A walk forward by year shows whether the fitted weights are stable.

Result on the real data (1,156,800 fitting cases, 1,141,533 test cases):

- No candidate passes, for either rating.
- Both procedures give trend, breakout, pullback and volume a weight of zero,
  every time. What remains is momentum and relative strength for "All
  groups" and relative strength alone for "Best entry".
- "All groups" by regression comes closest (+0.75 by mean return, +0.43 over
  SPY at 20 sessions; the threshold is +0.5), but its good figures come from
  2025 alone; 2023 and 2026 are negative.
- "Best entry" reduced to one yes/no signal fills two bands, so the check
  cannot be made; stocks with that signal still trailed SPY by 0.01 points.
- The fitted weights swing between 100 % momentum and 100 % relative strength
  from year to year. Pooled over 2020 to 2026 the walk forward is negative.
- Today's equal weights are confirmed at 20 sessions neither before nor after
  the split. At 60 sessions after the split "Best entry" is confirmed
  (+0.52 / +0.78), not before it, and in weak markets the order is reversed.

Reading: reweighting these six groups does not make the ratings predictive
at the horizons the user holds stocks for. The ratings describe how many of
the classic setups are present; the backtest does not show that this was
followed by better results. The mark "Not confirmed by the backtest" stays.

Verified: 528 tests pass (46 new, including proofs that bars after the split
cannot change the fitted weights). The lead reran the study on the real data
(identical output, 64 s, 3.5 GB). The implementer recomputed five figures
with plain pandas (identical).

Limits: 2023 to 2026 is not a pristine test (full-period results were seen
before the study was designed); no significance measure; rank correlation
counts every band equally; the study needs about 3.5 GB of memory.

## Stage 4: company data, quality rating, earnings dates and news (done)

Decided by the user: the top stocks that get earnings dates and news are the
top 20 of each of the two ratings (20 to 40 stocks); each company figure
becomes a 0 to 100 score by its rank among the other companies, not by fixed
limits. The Finnhub key is in `.env` (never committed, sent only in a request
header).

Python: `api_keys.py`, `company/` (`provider`, `finnhub_provider`,
`rate_limit`, `figures`, `refresh`, `enrich`, `earnings`, `overview`,
`texts`), `quality.py`, `storage/company_store.py`, `texts.py`; the scan
combines timing with quality (`rate_scan`, repeatable without prices); the
pipeline has the phases prices, rating, earnings dates and news, backtest,
company figures, second rating. Commands: `company update`, `status`, `show`,
`enrich`; `scan run --no-company`. API: quality, earnings and parts per stock,
`/api/stocks/{ticker}/news`, `/api/company/status`, phases and notices in the
job status. Web: buy rating chips, Quality column, EARN tag, and in the
details the rating lines, company quality, earnings and news.

Definitions:

- Nine figures: revenue growth, earnings growth, operating margin, free cash
  flow sign, debt level (total debt to total assets), price to earnings
  against the sector, latest earnings surprise, growth consistency over five
  years, valuation against the stock's own five-year range.
- Score of a figure: 100 x (lower values + half the equal ones) / (companies
  - 1); margin, cash flow sign, debt and P/E are ranked within the sector
  (whole preset if the sector has fewer than 10 values), the rest over the
  preset. A company with a loss ranks last in its group on P/E instead of
  having no value.
- Quality = average of the available scores; at least 5 of 9 figures are
  needed (`[quality] min_figures`), otherwise the stock is timing-only and
  says why. Figures older than 21 days are not used; they are refreshed when
  7 days old.
- Buy rating = 0.6 x timing + 0.4 x quality per variant; ranks use it. The
  5-session change uses the quality known on the earlier day; for a stock
  whose figures were first downloaded later, the first ones count.
- EARN: next known report within 5 sessions after the scan date. "No date
  known" is not "none soon".
- Snapshots of figures are append-only: they are the app's own point-in-time
  record, because the free plan has no history of fundamentals.
- The backtest covers the timing part only; every check next to a buy rating
  says so.
- Without a key, or when Finnhub fails, the run completes with notices.

What Finnhub really does: 60 calls a minute; the market-wide earnings
calendar is capped at 1,500 entries (dropping the nearest dates), lists one
share class per company and has gaps (about 60 of 1,502 stocks without a
date); news stops at about 250 items per call and is matched loosely by
ticker (a Litecoin headline under LTC Properties); a wrong key answers 401, a
symbol outside the plan 403; for a loss `peTTM` is null and `epsTTM` negative.

Real data (2026-12-23): all 1,502 stocks downloaded in 54 minutes, none
failed. 1,037 have nine figures, 446 seven or eight, 19 six or fewer; 7 have
fewer than five (2 of them rated stocks). Quality: median 51, half between 41
and 59, range 5.5 to 80.6 after the minimum. 162 companies make a loss
(median quality 31 against 53). Top 20: 15 of 20 stay in each rating; HNI
falls from 1st to 19th and 16th, LTC is first in both.

Verified: 717 Python tests and 124 web tests pass; no test calls the network.
Two quality ratings and two buy ratings recomputed by hand; over all 1,320
stocks the two parts add up to the buy rating. The lead looked at the real
data at 1600 x 900 (table, rating lines, quality table, earnings, news). The
key was searched for in every file and commit: not present.

Known weaknesses:

- Extreme figures from tiny bases (earnings surprise against an estimate
  near zero, growth from a tiny base) score near 100 or 0; ranking limits but
  does not remove their effect.
- The free cash flow sign has two values and puts large banks near the
  bottom of Financials.
- Earnings growth is missing when earnings changed sign.
- A timing-only stock competes with its timing rating alone, which is an
  advantage at the top of the list (2 rated stocks today, both near the
  bottom).
- The EARN tag was seen only with made-up dates: no real stock reported
  within 5 sessions of the scan date.
- News matching by ticker is loose; this matters for stage 5.
- The refresh inside a real "Run scan" from the app has run only with fake
  sources; the real download ran through `company update`.

## Stage 5: written explanations (done, sample explanations only)

Pull requests 12 (engine), 13 (screens) and 14 (invalidation level fix).

What exists:

- `stock_scanner/invalidation.py`: the invalidation level of every rated stock,
  from the values a scan row already holds. Candidates: the lowest low since the
  latest swing low (always), the breakout level (B1 or B3 active), the 50-day
  average (P1 active), the 20-day average (P2 active). The highest one strictly
  below the close wins. On the scan of 2026-12-21: 1,252 stocks from the lowest
  low, 41 and 20 from the averages, 7 from a breakout level, none without a
  level. Median distance 5.5% below the close, 16.6% at the 90th percentile.
- `stock_scanner/explain/`: one input document per stock (about 28,000
  characters; deterministic, its SHA-256 is the fingerprint), the base rate (same
  active signal groups, regime "all"; all stock-days when there are too few), the
  instructions (`PROMPT_VERSION` "1", a test pins the text), the answer schema,
  the checks in code, the sample model (default), the Claude adapter, the cost
  and the run. The model cites news by id; code turns ids into links.
- Backtest figures in the document are given for all days and for today's market
  regime only. Figures with too few cases are left out.
- `storage/explanation_store.py`: append-only table with input, answer or
  failure, effort, tokens and cost. Database version 8.
- A stored explanation is reused when ticker, scan date, provider, model, effort,
  prompt version and fingerprint are equal. New news or new figures give a new
  fingerprint and so a new explanation.
- Daily limit `[explain] max_cost_per_day_usd = 2.0` (UTC day; failed answers
  count; checked before each stock, so a day can go over by one stock).
- Models in the settings: Claude Sonnet 5.6 (default), Claude Haiku 5.5, Claude
  Opus 5.6, with prices per million tokens from the list of 2026-12-10. Opus 5.6
  needs a Console organization with the standard 30-day data retention.
- Pipeline: last phase "Writing explanations", for the top stocks of each rating
  (`[company.enrich] top`, the brief's one number for news and explanations).
- Commands: `explain run`, `explain show`, `explain status`, `scan run
  --no-explain`. No command-line switch selects the real provider.
- API: `/api/stocks/{ticker}/explanation` (states written, failed, none),
  `invalidation` and an `explanation` summary on scan rows, a sentence about the
  explanations on the run status, names in `/api/meta`.
- Screens: under the buy ratings the invalidation level of every stock and the
  block "Why this rating" and "Outlook" (outlook beside its base rate); the texts
  on company quality, what to expect and the news stand in the sections with
  their data; a tag `AI` or `SAMPLE` in the table and the filter "With
  explanation".

Verified:

- 893 Python tests and 141 web tests pass; ruff, ESLint, Prettier, the type
  check and the build are clean.
- On the real database: `scan run --no-update` ran the whole pipeline with the
  new phase in about 50 seconds (22 sample explanations, cost 0; a second
  `explain run` reused all 22). The lead looked at the app at 1600x900 (LTC with
  a sample explanation, the tags, the texts in their sections; no console
  errors); the implementing agent also at 1280x800, light and dark.
- The new indicator adds about 0.6 s to a run; the look-ahead proof covers it.
- `/api/scan/latest`: median 253 ms before and after.

Not verified (needs a real answer from the model, which the user has not allowed
yet):

- Whether the API accepts the request and the JSON schema (`$ref`, `anyOf` with
  null), the stop reasons, the request id, whether 16,000 output tokens are
  enough with thinking, the model ids and prices.
- Token counts and the real cost. Estimated before the build at about 1 USD a
  day on Sonnet 5.6; the documents turned out somewhat larger than assumed, so
  expect 1.00 to 1.30 USD until measured.
- The quality of the texts and the resistance to instructions hidden in news.
- An explanation by the real model, a non-zero news adjustment, news claims and
  the failed state on the screens (seen in tests with fake data only).

Left out on purpose: prompt caching and the server-side fallback to another
model after a refusal (neither can be tried without a real call; a refusal is
stored as a failed explanation), the history of earlier entries in the input
(stage 6 fills `history`), on-demand explanations and the "More" button (stages
7 and 8), the long-term context (not built yet).

## Stage 6: history log, outcomes and track record (done)

Pull requests 15 (engine) and 16 (screens).

What exists:

- `stock_scanner/history/` and `storage/history_store.py`: the log. One
  self-contained snapshot per assessed stock and run (close, ratings with base,
  news adjustment and final apart, signals, invalidation level, market
  conditions, the headlines of that day, the full explanation, who wrote it, the
  base rates shown). Rows for every top stock and for every stock that was in a
  top group during the last 60 sessions (`[history] track_sessions`). No row
  when nothing changed. Database version 9.
- Append-only by the database: triggers refuse UPDATE, DELETE and
  `INSERT OR REPLACE` on the log and on the outcomes.
- Outcomes in their own table: return from the close of the scan date to the
  close 5, 20 and 60 sessions later, on adjusted prices as in the backtest.
  Stored only once the target session has a bar; marked unavailable with a
  reason after 10 further sessions without a price (`give_up_sessions`).
- The explanation input has `history`: the five newest earlier entries of the
  stock, from earlier scan dates only, with outcomes known by then; samples
  marked. `PROMPT_VERSION` is "2".
- `stock_scanner/track_record/`: which outlooks count and the figures. Samples
  never count for a model. Of several outlooks of a stock for one scan date by
  one model the earliest counts. An outlook logged at or after the close of the
  first session after its scan date is "logged late" and never counts
  (`late_after_sessions`); the base rate alone is not subject to that. Figures:
  cases, direction right, mean stated probability, Brier score, calibration in
  bands of 10 points, each beside the base rate alone on the same outlooks; the
  base rate alone on every logged explanation; the news adjustment (results by
  direction, and the rank correlation of the return with base and final rating).
  Figures from fewer than 30 cases are shown and marked, not hidden.
- Pipeline: "Filling in what happened since" before the explanations (so that a
  second run of a day does not change their input), "Recording the history"
  last. The price update also covers logged stocks that wait for an outcome but
  have left the preset.
- Commands: `history log`, `history show`, `history status`, `track show`.
- API: `/api/track-record`, `/api/history/outlooks`, `/api/stocks/{ticker}/history`.
- Screens: the page "Track record" (status, AI model against the base rate,
  calibration, base rate alone, news adjustment, logged outlooks, notes) and the
  section "History" in the details of a stock. Empty sections say what is
  missing and when the first result can appear.

Verified:

- 1,001 Python tests and 165 web tests pass; ruff, ESLint, Prettier, the type
  check and the build are clean.
- The brief's checks: UPDATE and DELETE through raw SQL are refused (tests, and
  tried by the lead on the real database); an outcome does not exist the day
  before its target session and exists once the bar is there.
- Outcomes on real prices across splits (PEGA, HON, DD) equal the ratio of the
  adjusted closes.
- On the real database: `scan run --no-update` with both new phases took 57
  seconds; 44 sample entries are logged for the scan of 2026-12-21 (two runs,
  prompt versions 1 and 2). The lead looked at the Track record page in its real,
  empty state and at the History section of LTC; no console errors. The
  implementing agent saw the page with figures on an invented scratch database
  that was deleted afterwards.

Not verified:

- A real outcome in the real log (first possible after the close of 2026-12-29;
  20 sessions: 2027-01-21; 60 sessions: 2027-03-19) and the page refreshing after
  such a run.
- Outlooks of a real model, timely or late; tracked stocks; the unavailable
  state; the extra price download against Yahoo: tests only.

## Stage 7: the stock check on demand (done, sample texts only)

Pull requests 17 (engine) and 18 (API and screen).

What exists:

- `stock_scanner/check/`: the check of one stock. `reaction.py` measures per news
  session of the last 14 days the move from the close before the session to its
  close and the move over the 3 sessions after it, for the stock and SPY with
  the difference, and the volume against the mean of the 20 sessions before.
  `run.py` downloads prices (stock and SPY), news, earnings date and old
  figures, fetches the latest price, rates the stock as of its last closed
  session with the functions of the scan, and asks the writer.
- The answer is an explanation plus what happened (topics citing news by id),
  how the price reacted (statements naming their sessions) and what to watch.
  Own instructions (`CHECK_PROMPT_VERSION` "1", pinned by a hash), checks on the
  answer and a sample writer.
- Any ticker the price source knows. A stock that fails the filters, or whose
  prices are more than 5 sessions old, gets the news and the figures with the
  reasons; no model is called and nothing is logged.
- Table `checks` (database version 10), append-only. Reuse for 4 hours while the
  last closed session is the same; refresh keeps the stored answer when the
  input is identical. Own cost limit per day (1 USD).
- Every newly written check is a row of the history log with the source "check
  on demand", with its three parts and the reaction figures.
- `locks.py`: one check at a time; a check that must download is refused while
  the pipeline runs.
- Finnhub news is fetched in pieces: an answer is cut off at about 250 items (249
  and 247 were seen), so an answer of 200 or more counts as full and the older
  days are asked for again, also past a single day that fills an answer. What may
  be missing is reported (`NewsGap`) in the check, to the model and in the daily
  run's notice.
- Commands `check run` and `check show`. API `GET` and `POST
  /api/stocks/{ticker}/check`; only the POST starts a check and it needs a JSON
  body. Screen: a ticker box with "Check stock" in the header of every page, the
  page `/check/TICKER`, a "Check stock" button in the details of a stock, and a
  "CHECK" mark in the two history lists.

Verified:

- 1,127 Python tests and 197 web tests pass; ruff, ESLint, Prettier, the type
  check and the build are clean.
- The brief's check (reaction figures against a hand calculation): LTC on
  2026-12-18 and EAT on 2026-12-16 by the implementing agent from the raw rows
  of the price cache, AAPL on 2026-12-18 by the lead independently. All match.
- 40 random stocks rated alone match the stored scan exactly.
- On the real database with real Yahoo and Finnhub downloads (lead): AAPL, ASML
  (outside the preset) and NVDA checked in 7 to 10 seconds; reuse, refresh
  without change, unknown ticker, the history row. AAPL covers 11 sessions with
  693 items, NVDA 11 sessions with a notice about two days that may be
  incomplete.
- In the browser (lead, 1600 and 1280 px): a check of NVDA from the header box,
  the stored check of AAPL after a reload (only a GET in the network log), the
  CHECK marks on the Track record page; no console errors. The implementing agent
  also saw LTC, EAT, an excluded stock, an unknown ticker, light and dark.

Not verified:

- The real Claude API with the check's schema, and real text.
- The latest price while the market is open (fakes only).
- The refusal while a real pipeline runs, and the states "not written" and
  "failed", in the browser (tests only).

## Stage 8: the stock details panel (done)

Pull requests 19 (profiles and API) and 20 (the panel).

What exists:

- Company profiles from Yahoo behind `company/profile_provider.py`
  (`yahoo_profile.py` is the adapter), stored append-only (database version
  11), refreshed when missing or 7 days old: in `company update`, in a check for
  its one stock, and as the last phase of the pipeline, during which checks are
  allowed. No Finnhub key is needed for them.
- `company/summary.py` cuts the description to its first two sentences (one if
  two are longer than 400 characters) and derives the size class from the
  market value. The "Sector" fact is the member list's sector.
- `assessment.py`: the text shown for a stock of a scan is the one written last
  among the daily explanation of that date and checks as of that date or later.
- The panel opens with three short sections: Company (summary, facts, website,
  source), Why this rating (reasoning, news adjustment, invalidation level, with
  the date of the data and the time and writer of the text once), Outlook (beside
  the base rate). The longer material follows: ratings, risks, chart, breakdown,
  quality, earnings, news, similar cases, history, indicator values.
- A stock without a text shows "Write assessment", which runs the check of stage
  7 in place; opening the details never starts it. A text from a check of a later
  date says so and links to the check.
- A "More" button at the end of every row of both tables; excluded stocks have
  details (company, why excluded, chart, news, history, the check button) with
  their own place in the URL (`?view=excluded&stock=XXX`).
- The check page shows the Company section too.

Verified:

- 1,218 Python tests and 219 web tests pass; ruff, ESLint, Prettier, the type
  check and the build are clean.
- The first download of all profiles on the real database (lead, 2026-12-24):
  1,496 fetched in 2,427 seconds, none failed; 1,502 stocks have a profile, 1,501
  a description, 2 no market value in USD.
- In the browser on the real database at 1600x900 (lead): LTC (daily sample), NVDA
  (text from a check as of a later date, with mark, sentence and link), MSFT
  ("Write assessment" wrote the text in place in about 12 seconds while the
  profile download ran in another process; the row's tag appeared), the excluded
  AAT; no console errors. The implementing agent also saw 1280x800, light and
  dark, a refused check, and scrolling through the long table.
- Summaries of 19 varied companies read by the lead: no sentence cut wrongly.

Not verified:

- Text of a real model, and whether the heights reserved for it fit.
- The states "not written" and "failed" in the panel in the browser (tests only).
- A check on demand beside a real pipeline run in its profile phase (fakes, and
  beside `company update` in another process).

## Added by the user after the brief

### Alerts for held stocks (requested 2026-12-23; build as stage 9b, right after Portfolio)

The user wants an "Alerts" section. Clicking it shows worrying developments for
stocks the user currently holds: something bad is happening, or the signals for
a held stock have turned bad. Each alert includes a suggested action (take a
precaution, reduce, sell, or keep watching).

Planned shape (to confirm with the user when the stage starts):

- Where: an "Alerts" entry in the header with a count badge, opening an alerts
  view; the same marks on the rows of My portfolio.
- Triggers, all computed in code from data the app already has: close below the
  invalidation level stored at purchase; uptrend or weekly uptrend lost; close
  below the 50-day or 200-day average; rating fell sharply since purchase or
  over the last 5 sessions; a large one-day fall on high volume; weaker than
  the index over the holding period; negative news adjustment; earnings within
  5 sessions; market conditions turned down.
- Each alert: severity, what happened with the numbers and dates, what it meant
  historically where the backtest has it (with the number of cases), and a
  suggested action taken from a fixed, visible rule table (for example "closed
  below your invalidation level: the setup you bought is no longer valid;
  consider selling or setting a stop"). The AI may add a short explanation.
- Rules that apply: thresholds are settings; the suggested action is decision
  support and the view says it is not financial advice; no share counts or
  money amounts go to the AI API (it may only be told the stock is held and
  since when); alerts are logged so their usefulness can be measured later.
- Depends on: stage 2 (signals, ratings), stage 9 (positions and the purchase
  snapshot with its invalidation level). Better with stage 4 (news, earnings),
  stage 5 (AI text) and stage 6 (history log). Stage 9 can be moved earlier if
  the user wants alerts sooner.
- Open questions for the user at that point: which triggers and thresholds;
  whether to get a desktop notification after the daily run.

### Alerts: answers from the user and the design (2026-12-26)

Answers: all triggers, in three levels; plan events that are not bad news (sell
level reached, time limit passed) are included as a kind of their own; a desktop
notification only for new serious alerts; the number in the header counts alerts
that the user has not marked as seen.

Design decisions taken by the lead, fixed before the first run on real data:

- No AI model. An alert is computed in code from the portfolio, the newest scan
  and the cached prices. Alerts never reach the AI input: their levels come from
  the price paid. An alert links to the daily text of the stock.
- The registry of triggers (id, name, rule as a sentence with its numbers, level,
  kind, suggested action) lives in Python and reaches the screens through the
  API; the rule table is visible in the app.
- Levels. Serious, the setup or the plan is broken by its own rule: a close below
  the invalidation level stored at the purchase; the plan's stop-loss reached; a
  close below the moving exit level of a long-term plan; the uptrend (T1) lost
  since the purchase; a large one-day fall on high volume. Warning, the picture
  got worse: first close below the 50-day or the 200-day average since the
  purchase; the long trend (T4) lost since the purchase; the rating fell sharply
  since the purchase or over the last sessions; a warning sign that was not
  active at the purchase; a negative news adjustment by a model (a sample text
  never raises one). Notice, context: earnings within the sessions of the
  existing flag; weaker than the index since the purchase; market conditions
  fell below their limit (one alert for the portfolio, not one per stock). Plan
  events, their own kind: sell level reached, time limit passed.
- Warning signs stay display only: an alert shows one, with what followed it in
  the backtest (after every warning sign stocks rose more than average, with
  deeper drops; the alert says so). They still reach no rating, no model, no AI.
- Each alert has the date it happened on and the scan date it was first logged
  on. A condition alert is over when its condition ends; an event alert is
  current for `event_sessions`. The same trigger is not raised again for a
  position within `repeat_after_sessions`.
- Suggested actions are one of four fixed kinds (keep watching, take a
  precaution, consider reducing, consider selling), one per trigger, as decision
  support with the note that this is no financial advice.
- The alert log is append-only and lives in `data/portfolio.sqlite`, because its
  levels follow from the price paid; nothing of it goes into `data/app.sqlite`.
  "Seen" marks are stored apart from the log. The log shows what the price did
  after each alert, computed when read, so that the usefulness of each trigger
  can be judged later.
- Evaluated by the pipeline after the ratings and texts, by a command, and when
  a transaction of the stock is recorded, changed or deleted.
- Thresholds, all settings under `[alerts]`: rating fall since the purchase 25
  points, or 20 points over 5 sessions; large fall at least 5% and at least 2
  average true ranges, on at least 1.5 times the 50-day average volume; weaker
  than the index by 10 points after at least 20 sessions held; news adjustment
  of -5 or lower; market conditions below 40; `event_sessions` 5;
  `repeat_after_sessions` 10; `notify = "serious"`.
- The notification sits behind one small interface (macOS notification centre);
  tests use a fake.

### Alerts, the engine (pull request 33, 2026-12-26)

- `stock_scanner/alerts/`, `storage/alert_store.py`, `api/convert_alerts.py`;
  migration step 3 of `data/portfolio.sqlite`; the pipeline phase "Checking your
  stocks for alerts"; commands `alerts show | check | log | rules | seen`; the
  API under `/api/alerts`, and the current alerts of each position in
  `/api/portfolio`. A rule has three outcomes: raised, not raised, not checked
  (with the reason, for example a snapshot recorded after the fact).
- Corrections by the lead after the first run on real prices, made without
  looking at what prices did after any alert, and all three are faults of the
  first design, not thresholds moved towards a result: (1) only the event that
  ended a plan by the rules of its test raises an alert (the time limit passing
  after the stop-loss raised one before); (2) a fall of at least 10% on high
  volume always counts as a large fall (`large_fall_always`; a 22% fall of a
  volatile stock was only 1.67 average true ranges and did not count); (3) every
  large fall is an alert of its own, also within `repeat_after_sessions` of
  another.
- Trial by the subagent, on a copy of the real data: 60 random stocks that
  fitted a strategy on 2026-10-15, "bought" by their best strategy and checked
  on 2026-12-24 (SPY fell about 4%): 43 of 60 had a current serious alert
  (invalidation level broken 29, uptrend lost 29, stop-loss reached 22), 4.2
  current alerts per position, 5 positions with none. **`rating_fell` fired for
  40 of 60**: a rating includes entry signs that last days, so it falls when
  they pass. Left as fixed; the user is asked. Plan-event counts of that trial
  are from before correction (1).
- Checked by hand by the subagent from the raw bars: a large fall (SN,
  2026-12-22: -6.95%, 2.06 ranges, 1.55 times the volume), one correctly not
  raised, an exit level (ACIW), weaker than the index (ACIW). Times with 10
  positions: the phase 0.44 s, one stock after a changed record 59 ms, the
  unseen count 2 ms.
- By the lead: 1,697 Python and 348 web tests; `alerts check`, `show` and
  `rules` on the real data with the empty portfolio (its file backed up first);
  one real test notification sent through `MacNotifier` and accepted by the
  system (whether it appeared on the screen only the user can say).
- No real case, hand-made tests only: `news_negative` (only sample texts),
  `earnings_soon`, `market_turned_down`, and the "5 sessions earlier" half of
  `rating_fell` (the stored scans begin on 2026-12-21).

### Alerts, the screens (pull request 34, 2026-12-26)

- Decided by the user after the trial of the engine: "Rating fell sharply" is a
  notice, not a warning. The level stored with a logged alert stays as the record
  of its day; what is shown reads the level from the registry.
- `web/src/features/alerts/`: the Alerts page (current alerts grouped by stock,
  the alert for the whole market apart, filters by level and stock, "mark as
  seen" for one and for all, the rule table, the notes), its log (every alert
  with what the price did 5 and 20 sessions later, and figures per trigger,
  marked below 30 alerts), the count in the header with a triangle when a serious
  one is unseen, the marks on the Portfolio page, the section on the page of a
  position, a small icon on the held mark in the Scanner.
- Changed in the API on the way: the names of the levels in `/api/meta`; one
  form of every suggested action ("Take a precaution: decide at which price
  ..."); the past of a warning sign in one line (`sign_past_line`); reasons why
  a rule was not checked that hold for every stock are given once; whether a
  position is open.
- The header with six entries: the layout without the market sentence applies
  below 1500 px, the scan time is hidden below 1360 px.
- Verified by the lead: 1,700 Python and 383 web tests; the Alerts page, the log
  and the Portfolio page at 1600 px and 1280 px on the subagent's invented
  positions, served from its worktree; the empty state on the real data; a run
  on the real data with the alerts phase (97 s). Not seen in a browser by
  anybody: the position page in dark or at 1280 px. Tests only: a failed mark,
  the count refreshing after a real run.
- Incident during the review: the lead ran `alerts check` in the main checkout,
  which migrated `data/portfolio.sqlite` to version 3 while the app on port 8321
  still ran the older code; its Portfolio page answered with an error for about
  twenty minutes, until the app was restarted. No data was affected. Restart the
  app right after any migration of a file it has open.
- Known: API sentences write dates as 2026-12-01 while the screens write
  1 Dec 2026; a stock with many alerts makes a long block.

## Stage 10: learning from results (in progress)

Answer from the user (2026-12-26): a change of a weight is proposed only when
the live results (at least 20 cases) and the 10-year backtest point the same
way; a small step per month; the user approves or rejects.

How the brief's section fits the app of today, and the design decisions taken by
the lead, all fixed before anything is run on real data:

- The brief's group weights no longer exist. A "weight" is now the weight of a
  part of a strategy (`[strategies.*.components]`). Company quality and the news
  adjustment get figures but no proposal: the backtest knows no past company
  quality and cannot contain an AI model, so "both agree" can never hold.
- How a part did: among stock-days, the mean return at the first check horizon
  of its strategy where the part is on (its score at least 50) less where it is
  off. Live: the entries of the history log with a known outcome. Backtest: the
  same on the cases of the newest stored backtest's analysis, overall and per
  year.
- A proposal exists only if all hold: at least `min_cases` (20) live cases on
  each side; at least `min_dates` (10) scan dates with cases on both sides; the
  live difference, judged as the mean of the differences per scan date, is at
  least `min_clear` (2) times its standard error over these dates; it has the
  same sign as the backtest difference; the backtest difference has that sign in
  at least `min_good_years` (two thirds) of at least `min_years` (5) years.
  Then: raise or lower the weight by `weight_step` (0.25), never below
  `min_weight` (0.5) or above `max_weight` (3.0). At most one proposal per
  strategy and review, the part with the clearest live difference, and none for
  `review_days` after a change of that strategy. Everything else is shown with
  its figures and the reason why nothing is proposed. Only such a proposal is
  "actionable"; the API refuses the approval of anything else.
- The live cases are the logged stocks (top stocks, tracked and held ones), not
  the whole list: a part that is on for nearly all of them will lack "off" cases
  for a long time, and the review says so.
- Approved weights never edit the settings files. They are stored as versions in
  `data/app.sqlite`; one function gives the settings in effect, and every place
  that rates uses it. Each scan, backtest and log entry records the version of
  the weights it used. Stage 11 needs the untouched defaults as the control.
- Lessons: the monthly review summarises the scored outlooks of AI models by
  category (strategy, signal group, kind of news, sector, market conditions) and
  lists the largest misses, using only outcomes known on the date of the review.
  The model reads the summary and proposes at most three lessons; each must name
  a category of the summary, and the code takes the number of cases from the
  summary, never from the model's words. Under 20 cases a lesson is stored as
  not actionable. This is the third place with an AI model, after the
  explanations and the check, and it goes through `explain/` like them. With the
  sample provider no real lesson is proposed: marked sample lessons show the
  screen and cannot be approved.
- For "kind of news" the answer of the model gains one field from a fixed list.
- Approved lessons are versioned in `data/app.sqlite` (the record, append-only)
  and written to `data/lessons.md` for reading; each can be removed; a lesson
  whose pattern no longer holds in a later review is flagged.
- Calibration feedback: once a model has at least `min_scored` (30) scored
  outlooks, every explanation and check is given that model's own record per
  probability band with its numbers of cases, from outcomes known on the scan
  date, and the instructions say to take it into account. Samples never count.
- The history log records with every entry the versions of the weights and of
  the lessons and whether calibration feedback was given.
- A review is due `review_days` (30) after the last one that had a live case;
  the first as soon as the outcome of a logged stock is known. The daily run
  does its code part when due; a command and a button run it at any time. The
  model part runs only with a real provider and inside its own cost limit.
- No Claude API credit is spent in this stage: everything that needs the model
  is tested against fakes.

### The engine (done on 2026-12-26, pull request 35)

Built by a subagent in three rounds, reviewed by the lead: `stock_scanner/learning/`,
`storage/learning_store.py` (migration 17 of `data/app.sqlite`), `explain/guidance.py`,
`api/convert_learning.py`, the pipeline phase between the history log and the
alerts, the `learn` commands, `/api/learning...`. `PROMPT_VERSION` 5,
`CHECK_PROMPT_VERSION` 4, `LESSON_PROMPT_VERSION` 1.

Corrections of the lead's first rule, made before any review of real outcomes
(the real log has none) and without choosing a number by the trial replay. All
make a proposal harder to reach:

- First rule: any live difference with 20 cases a side counted. With 20 cases
  that is a coin flip. Now it has to be clear (`min_clear`).
- The uncertainty is measured over scan dates, not over cases: the stocks of one
  date share the move of the market, so thousands of cases of 13 dates are 13
  observations (`min_dates`).
- One proposal per strategy and review, and a pause per strategy: weights count
  only relative to the other parts of the strategy. Lowering all three
  short-term parts by one step would have raised the share of the part with
  weight 2 from 50% to 54%.
- A review without a live case no longer puts off the next one.

Verified: 1,843 Python tests, ruff, web type check, lint, 383 tests. The guard
test records every read of the part weights while changes are approved and fails
if a rating path reads a default. On the real data (backup
`data/backups/app-before-stage-10.sqlite`): migration 16 to 17, `scan run
--no-update --no-company` in 93 s, all 1,502 rows of the new scan equal those
of the scan before in ratings, best strategy, signals and quality; no review
was made (no outcome is known before 2026-12-29); weights and lessons at
version 0. The new prompt version changed the fingerprints, so this run wrote
the 42 sample texts again once and added 42 log entries for 2026-12-24 (327 in
all). The subagent compared old and new code on copies: 34 command outputs and
all stored scan rows, backtest lines and plan tests identical. In a trial replay
on a copy (13 weekly scans, today's company figures, sample texts: machinery,
not evidence) one approval changed the ratings of that strategy, the backtest
and the plan test, and its undo restored them exactly; the figures of one part
were recomputed by hand from the log and the price cache.

Not verified: anything with a real model (its lessons, whether it follows the
new sections of the instructions, the cost, whether the API accepts the lessons
schema).

Open points for the user:

- With daily scans, 10 scan dates in a row cover almost the same sessions, so
  the uncertainty is still understated, most of all at 20 and 60 sessions. A
  note says so on every display. Counting only dates one horizon apart would be
  exact but would make a long-term proposal take years. Every change needs the
  user's approval and moves a weight by 0.25.
- In the backtest 8 of the 10 parts did worse where they were on than where
  they were off. That is the same finding as the unconfirmed ratings of the
  Backtest page, seen per part.
- After an approval the alert "Rating fell" can compare ratings made with
  different weights; a note says so.
- Live returns run from the close of the scan date, those of the backtest from
  the next open.

### The screens (done on 2026-12-26, pull request 36)

Built by a subagent, reviewed by the lead: the page "Learning" (`/learning`,
between Track record and Chance model) in `web/src/features/learning/`, with
the number of proposals waiting for a decision beside its navigation entry.
Sections: what is in effect and "Review now"; proposals waiting for a
decision (the only place with "Approve" and "Reject", and only where the API
says a proposal waits); the newest review with the figures and the verdict of
every part; the news adjustment; the scored outlooks by category; proposals
that cannot be approved, with the reason and no button; the weights with their
changes and "Take back"; the lessons in use with "Remove"; what the model is
told about its record; the notes. An approval, an undo and a removal ask once;
a rejection does not. The API gained the texts of the page, the questions, the
evidence of a proposal, marks for few cases and few dates, and
`review_running`; a second review while one runs is refused (409).

The header with seven entries: the market sentence now shows from 1700 px on
(1500 before), the scan time from 1450 px (1360), during a scan from 1950 px
(1800), the date of the prices during a scan from 1750 px (1600). At 1600 px
the market number shows without its sentence.

Verified: 1,847 Python tests, ruff, web type check, lint, 404 tests, build
without warnings. The stage's check has a test for a weight proposal, a lesson
and a sample lesson: none has a button. The lead looked at the page with trial
data from the subagent's worktree at 1600 and 1280 px, light and dark,
approved a trial lesson (question, sentence afterwards, count gone, console
clean), and at the empty state in the real app.

Not seen in a browser, only in tests: a refused decision, removing a lesson,
the flag of a lesson, a filled table of the model's record, a review started
from the page on real data (it would count as a manual review).

Notes: a decision changes no stored rating; ratings change with the next scan
run, but a check on demand uses an approved weight at once, so its rating can
differ from the list until then (the questions say so). A review works with
the weights read at its start.

## After stage 10: navigation in a sidebar (done on 2026-12-27)

Asked for by the user on 2026-12-27, as the answer to the market sentence that
no longer fitted into the header: "the header navigation can go in a sidebar on
the left side (a list, one item under another)".

- Decided by the lead: icons with names; a button collapses the sidebar to a
  strip of icons; the choice is kept in the browser; without a choice it is
  expanded from 1600 px and collapsed below. The title of the app moved into
  the sidebar.
- The header gives way by its own width (container queries, `headerRoom.ts`),
  so the state of the sidebar needs no rule. To fit the whole market sentence
  and both dates at 1600 px with the sidebar expanded, the sentence and the
  dates are 12 px instead of 13 px, the gaps 8 px, the ticker box 4 rem, and
  "(your time)" shows from a header width of 1480 px.
- The wide layout of the Backtest table starts at a container width of 1152 px
  (1024 before), because signal names ran into "Cases" at 1280 px with the
  sidebar expanded.
- Verified: web type check, lint, 419 tests, build without warnings; 1,847
  Python tests. The lead looked at the real app: 1600 px dark, expanded (whole
  sentence, 642 px, header on one row) and collapsed; 1280 px light, collapsed,
  Learning page (sentence cut to 495 px, one row); 1600 px light, Backtest; no
  horizontal scrollbar, console clean. The subagent measured all seven pages at
  1600 expanded and 1280 in both states.
- Not verified: the header during a real scan (faked status only); the widths
  1010 px and 850 px were raised after the last measurement and matter only
  below 1280 px; the pages of a position and of a check, and Learning with a
  stored review, were not looked at with the sidebar.
- Known: at 1280 px with the sidebar expanded and the details open, company
  names in the Scanner table are almost cut off (the sidebar is collapsed by
  default at that width); the placeholder "Ticker or name" is slightly cut.

Asked for by the user on 2026-12-27, after the sidebar: "when the sidebar is
expanded and the labels show, each nav item should also have an info icon that
shows a tooltip on hover with more info about it" (pull request 38).

- Each section has a description in `sections.ts`, written by the lead. In the
  expanded sidebar an info icon at the end of each entry shows it on hover and
  on keyboard focus; the icon is a button beside the link, not inside it, and a
  click on it does not navigate. Collapsed, there is no icon and the tooltip of
  an entry shows the description under the name (decided by the lead).
- Verified: web type check, lint, 423 tests, build; 1,847 Python tests. The
  lead looked at the real app at 1600 px dark: the collapsed tooltip of "Chance
  model", the seven icons in one column, the tooltip of "Scanner", the header
  unchanged (whole sentence, one row), console clean.
- Not verified: a real mouse or touch (the pointer was simulated); the
  Learning entry with a count beside the icon was seen in tests only.

The lead's recommendation on the open points of stage 8c (2026-12-27), not yet
answered by the user: change nothing now. (1) The medium-term stop: the entry
has no edge yet (the same purchases just held returned +2.68% over 60 sessions,
purchases by the same rules in any stock +6.11%), so a wider stop would polish
a plan built on it, and a new number after the result would be tuning; it
belongs to the user's idea of searching for a winning pattern. (2) 39 to 42
explained stocks: leave until a real model is on; then a separate setting for
how many stocks get an explanation, starting at about 20, while the log keeps
its stocks. (3) Many short-term ratings of 100: leave; a finer rating would
look more precise without being more true.

## Known issues and notes for later stages

- Yahoo publishes the newest session late. On 2026-12-23 at 13:30 UTC, more
  than 16 hours after the close, the 22 Dec bar still had no close for 1,499 of
  1,504 tickers. The updater skips such bars, reports the tickers as "behind"
  and asks again on the next run. Stage 2 must define the scan date as the
  newest session that the data really covers, not the calendar's latest closed
  session, and the daily run (see "Automatic updates of the list") needs a
  later retry when tickers are behind.
- Some tickers have unusable data at Yahoo. Six index members return a single
  bar (HLX, ITGR, PCRX, DV, HZO, IRDM), MKTX returns two, OGN stops on 10 Dec.
  `prices status` lists them as stale or thin. The universe filter "at least
  250 sessions of history" will drop them in stage 2; stage 2 must also drop
  tickers whose newest bar is older than the scan date.
- Zero-volume bars: about 5,000 rows outside `^VIX`, mostly 2017 to 2021 for a
  few tickers (IVT, SW, FERG and others), from before their current listing.
  The backtest in stage 3 must apply the liquidity filter on each past date so
  these periods are excluded.
- `^VIX` has bars on a few NYSE holidays. Align it to stock sessions when it is
  used.
- A ticker whose refetch is refused (shorter history than the cache) fails on
  every run until its cached rows are removed by hand. There is no command for
  that yet.
- A ticker first downloaded with a truncated history keeps it; nothing asks for
  the full history again later.
- Nasdaq-100 uses ICB sector names and the other lists use GICS. Sectors will
  come from the company profile data in stage 4.
- The Russell 1000 list on Wikipedia lacks six S&P 500 names (ERIE, NXPI, SKYD,
  STX, TEL, VYLR). The preset is kept; it is not the default.
- Yahoo failures are read from yfinance's log messages, because
  `yfinance.download` does not raise per ticker. A new yfinance version could
  change that format; `uv.lock` pins 1.9.0 and a test covers the format.
- `load_many` for the whole universe takes about 7 seconds. Fine for a daily
  run; revisit if the scan or backtest needs it faster.
- No continuous integration yet. The GitHub token on this machine lacks the
  `workflow` scope, which is needed to push a workflow file.
- The GitHub repository is public.
- Explanations (stage 5): the base rate is measured from the next open, the
  outlook from today's close; the screens say so. Stage 6 scores outlooks from
  the close.
- A stored explanation keeps the base ratings it was written for. If a date is
  scanned again with new company figures and the stock has left the top group,
  its older explanation stays, and its "base" can differ from the row's rating.
- Scans stored before pull request 14 have no "lowest low since the swing low",
  so their invalidation level comes from the other candidates or is missing.
- The chart still draws the plain swing low; the invalidation level is not drawn
  on it. Decide in stage 8 or 14 whether to mark it.
- Very distant invalidation levels (more than 16% below the close for one stock
  in ten) say little; a limit would be a new rule to ask the user about.
- News is matched by ticker only (a Litecoin headline under LTC Properties). The
  instructions tell the model to ignore such items; untested without real calls.
- The details panel reserves 440 px for the explanation while it loads; a longer
  real text can still move the chart a little.
- History log (stage 6): the first two rows of every stock for 2026-12-21 are
  samples logged on 2026-12-23 UTC, two days after the scan. They can never count
  for a model; their base rates count.
- `/api/history/outlooks` loads all explained entries (9 ms with 44). Once the
  log has thousands of rows it needs a cursor on scan date and log id.
- The base rate's "below" share includes past returns of exactly zero, while a
  zero return makes neither direction come true. The effect is very small.
- The Track record page is long, with the list of logged outlooks at the bottom;
  at 1280 px its rows take two lines.
- Below 1400 px the header hides the progress bar of a running scan (its words
  stay) to make room for the third navigation item.
- Stock check (stage 7): the rating takes about 5 seconds of a check because the
  bars of the whole preset are loaded to rank relative strength.
- In a history-log row of a check, `explanation_id` holds the id of the check.
- The file locks use `fcntl` (macOS and Linux). A check is refused while the
  pipeline runs, also during the long first download of company figures, until
  its last phase, the download of company profiles (since stage 8a).
- A day of news with 200 to 249 items that is in fact complete is reported as
  possibly incomplete. Which reaction rows are affected is not marked on the
  screen, only named in the notice (UTC days).
- With many full days the 30-day enrichment of a top stock ends after 20
  requests with a gap and keeps about the newest 20 days.
- A stock outside every member list has its ticker as name and no sector, so its
  quality is ranked against the whole preset. Sector names differ between the
  S&P lists and the Nasdaq list ("Information Technology" and "Technology").
- The sentence about an unknown ticker ends with the price source's raw text.
- A "not written" check is not stored: after a reload the older check or none is
  shown. Reloading during a check loses the loading state.
- While a scan runs, the header hides "Scanned ..." below 1400 px; at 1280 px
  about 11 px are left, so a longer phase name would overflow.
- Details panel (stage 8): the sample writer repeats the invalidation sentence,
  so a sample from a check says the level twice.
- After a check the chart can show later sessions than the scan beside it.
- All profiles were downloaded on one day, so they all fall due together a week
  later and the pipeline's last phase then takes about 40 minutes.
- Nothing prevents two pipeline runs from the command line at the same time; both
  would download the profiles that are due.
- With the panel open at 1600 px the "More" column shortens company names in rows
  with a tag; the full name is in the tooltip.
- Yahoo's sector of a company is stored but shown only for a stock in no member
  list; the lists disagree among themselves (Nasdaq "Technology", S&P
  "Information Technology").
