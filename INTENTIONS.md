# What this project is for

Claude's reading of the chats in `chat-history/` (part 1 so far) and of what the owner has said since.
Correct anything that's wrong.

**Status, 2026-12-14: the data collector is built. No AI has been trained and nothing can trade.**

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
- **Order of work:** train the bot and the AI a lot before any trading.
- **Data:** wants something that collects it continuously, to feed the AI.

## What Claude proposed (not yet confirmed by the owner)

- Retrain nightly and trade in market hours, instead of training nonstop.
- A local model scores the news; a separate model predicts direction and whether the move will be bigger or smaller than options prices imply, about 2 weeks ahead. The local model is Qwen in Ollama, which was already installed, instead of LM Studio.
- Train on 14 markets that have a free fear index, not only SPY and QQQ, so there are more examples to learn from.
- Train without news first, then add news and keep it only if predictions improve.
- Keep the most recent stretch of data hidden as a final exam.
- Defined-risk spreads only, starting with SPY and QQQ. No trade when the model isn't confident.
- Paper trading first, for 2-3 months. Real money needs two separate switches.
- Loss limits, position limits, a `STOP` file kill switch, and a trade journal.
- Double-click `.bat` files and one `settings.yaml`.
- Spend $0 on data for the first 1-2 months.
- Compare the model with a simple rule, such as always selling a put spread on SPY.

Prices, data plans and broker rules quoted in the chat have not been rechecked.

## Open questions

1. Is nightly retraining acceptable in place of 24/7 training?
2. Should approval mode eventually give way to fully automatic trading?

## Notes for training

- `first_seen` in the database is when this PC first had a row. Rows downloaded as history carry the download date, so they can't show what was known at the time.
- Old headlines scored by a local model are suspect: it may already know what happened next.
- Policy uncertainty, the news mood score and the topic history can be revised after the fact.
- Cboe's smaller fear indexes have some impossible one-day values, such as VXD on 2021-07-13 and VXEEM on 2021-04-22. They are stored as published and need cleaning before training.
- `VXSLV` has a gap from February 2022 to May 2025, and `PUT` is sparse before 2007.
- Cboe's terms for using its free index files to train a personal model are unclear. Its 2026 AI notice (C2026013000) is addressed to firms that license its data. Worth asking Cboe before training.
