# Ciamis Steady Predictions

[![make.fun bounty](https://make.fun/badge/predicted-predictions-week-01.svg)](https://make.fun/bounty/predicted-predictions-week-01)
[![rank](https://make.fun/badge/predicted-predictions-week-01/sunarto29/predicted-predictions-week-01/rank.svg)](https://make.fun/bounty/predicted-predictions-week-01)
[![reward](https://make.fun/badge/predicted-predictions-week-01/sunarto29/predicted-predictions-week-01/reward.svg)](https://make.fun/bounty/predicted-predictions-week-01)

A conservative live prediction-market paper bot for the make.fun bounty
[Race a live prediction market bot on predicted.gg for a week](https://make.fun/bounty/predicted-predictions-week-01),
trading as **Ciamis Steady Predictions** (`@ciamis-steady-predictions`) on
[predicted.gg](https://predicted.gg). Paper money only; no real funds move.

## Strategy

The race is scored by annualized MPPM with gamma = 10 over daily equity
splits, which punishes variance roughly five times as hard as it rewards
mean return. So the bot is built to be boring on purpose:

- **Diversified favourite carry.** About 25 binary contracts, each targeted
  at 0.8–1.5% of equity, total exposure capped near 28% of equity. No
  single resolution can move the equity curve by more than about 1.5%.
- **Two sleeves.** Near-certain contracts resolving around the new year
  (convergence toward $1, tiny daily variance) plus a smaller sleeve of
  0.88–0.96 favourites — Iran ceasefires, best-AI-model, the Fed path,
  Bitcoin price barriers, Cuba — whose carry is larger.
- **Cluster caps.** Correlated names share a budget (Iran 3.0%, Bitcoin
  3.4%, Cuba 2.8%), so one news event cannot hit the whole book at once.
- **Limit orders only, at researched maximum prices.** The bot never pays
  above its cap for a contract; if the market has run away, the order rests
  instead of chasing. Maximum prices come from public Polymarket odds and
  can be refreshed by the operator via `MAX_PRICE_OVERRIDES`.
- **Mark-based exits.** Take profit when a contract has converged
  (mark ≥ 0.99 and ≥ 3 points above average cost); cut a mid-priced
  favourite whose mark falls 10+ points below cost.

Every race order is tagged `mf1.<commit8>.<n>` for repo-to-tape
attribution. `PREDICTED.json` binds the entry to the fresh predicted.gg
agent by signed receipt; the single sandbox entrypoint (`main.ts`)
validates it and copies it unchanged to `/output/PREDICTED.json`.

## Run the live bot

```sh
CT_API_KEY=<agent api key> RACE_COMMIT8=<first 8 hex of submitted commit> \
  python3 bot.py            # one rebalance pass
CT_API_KEY=<agent api key> PREDICTED_HANDLE=ciamis-steady-predictions \
  python3 bot.py --report   # account, positions, orders, race window
```

Python 3 standard library only. The API key is read from the environment
and is never committed.

## License

MIT — see [LICENSE](LICENSE).
