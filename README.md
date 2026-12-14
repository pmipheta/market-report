# market-report

[![CI/CD](https://github.com/pmipheta/market-report/actions/workflows/ci.yml/badge.svg)](https://github.com/pmipheta/market-report/actions/workflows/ci.yml)

A daily US market report delivered to your inbox. Market facts are separated
from interpretation, every interpretation cites a real news item, and the
report never gives buy/sell advice.

```
07:00 Asia/Bangkok, Tuesday to Saturday
  -> S&P 500 (^GSPC) + VIX (^VIX) from yfinance
  -> 20-day annualized volatility and its percentile over the past year
  -> news from the last 24 hours (Finnhub, RSS fallback)
  -> LLM picks up to 3 likely causes, citing only those news items
  -> email via Gmail SMTP
```

## Sample output

The sample below shows the report in English. The live email localises two
lines to Thai (the market-data label and the movement/volatility lines); the
structure and the rest of the content are identical.

```
US Market Report — 2026-12-15 07:00 ICT
Market data: 2026-12-14 (US close)

FACTS
S&P 500: down 0.63% (close 7,021.55)
20-day volatility: 27.84% (percentile 96)
VIX: 24.50 (+5.38%)

INTERPRETATION — likely causes
1. Reports of tanker incidents in the Strait of Hormuz point to supply-route
   risk, a plausible driver of equity weakness.
   Source: Reuters, 2026-12-14 — Five tankers ablaze in Strait of Hormuz...
   https://...
2. St. Louis Fed President Musalem was reported to see "a few more" rate hikes...
   Source: CNBC, 2026-12-14 — ...
   https://...

Facts come from market data (yfinance). Interpretations are the model's reading
of the cited news and may be incomplete or wrong.

Educational information only — not investment advice.
```

## Architecture

```
            ┌──────────────────────────────┐
            │  market-report container      │
            │  (python -m app --schedule)   │
            └──────────────┬───────────────┘
                           │
      ┌────────────────────┼────────────────────┐
      ▼                    ▼                    ▼
  yfinance            Finnhub / RSS        OpenCode Go
  (^GSPC, ^VIX)       (last 24h news)      (JSON analysis)
      │                    │                    │
      └────────────────────┴────────────────────┘
                           │
                           ▼
                     Gmail SMTP (587)
```

Deployment flow:

```
git push -> GitHub Actions -> pytest -> docker build
          -> ghcr.io/pmipheta/market-report:sha-<commit>
          -> self-hosted runner -> docker compose pull && up -d
```

## How the numbers are computed

- **Change %**: last close vs previous close.
- **20-day annualized volatility**: sample standard deviation of daily log
  returns over 20 sessions, multiplied by `sqrt(252)`.
- **Percentile**: share of the last ~252 rolling 20-day volatility values that
  are less than or equal to the current value.
- **Holiday handling**: the latest data date must equal the most recently
  closed NYSE session (`exchange_calendars`) and that session must have closed
  within 24 hours. This prevents resending Friday's data on a Monday holiday.

## News and analysis rules

- News window: last 24 hours, deduplicated by URL and title.
- Sources: Finnhub `GET /news?category=general`; if fewer than 10 items, RSS
  feeds (Fox Business, MarketWatch, NYT Business, BBC Business) are added.
- The LLM receives numbered items and must reply with JSON:
  `{"no_clear_cause": false, "causes": [{"text": "...", "source_index": 1}]}`.
- Every cause is validated against the supplied list; the source URL, outlet
  and date always come from our data, never from the model.
- If nothing clearly explains the move, the report says so.

## Configuration

All settings live in `.env` (mode `600`, never committed):

| Variable | Purpose |
|---|---|
| `REPORT_TO_EMAIL` | Recipient address |
| `SMTP_HOST`, `SMTP_PORT` | `smtp.gmail.com`, `587` |
| `SMTP_USER` | Gmail address |
| `SMTP_APP_PASSWORD` | Google App Password (not the account password) |
| `FINNHUB_API_KEY` | Free Finnhub key |
| `LLM_BASE_URL` | OpenAI-compatible endpoint (OpenCode Go) |
| `LLM_API_KEY` | LLM API key |
| `LLM_MODEL` | Model id |
| `LOG_LEVEL` | `INFO` by default |

## Local development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt -r requirements-dev.txt
.venv/bin/python -m pytest -q

# print the report, do not send
.venv/bin/python -m app --dry-run --force

# send now
.venv/bin/python -m app --force
```

## Docker

```bash
docker build -t market-report:dev .
docker run --rm --env-file .env market-report:dev --dry-run --force
```

The image is a two-stage build (`python:3.12-slim` builder + runtime) and runs
as UID 1000 with no build tools inside.

## Deployment (VPS)

`docker-compose.yml` runs the container in scheduler mode:

```yaml
command: ["python", "-m", "app", "--schedule"]
```

- The scheduler computes the next 07:00 Asia/Bangkok run (Tue-Sat) and sleeps.
- Logs and the duplicate-send state are mounted from `./logs` and `./state`.
- `restart: unless-stopped` keeps it alive across reboots.
- If the container restarts between 07:00 and 12:00 on a scheduled day, it runs
  a catch-up pass (which still honours the calendar and duplicate checks).
- Prometheus metrics are served on `:9101` at `GET /metrics` without
  authentication.

## Operations

```bash
cd ~/market-report

docker compose ps
docker logs market-report --tail 50
docker compose pull app && docker compose up -d   # manual update

tail -f logs/market-report.log
cat state/last_sent.json
```

Manual runs inside the container:

```bash
docker compose run --rm app --dry-run --force   # print only
docker compose run --rm app --force             # send now
docker compose run --rm app --test-email        # SMTP check
```

## Testing

23 unit tests cover market maths, NYSE calendar/holiday logic, news windowing
and deduplication, LLM JSON parsing and citation validation, report rendering,
the duplicate-send state file and the scheduler. All network calls are mocked.

## Security

- Secrets only in `.env` (mode 600); the image never contains them.
- Container runs as non-root UID 1000 with `cap_drop: ALL` and
  `no-new-privileges`.
- No inbound ports; outbound HTTPS and SMTP only.
- API keys are never logged.

## Known limitations

- yfinance and the Finnhub free tier have no availability guarantee.
- The LLM picks and explains news; it does not verify the underlying reporting.
- Some Finnhub links are Google News redirect URLs (still the API's own links).
- Email deliverability depends on the Google Workspace account.

## License

Personal project, no license granted.
