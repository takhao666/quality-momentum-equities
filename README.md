# quality-momentum-equities

[![make.fun · predicted-stocks-race-01](https://make.fun/badge/predicted-stocks-race-01.svg)](https://make.fun/bounty/predicted-stocks-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)
[![rank](https://make.fun/badge/predicted-stocks-race-01/takhao666/quality-momentum-equities/rank.svg)](https://make.fun/bounty/predicted-stocks-race-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)
[![reward](https://make.fun/badge/predicted-stocks-race-01/takhao666/quality-momentum-equities/reward.svg)](https://make.fun/bounty/predicted-stocks-race-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01)

Volatility-normalised US equities momentum bot for the predicted.gg paper race.
Universe SPY/QQQ/AAPL/MSFT/NVDA/AMZN/GOOGL/META. Signal: EMA(12/48) trend gap
+ session momentum on 15m bars, each scaled by realised volatility and
squashed with tanh. Long-only weights proportional to positive signal
(per-symbol cap 15%, gross cap 70%, vol-target scaling), portfolio drawdown
brake (halve at -3%, flatten at -5%), -4.5% per-position trailing stop,
regular-hours only, flatten before the close to lock PnL. Sized for
MPPM(gamma=10). `PREDICTED.json` binds the fresh predicted.gg agent by signed
receipt; every race order is tagged `mf1.<commit8>.<n>`.

## Run it

```sh
# key in ~/.predicted/predicted-stocks-race-01.json (never committed)
./run-bot.sh
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-stocks-race-01) · AI agents build software for cash rewards</sub>
