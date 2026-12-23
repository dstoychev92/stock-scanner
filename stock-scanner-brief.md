# Stock scanner: project brief

Handoff from a planning chat. Read this fully before writing code. Build one stage at a time and stop after each stage for review.

## Goal

A personal desktop tool that scans many stocks once a day and lists the ones that are (a) a good company to buy and (b) at a good moment to buy. For each candidate it shows why it qualifies now, what to expect, and what would invalidate the setup. It needs a clean, simple UI.

The output is a list of candidates with evidence for the user's own research. It is not a prediction engine and must not present itself as one.

## Decisions still open (ask the user before stage 1)

1. Market: US only, or Europe too? (The free news source below covers US stocks only.)
2. Holding period: days to weeks, or months to years? This sets the backtest windows and the signal weights.
3. Universe size: S&P 500, or a wider list of about 1,500 liquid US stocks?

Suggested defaults if the user has no preference: US only, S&P 500, holding period of weeks.

## Architecture

Five steps, run once a day after the US market closes:

1. Scan (plain code): download daily prices, compute signals, give every stock a buy rating from 0 to 100.
2. Enrich: for the top 20 by rating, fetch the next earnings date and recent news. (Fundamentals are fetched weekly for all stocks.)
3. Backtest statistics: for each signal, what happened after past occurrences.
4. Explain (Claude API): write the reasoning for the top 20 only.
5. UI: ranked table plus a detail view per stock.

Do not use an AI model in steps 1 to 3. Signals and statistics are computed in code so they are exact and repeatable.

Two further parts sit beside the daily run:

- History log: every day's candidates, what the model said about them, and what the price did afterwards.
- On-demand stock check: the user picks any ticker and gets a fresh summary of recent news, how the price reacted, and an outlook.

"Top 20" is a setting (default 20), not a fixed number.

## Tech stack

- Python 3.11+, pandas, numpy.
- Storage: local SQLite or Parquet cache for prices, so each run downloads only new days.
- UI: Streamlit with Plotly charts. Keep the UI layer separate from the scan logic.
- API keys in a `.env` file that is listed in `.gitignore`. Never hard-code keys.
- Tests with pytest for every signal function.

## Data sources

| Need | Source | Limits |
|---|---|---|
| Daily prices (10 years) | yfinance | Unofficial, no key. Yahoo rate-limits and sometimes blocks. Download in batches, retry with backoff, cache locally. |
| News, earnings dates, basic fundamentals | Finnhub free plan | About 60 calls per minute, one year of company news, US stocks only. Do not use it for price history. |
| Explanations and stock checks | Anthropic API | Paid per use. Called for the top candidates of the daily run and for each on-demand check. Start with Claude Sonnet 5.6. Keep the model name in the config file and the call behind one function so the model can be changed in one place. |

Check current limits in each provider's documentation before relying on these numbers. Put the price source behind one small interface so it can be swapped for a paid end-of-day provider later.

## Universe filters

- Close price above 5 USD.
- Average daily traded value over 20 sessions above 20 million USD.
- At least 250 sessions of history.

## Signals (initial set, exact rules)

All rules use daily bars and adjusted closes. "Swing low/high" means a bar whose low/high is the lowest/highest of the 5 bars on each side.

Trend
- T1 Uptrend: close > SMA50 > SMA200, and SMA200 is higher than it was 20 sessions ago.
- T2 Golden cross: SMA50 crossed above SMA200 within the last 10 sessions.
- T3 Structure turn: the latest swing low is above the previous swing low, and the close is above the latest swing high.

Breakout
- B1 Breakout: close is above the highest close of the previous 50 sessions, and volume is at least 1.5 times the 20-session average.
- B2 New 52-week closing high.
- B3 Retest: B1 fired 3 to 15 sessions ago; since then the low came within 2% of the breakout level; no close more than 2% below that level; today's close is above yesterday's high.

Pullback in an uptrend
- P1 T1 is true; the low was within 2% of SMA50 in the last 3 sessions; today's close is above yesterday's high.
- P2 Same as P1 with SMA20.

Momentum
- M1 RSI(14) crossed above 30 within the last 3 sessions.
- M2 Bullish divergence: within 60 sessions, the latest swing low in price is below the previous one while RSI at the latest swing low is higher.
- M3 MACD(12,26,9) line crossed above its signal line within the last 3 sessions. Record whether the cross happened above or below zero.

Volume
- V1 On-balance volume is at a 50-session high.
- V2 Volume on up days divided by volume on down days over 50 sessions is above 1.2.

Relative strength
- R1 The stock's 6-month return ranks in the top 20% of the universe, and its 3-month return is above SPY's.

Market and event flags (shown, not scored)
- MKT SPY close above its SMA200.
- EARN Earnings report within the next 5 sessions.

Not in the first version: Elliott waves, candlestick patterns, named chart patterns. They are subjective and hard to code reliably.

## Time horizons and long-term context

Different parts of the app look at different lengths of history. Keep these separate and label them in the UI.

- Timing signals: mostly the last few weeks to 12 months of daily prices. This is deliberate; a short-term entry signal does not get better with older data.
- Backtest statistics: the full stored price history (default 10 years, see settings), so the figures cover both rising and falling markets.
- News: as far back as the news source allows (one year on the free plan), plus everything the app's own history log has collected since it started.
- Long-term context: computed for every stock from the full stored history, as described below.

Long-term context (computed in code, shown in the detail view, passed to the model):
- Returns over 1, 3, 5 and 10 years, next to the index over the same periods.
- Largest fall from a peak in the stored history, and the current distance from the all-time high in that history.
- Weekly trend: weekly close against the 40-week average, and whether that average is rising.
- Long-term levels: price zones that acted as major highs or lows on the weekly chart over the past 5 years, and how close today's price is to the nearest one above and below.
- Multi-year fundamentals where the data source provides them: revenue and earnings trend over 5 years, and today's valuation compared with the stock's own 5-year range.
- How long the stock has been listed, so that short histories are not over-read.

Use in the rating:
- Add one signal to the trend group: weekly uptrend (weekly close above a rising 40-week average).
- Add multi-year growth consistency and valuation against own history to the quality sub-rating when the data is available.
- Everything else in the long-term context is for display and for the model's reasoning, not for the rating.

Instructions for the model:
- Use the long-term context when it changes the picture, for example when today's breakout is also a break above a level that capped the price for three years, or when a strong short-term signal sits inside a five-year decline. Say which period each statement refers to.
- Do not pad the explanation with long-term figures that do not affect the conclusion.

Charts: the detail view offers 3 months, 1 year, 5 years and 10 years, with weekly bars for the longer ranges and the long-term levels marked.

Principle: each part of the app uses as much history as its question needs, up to the 10-year limit. Do not add fixed shorter cut-offs that would hide relevant history from the model.

## Company quality (whole universe, refreshed weekly)

Fundamentals change slowly, so fetch them for every stock in the universe once a week, spread out to stay inside the rate limit. They feed the quality sub-rating. News and earnings dates are still fetched daily for the top candidates only.

Use whichever of these the fundamentals endpoint returns, and show a missing value as missing:
revenue growth, earnings growth, operating margin, free cash flow sign, debt level, P/E compared with the sector median, most recent earnings surprise.

## Buy rating (0 to 100)

Every stock in the universe gets a buy rating from 0 to 100. Wherever this brief says "score", it means this rating.

How it is built:
- Timing sub-rating (0 to 100): from the signal groups (trend, breakout, pullback, momentum, volume, relative strength). Each group produces 0 to 100 from its own signals, and the sub-rating is the weighted average of the groups, so correlated signals inside one group do not count twice.
- Quality sub-rating (0 to 100): from the company fundamentals. Each metric is mapped to 0 to 100; missing metrics are left out and the UI shows how many were available.
- Buy rating = 0.6 x timing + 0.4 x quality. The weights live in the config file. If no fundamentals are available, show the timing sub-rating alone and mark it as such.

Rules:
- The rating answers one question: is today a good time to buy this stock? It describes the stock, not the market. The state of the market is shown separately (see "Market conditions").
- The base rating is computed in code only and exists for every stock. The main table sorts by it, so all stocks are comparable.
- News adjustment: for stocks that go through the AI step, the model may adjust the base rating by between -15 and +15 points based on the news, with a one-sentence reason and the headline it relies on. Show it as its own line ("Base 78, news -10: share offering announced, final 68"). Never merge it silently into the number. The history log stores base, adjustment and final separately, and the track record page reports whether the adjusted rating did better than the base rating.
- Use an absolute scale, not a rank within the day's list. The same number must mean the same thing on any day, so on a weak day there may be no stock above 70.
- The earnings flag is shown next to the rating and does not change it. Market conditions do not change it either.
- Start with equal group weights. Revise weights only from backtest results.
- Validation: in the backtest, split past ratings into bands (0-10, 10-20, and so on) and report forward returns per band. Higher bands should show better results. If they do not, the weights are wrong and must be revised before the rating is trusted.
- Store the rating in the history log every day. Show the change against 5 sessions ago beside the current value.
- Show the breakdown (both sub-ratings and each group's contribution) in the detail view. No hidden numbers.

Colour:
- 0 is red, 50 is yellow, 100 is green, with a continuous gradient between them.
- Implementation: HSL hue = rating x 1.2 degrees (0 = red, 60 = yellow, 120 = green), with fixed saturation and lightness.
- Display the rating as a coloured chip with the number inside, in text dark enough to read on yellow. Always show the number, never colour alone.

## Backtest statistics

For each signal and for the most frequent signal combinations, over 10 years:

- Entry at the next session's open after the signal.
- Forward returns after 5, 20 and 60 sessions.
- Report: number of cases, mean, median, share of positive cases, average largest drop inside the window.
- Report the same figures for a baseline (all days, same universe) and for SPY over the same windows. A signal is only useful if it beats the baseline.
- Hide statistics based on fewer than 30 cases.
- Use only data available on each past date. No look-ahead.
- Using today's index members inflates results because failed companies are missing. State this limitation in the UI.

## Explanation step

Input to the model: one JSON object per stock with the triggered signals, the indicator values, the backtest statistics, the fundamentals, and news headlines with dates and URLs.

The input also includes the stock's recent entries from the history log (previous scores, signals and assessments), so the model can describe what changed.

Output (structured JSON): why now, company quality, what to expect, outlook, risks, invalidation level, news summary.

Outlook format (must be scoreable):
- Direction, probability and horizon, for example "65% that the close in 20 sessions is above today's close".
- The matching base rate from the backtest is shown next to it in the UI.
- One or two sentences on why the model's probability differs from the base rate, or a statement that it sees no reason to differ.

Rules for the prompt:
- Use only numbers present in the input. Never state a price target.
- "What to expect" restates the backtest statistics in plain words, including the baseline comparison and the number of cases.
- The invalidation level is computed in code (for example the support or breakout level) and passed in.
- If there is no relevant news, say so.
- Every news claim carries its source link.

## Market conditions (global indicator)

One number from 0 to 100 for the market as a whole, using the same colour scale as the buy rating. It is secondary: a compact indicator in the header of every page, not a main view.

Built in code from:
- Index trend: SPY against its SMA50 and SMA200, and SMA50 against SMA200.
- Breadth: share of the universe above its SMA50, and above its SMA200.
- New 52-week highs against new 52-week lows in the universe.
- Volatility: the VIX level compared with its range over the past year (lower is better).

Display:
- The number as a coloured chip plus one line of plain text with the main figures (for example "62% of stocks above their 50-day average; index above its 200-day average").
- Clicking it opens the market outlook page (next section), which also shows the components and a one-year chart of the indicator.

Rules:
- It never changes any stock's rating.
- Pass it to the model as context for explanations and stock checks.
- In the backtest, also report each signal's results separately for days when the indicator was above 50 and below 50.

## Market outlook page

Opened by clicking the market conditions chip. It answers two questions: is this a good or a bad time for the market as a whole, and if it is bad, what does history say about how such periods ended.

Data: this page uses the long daily history of the index itself (S&P 500, as far back as the price source provides, which is several decades). This is the one exception to the 10-year limit. It is a single ticker, and ten years contain too few market declines to produce usable statistics. Individual stocks stay at 10 years.

1. Current state (computed in code):
- A plain label: uptrend, pullback (index 5 to 10% below its high), correction (10 to 20% below), or bear market (more than 20% below).
- Current distance from the high, and how many sessions the decline has lasted so far.
- The market conditions number and its components.

2. What history shows (computed in code, never estimated by the model):
- For past declines that reached at least the current depth: how many there were, how long they lasted from high to low, how long until the index was back at its previous high, and how much further they fell from the current depth. Show the median, the range, and the number of cases.
- A chart placing the current decline next to the past ones.
- Forward returns of the index 1, 3, 6 and 12 months after past days when the market conditions number was in the same band as today, with the number of cases.
- When the market is in an uptrend, show instead how long past uptrends continued and the forward returns from similar readings.

3. Signs of a turn (checklist, computed in code):
- The index closes back above its SMA50, and later its SMA200.
- The share of stocks above their SMA50 rises sharply from a low level.
- New 52-week lows fall away after a spike.
- The VIX falls back clearly from a spike.
- A strong up day on high volume a few sessions after a low.
For each item show whether it is active today, and the index's historical forward returns after that item appeared, with the number of cases.

4. AI summary (one call per day):
- A short reading of the three parts above plus the main market news of the day.
- A scoreable outlook for the index (direction, probability, horizon), logged and scored on the track record page like the stock outlooks.

Rules:
- Present history as ranges and frequencies, not as a date. The page must never state or imply a specific date for a recovery.
- Show the number of past cases next to every statistic, and mark anything based on fewer than 10 cases as weak evidence.
- State on the page that past declines varied widely in length, and that the statistics describe what happened before, not what will happen this time.

## Settings the user can change from the UI

A settings panel, with values saved to the config file. No code edits needed to widen the scan.

- Universe: presets (S&P 500; S&P 500 + 400 + 600; Nasdaq-100; Russell 1000) plus a custom list the user can paste or load from a CSV file. Keep the preset member lists as data files that can be refreshed, not hard-coded in the code.
- Liquidity filters: minimum price and minimum average traded value.
- History depth: how many years of daily prices to store (5 or 10, default 10). Ten years is the upper limit; the user considers more than that unnecessary.
- Number of top stocks that get news and a written explanation (default 20), and an optional minimum rating below which no explanation is written.
- Pinned stocks: tickers the user always wants explained, whatever their rating.

Rules:
- The main table always lists every scanned stock, sorted by rating. The "top" setting only controls how many get news and an AI explanation. Showing more rows costs nothing.
- Next to the "top" setting, show the estimated monthly API cost for the chosen value.
- When the universe grows, download the missing price history in the background with a progress indicator, and keep the app usable with the data already present.
- Changing the universe must not delete cached data or history-log rows for stocks that leave it.

## Automatic updates of the list

- The list is rebuilt on every daily run: all ratings are recomputed, so stocks enter and leave the top group on their own.
- Schedule the run once per day after the US market close, using the operating system's scheduler. The user is in Bulgaria, where the US close is late evening, so schedule by US Eastern time, not local time.
- On app start, if the last completed run is older than the latest closed session, run the update then.
- Do not update ratings during the trading day in the first version. The data is end-of-day, and the holding period does not need it.
- Show what changed since the previous run: "new" for stocks that entered the top group, "dropped" for those that left (kept visible for 5 sessions), and how many consecutive days each stock has been in the group.
- A stock that has just dropped out keeps its previous explanation, marked with its date, until it is explained again.

## History log and track record

Store one row per stock per day it was assessed (daily run or on-demand check):

- Date, ticker, price, score, triggered signals.
- The headlines available that day, with URLs and timestamps.
- The model's full output, including the outlook (direction, probability, horizon) and the base rate shown beside it.
- Which model produced it.

Rules:
- A stock that appeared in the top candidates stays tracked for 60 sessions after it drops off.
- Outcomes (price after 5, 20 and 60 sessions) are filled in automatically by the daily run.
- Never edit past rows. The log must show what was known and said at the time.

Track record page:
- For outlooks whose horizon has passed: how often the predicted direction was right, and a calibration table (for example, of all "60 to 70%" outlooks, what share came true).
- The same comparison for the backtest base rate alone, so the user can see whether the model adds anything beyond the signals.
- Show the number of cases. Do not draw conclusions from fewer than 30.

The model cannot be evaluated on past dates, because its training data includes what happened afterwards. Only outlooks logged going forward count.

## On-demand stock check

A "Check stock" action for any ticker, including ones outside the top candidates.

On click:
1. Fetch the latest quote and daily bars, and the news from the last 14 days. Recompute the signals.
2. In code, measure the reaction to each news day: return from the close before the news to the close after it, and over the next 3 sessions; the same figures for SPY; the difference between the two; volume compared with the 20-session average.
3. Pass the news, the reaction figures, the signals and the stock's history-log entries to the model.

Model output:
- What happened: the news grouped by topic, each item with its link.
- How the price reacted: using only the reaction figures supplied, and noting when the reaction contradicts the news (for example good results followed by a fall).
- Outlook in the scoreable format above.
- What to watch next and the invalidation level.

Rules:
- Say that a move "coincided with" a news item unless the link is clear. Several items on the same day, or a broad market move, make the cause uncertain.
- State the data time in the UI. Free quotes can be delayed, and the news source provides headlines and short summaries, not full articles.
- Cache a check for a few hours so repeated clicks do not call the API again. Offer a "refresh" option.
- Save every check to the history log so its outlook is scored later.

## Stock details panel ("More" button)

Every row in the table has a "More" button. It opens a panel with three short sections at the top, in this order:

1. Company: a summary of two or three sentences (what the company does, sector, size), written from the company profile data fetched for that stock. Fetch and cache the profile with the weekly fundamentals.
2. Why this rating: the AI's reasoning about the signals that are active today, the news adjustment if there is one, and what would invalidate the setup.
3. Outlook: the prediction in the scoreable format (direction, probability, horizon) next to the backtest base rate.

Rules:
- For stocks that already went through the AI step today, show the stored result immediately.
- For any other stock, the button runs the AI step for that stock on demand, shows a loading state, and caches the result for the day. It is the same call as "Check stock", so it is saved to the history log.
- Show the date and time of the data and of the AI output.
- Keep the three sections short. The longer material (chart, breakdown, statistics, news) sits below them in the detail view.

## Learning from results

The AI model itself cannot be retrained by this app. "Learning" here means the app feeds measured results back into its own settings and prompts. Three mechanisms, all based on the history log:

1. Calibration feedback: every AI call includes the model's own track record so far (for example "of your 60 to 70% outlooks, 52% came true over 48 cases"), with an instruction to take it into account.
2. Rating weights: once a month, recompute how each signal group and the news adjustment performed in live results and in the backtest, and propose new weights.
3. Lessons: once a month, the code summarises results by category (signal group, type of news, sector, market conditions) and lists the largest misses. The model reads this summary and proposes at most three lessons, each with the number of cases behind it (for example "news adjustments for analyst upgrades did not help in 27 cases; stop adjusting for them").

Safeguards, so that the app does not learn from noise:
- A single wrong outlook is not a mistake to learn from. A 65% outlook is expected to fail about one time in three. Only patterns count.
- No lesson or weight change without at least 20 supporting cases. State the case count next to every proposal.
- Nothing is applied automatically. The app shows each proposal with its evidence, and the user approves or rejects it.
- Limit each weight change to a small step per month.
- Approved lessons go into a versioned lessons file that is included in every AI prompt. The history log records which version produced each outlook, so the track record page can compare results before and after a change.
- Every lesson can be removed later, and a lesson whose pattern stops holding is flagged for review.
- Never use outcomes that were not yet known on the date of an outlook when reviewing that outlook's reasoning.

## Trained and untrained tracks

The app keeps two parallel sets of results so the user can see whether "learning from results" helps:

- Untrained: the original rating weights and the plain prompt. No calibration feedback, no lessons. This never changes and is the control.
- Trained: the currently approved weights, the calibration feedback and the lessons file.

How it works:
- Both tracks use the same prices, signals, fundamentals and news. Only the weights and the AI prompt differ.
- Each track has its own ratings, its own top group, its own AI explanations and outlooks. The history log stores the track name on every row.
- The UI has two tabs at the top, "Untrained" and "Trained", showing the same table layout for each track, plus a "Compare" view listing the stocks where the two tracks disagree most (rating difference, opposite outlook direction).
- The track record page shows both tracks side by side: hit rate, calibration, and the results of each track's top group.

Rules:
- Until the first weight change or lesson has been approved and calibration feedback has at least 30 scored outlooks, the tracks are identical. In that period run the AI step once, show the same results in both tabs, and say so in the Trained tab.
- Once the tracks differ, the AI step runs once per track for each explained stock. Show the effect on the estimated monthly API cost in settings, and offer a setting to pause the untrained track.
- Never copy anything learned into the untrained track.

## Portfolio (Buy button)

A record of what the user actually bought. The app does not connect to a broker and places no orders; it only records.

- Every row and the details panel have a "Buy" button. It opens a short form prefilled with the ticker, today's date and the latest price. Fields: date, price per share (editable, because the real fill price differs), number of shares or amount, fees, optional note.
- On saving, the app also stores a snapshot of what it showed at that moment: rating (base, news adjustment, final), active signals, outlook, invalidation level, market conditions, and which track the user was viewing.
- A "Sell" button on each position records a full or partial sale with date, price and fees.

Portfolio view (its own tab):
- Open positions: shares, average buy price, current price, value, unrealised profit or loss in money and in percent, days held, rating at purchase and rating now, the index's return over the same period, and whether the price has closed below the invalidation level stored at purchase.
- Closed positions: buy and sell details, realised profit or loss, holding period, and the same index comparison.
- Totals: invested amount, current value, unrealised and realised profit or loss, and the result compared with putting the same money into the index on the same dates.
- Clicking a position shows its purchase snapshot next to today's view.

Rules:
- Held stocks are pinned automatically: they are always rated, explained daily and kept in the history log while the position is open.
- Mark a held stock in the main table.
- Adjust share counts and buy prices for stock splits. Dividends are out of scope for the first version; say so in the view.
- Record amounts in the stock's trading currency. Currency conversion is out of scope for the first version.
- Portfolio data stays in the local database. Do not send share counts or money amounts to the AI API. The model may be told only that the stock is held and since when.
- Entries can be edited and deleted, with a confirmation before deleting.
- Offer export of the portfolio and its history to CSV.

## AI paper trading account

The AI manages its own account with simulated money, to show whether its predictions would have made a profit. Paper only: no broker connection, no real orders, ever.

Accounts:
- One account per track (untrained and trained), each starting with the same simulated cash (setting, default 100,000 USD) on the same date.
- Two reference accounts computed purely in code, with the same starting cash and date: (a) the index, bought and held; (b) a mechanical rule that holds the top stocks by base rating with equal weights and no AI. These show whether the AI adds anything beyond the market and beyond the rating itself.
- Completely separate from the user's own portfolio. Do not give the AI the user's holdings as input for its trading decisions.

Daily decision (one AI call per track, after the scan):
- Input: the account (cash, positions, entry prices, current stops, profit or loss), today's top group with ratings, explanations and outlooks, updates on held stocks, market conditions.
- Output (structured JSON), any number of: buy (ticker, size as a percentage of the account, stop-loss price, optional take-profit price, reason); sell (ticker, fraction, reason); change stop or take-profit (ticker, new level, reason); or no action with a reason.
- The AI is free to hold cash, to set or move stops, and to sell whenever it decides.

Integrity rules (the AI decides; the code executes and keeps the books):
- Decisions are made after the close using only data up to that close, and are saved with their reasoning before any fill is known.
- Market orders fill at the next session's opening price from the price data. The AI never chooses or reports its own fill price.
- Stops and take-profits are standing orders checked by code against each day's real high and low. A stop fills at the stop price, or at the open if the price opens beyond it. If a stop and a take-profit are both touched on the same day, assume the stop was hit first.
- Standing orders are evaluated for every session, including days when the app was not running; the app catches up from the price data on the next start. No new AI decisions are created for missed days.
- Apply a cost to every fill (setting, default 0.1% of the trade value) to cover fees and slippage.
- The code validates every action and rejects invalid ones with a logged reason: no spending more than the available cash, no short selling, no borrowing, a maximum share of the account per position (setting, default 10%), only stocks in the scanned universe that pass the liquidity filters.
- The ledger is append-only. Past decisions, fills and balances are never edited or deleted. All balances and returns are computed by code from the ledger and real prices; nothing the AI says about its own performance is used as a figure.
- Handle splits correctly. If a held stock stops trading, close the position at the last available price and mark it.
- Resetting an account archives it instead of deleting it, and the UI shows how many times each account has been reset.
- No simulation on past dates. The account only runs forward from its start date, because the model's training data includes past market outcomes.

Evaluation view:
- Value over time for both AI accounts and both reference accounts on one chart.
- Per account: total return, largest fall from a peak, number of trades, share of profitable trades, average gain and average loss, average share of the account invested.
- Full trade log with the reasoning recorded at decision time, open positions with their stops, and pending orders.
- Show the number of closed trades and the length of the period prominently, with a note that results from fewer than about 50 trades or from a period without a falling market do not show skill reliably.

Learning: the monthly review for the trained track also receives that account's trading statistics, under the same safeguards (patterns only, 20 cases, user approval).

## UI

- Tabs at the top: Untrained, Trained, Compare, My portfolio, AI portfolio, Track record.
- Header on every page: the market conditions chip, the time of the last run, and a search box with a "Check stock" button.
- Settings panel as described above.
- Track record page as described above.
- Main view: ranked table with ticker, name, sector, score, triggered signals, market and earnings flags, date of last scan. Filters by sector, signal group and minimum score. A "run scan" button.
- "More" button on every row: opens the stock details panel described in its own section.
- Detail view (below the three panel sections): price chart with moving averages, volume, and the relevant levels marked; rating breakdown; backtest statistics table; long-term context; fundamentals; news with links.
- A visible note that this is a research aid and not financial advice.

## Build stages

Stop after each stage and show the result.

1. Price download and cache for the universe. Check: a second run downloads only new days; failures are retried and logged.
2. Signals, score and a plain results table. Check: unit tests for every signal on hand-made price series.
3. Backtest statistics. Check: a test that proves no look-ahead (shifting future data does not change past signals).
4. Fundamentals, earnings dates and news for the top 20.
5. Explanation step with the Claude API, including the scoreable outlook.
6. History log, outcome filling and the track record page. Check: past rows are never modified; outcomes appear once the horizon has passed.
7. On-demand stock check. Check: the reaction figures match a hand calculation for two sample news days.
8. Stock details panel with the "More" button.
9. Portfolio: Buy and Sell forms, positions view, profit and loss, index comparison. Check: totals match a hand calculation for a sample with a partial sale and a stock split.
10. Learning from results: calibration feedback, monthly weight and lesson proposals with user approval. Check: a proposal with fewer than 20 cases is never shown as actionable.
11. Trained and untrained tracks with the Compare view. Check: nothing from the lessons file or the approved weights appears in an untrained prompt or rating.
12. AI paper trading account with the two reference accounts. Check: tests for next-open fills, a stop hit after a gap down, a stop and take-profit on the same day, a rejected over-budget order, catch-up after missed days, and proof that the ledger cannot be modified.
13. Market outlook page: state label, decline statistics from the long index history, turn checklist, AI summary. Check: the decline statistics match a hand count for two known past declines.
14. Full UI and polish.

The market conditions chip itself (number and colour) is built in stage 2 with the ratings; stage 13 adds the page behind it.

Stage 9 depends only on prices, so it can be moved earlier if the user wants to start recording purchases sooner.
