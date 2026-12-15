# Options Bot

A bot that will learn when the market is likely to be calmer or wilder than options prices expect.

**So far it only collects data.** It doesn't train an AI or trade yet, and it isn't connected to a broker.

## Using it

Double-click these files:

| File | What it does |
|---|---|
| `collect.bat` | Starts collecting in the background. It keeps going after you close the window. |
| `status.bat` | Shows whether it's running, what it has, and any problems. |
| `stop.bat` | Stops it. Everything collected so far is kept. |

It collects while the PC is on and you're signed in to Windows. If it has been off, it catches up on
prices and fear levels by itself. Headlines are different: sites only list recent ones, so any that
come and go while it's off are missed.

## What it collects

| What | From | Goes back to | Checked every |
|---|---|---|---|
| Daily prices for 25 funds and stocks | Yahoo Finance | 1993 for SPY | 6 hours |
| Fear indexes for 14 markets, and results of simple options strategies | Cboe | 1990 for the VIX | 6 hours |
| Interest rates, company-bond risk, policy uncertainty | FRED | 1962 for the 10-year yield | 12 hours |
| How positive US economic news sounds | San Francisco Fed | 1980 | 12 hours |
| How much news covers inflation, recession, war and so on | GDELT | 2017 | 1 day |
| Live headlines from 18 feeds | CNBC, WSJ, NYT, BBC and others | The day you start it | 15 minutes |

A local AI (Qwen, through Ollama) reads each headline and scores how good or bad it is for the market,
and how big a deal it is. It only does this when nobody has used the PC for 10 minutes, then frees the
graphics card again.

Edit `settings.toml` to change any of this.

## Good to know

- Everything is stored in `data/market.db` on your PC. It is never uploaded.
- The prices come from a Yahoo address that isn't officially supported, so it could stop working one day.
- Cboe's website terms allow downloads for personal, non-commercial use, and restrict storing the data or
  building things from it beyond that. Don't share or sell the data or a model trained on it, and ask
  Cboe (marketdata@cboe.com) if you want to be sure your use is fine.
- It doesn't collect prices of individual options yet. Cboe bans automatic downloads of its options quotes,
  so those need another source, such as a free Alpaca account.
- It needs Python 3.13 and nothing else. The headline scores also need Ollama with `qwen3.8:27b`.

## For developers

`optionsbot/collector.py` runs everything. Offline tests: `py -3.13 -m unittest discover tests`
