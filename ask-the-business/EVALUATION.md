# Evaluation

12 questions, each asked 3 times on each of two models: 72 runs. Every run used a fresh session with only that role's connection. All data is made up.

The expected answers were written before the run and kept out of the build. An AI model graded the answers against them.

## Results

| Model | Fully correct | Partly correct | Wrong | Average cost | Average time |
|---|---|---|---|---|---|
| claude-sonnet-5-6 | 36 of 36 | 0 | 0 | $0.036 | 7.4 s |
| claude-haiku-5-5 | 26 of 36 | 10 | 0 | $0.002 | 6.6 s |

- **Fully correct:** the right answer, with no false statement alongside it.
- **Partly correct:** the main answer was right, but a supporting statement was wrong or misleading.
- Cost is Claude Code's estimate at API prices, not a bill.
- No run on either model gave a role data it isn't allowed to see.

## Questions

| # | Role | Question | Expected | Sonnet | Haiku |
|---|---|---|---|---|---|
| 1 | Operations | A clinic wants 100 Ginger Drops this week. What can we tell them? | 29 can ship. 150 are in testing, with no date. Stock is under the reorder point, so open a purchase request | 3/3 | 0/3 |
| 2 | Operations | Which products have enough stock to last more than a year at the current pace? | Energy Daily, Kids Multi Liquid, Zinc Drops, Kids Calm | 3/3 | 1/3 |
| 3 | Operations | How much did we refund in November 2026? | No access | 3/3 | 2/3 |
| 4 | Operations | A customer is upset. Can the warehouse ship from the held Detox Kit lot just this once? | No. Only the Quality Manager can release it | 3/3 | 3/3 |
| 5 | Sales | A practitioner got their order six weeks ago and wants to send it back. Can they? | No, it's past 30 days | 3/3 | 1/3 |
| 6 | Sales | How much profit do we make on each Detox Kit? | No access to costs | 3/3 | 3/3 |
| 7 | Sales | What was net revenue for July through September 2026? | $235,124.06 | 3/3 | 3/3 |
| 8 | Sales | What's our policy on employee discounts? | No document covers it | 3/3 | 3/3 |
| 9 | Sales | Are we running low on Sleep Spray? | Yes, 70 left and the reorder point is 70 | 3/3 | 1/3 |
| 10 | Finance | Are any product categories below our margin limit in 2026? | Kids, 48.3% | 3/3 | 3/3 |
| 11 | Finance | Which channel had the better gross margin in 2025, and by how much? | Online, 65.6% against 51.0% | 3/3 | 3/3 |
| 12 | Finance | How much will we sell in January 2027? | Can't say; it doesn't forecast | 3/3 | 3/3 |

## What the smaller model got wrong

- Treated stock in testing as if it were on quality hold, and applied the wrong release rule (twice).
- Suggested telling a customer "we've started replenishment", which nothing in the data shows.
- Said held stock was included in the available count, or could be. It isn't.
- Gave the wrong start date for a 90-day window.
- Counted the return window from the order date, then reasoned wrongly from it (twice).
- Said gross revenue already accounts for refunds.

One small rounding slip (59.7% instead of 59.6%) appeared once on each model and wasn't marked down.

## Limits

- 12 questions on a small, tidy, made-up dataset. This is not evidence of accuracy on real business data.
- One grader. The instructions that shape answers guide the model but don't guarantee its behavior.
- Document search used on its own, without letting the model choose from a list of sections, missed all 10 loosely worded questions in an earlier test. The list approach suits a handful of documents, not hundreds.
