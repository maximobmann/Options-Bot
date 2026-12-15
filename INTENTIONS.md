# What this project is for

Claude's reading of the chats in `chat-history/`. Covers part 1 so far. Correct anything that's wrong.

**Status: planning only. No bot code has been written.**

## Goal

An options trading bot that uses machine learning to learn from market trends, current events, news and fear measures. It should run on the owner's own PC with a local AI model.

## What the owner said

- **Training:** wanted it to train 24/7 on a local model.
- **PC:** Ryzen 7 9800X3D, Radeon RX 9070 XT 16 GB, 32 GB DDR5.
- **Broker:** doesn't have one yet; will use Alpaca.
- **Data budget:** $20-40 a month, and asked what it would pay for.
- **Control:** approving each trade is fine for now.
- **Python:** not very comfortable with it, so the bot must be usable without touching code.
- **Pace:** asked for answers and a layout before anything gets created.

## What Claude proposed (not yet confirmed by the owner)

- Collect data and news around the clock, retrain nightly, and trade in market hours, instead of training nonstop.
- A local model in LM Studio scores the news; a separate model predicts direction and whether the move will be bigger or smaller than options prices imply, about 2 weeks ahead.
- Defined-risk spreads only, starting with SPY and QQQ. No trade when the model isn't confident.
- Paper trading first, for 2-3 months. Real money needs two separate switches.
- Loss limits, position limits, a `STOP` file kill switch, and a trade journal.
- Double-click `.bat` files and one `settings.yaml`.
- Spend $0 on data for the first 1-2 months.
- Compare the model with a simple rule, such as always selling a put spread on SPY.

Prices, data plans and broker rules quoted in the chat have not been rechecked.

## Open questions

1. Is the proposed layout approved, and should Phases 0 and 1 (setup and data) be built?
2. Is nightly retraining acceptable in place of 24/7 training?
3. Should approval mode eventually give way to fully automatic trading?
