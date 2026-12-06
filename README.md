# Weekly Sports TV Digest

A configuration-driven Python automation that emails the next eight days of games every Sunday and Wednesday evening. It uses ESPN for game discovery, TV Media for ZIP-specific antenna/YouTube TV listings, Gmail SMTP, and GitHub Actions. Runtime code uses only the Python standard library.

The initial configuration includes the Boston Red Sox, Boston Bruins, New England Patriots, Green Bay Packers, Boston Celtics, Milwaukee Brewers, and Wisconsin Badgers football, men's basketball, men's hockey, and women's volleyball.

> ESPN's feed is undocumented and may change. Its parser is isolated in `sports_tv_digest/providers/espn.py`, validates essential fields, tolerates missing optional fields, retries temporary failures, and saves a diagnostic artifact if its schema changes. A failed feed stops the email rather than producing a misleading partial digest.

## Local use

Python 3.10 or newer is required; GitHub Actions uses Python 3.12.

```bash
python -m sports_tv_digest --validate-config
python -m unittest discover -v
python -m sports_tv_digest --dry-run
```

Use `--start-date YYYY-MM-DD` to reproduce a particular eight-day window. A dry run contacts the live schedule feed but does not require email credentials.

To send locally, copy `.env.example` to `.env`, replace its placeholder values, and run `python -m sports_tv_digest`. The `.env` file is ignored by Git and loaded automatically. You can alternatively define the same operating-system environment variables:

| Variable | Purpose |
|---|---|
| `GMAIL_ADDRESS` | Gmail address that sends the message |
| `GMAIL_APP_PASSWORD` | A 16-character Gmail app password, not the normal account password |
| `EMAIL_TO` | One address or comma-separated recipient addresses |
| `HOME_ZIP` | Home ZIP, retained privately for future lineup integrations |
| `TVMEDIA_API_KEY` | API key from [TV Media Developer](https://developer.tvmedia.ca/) |
| `TVMEDIA_LINEUP_IDS` | Comma-separated OTA and YouTube TV lineup IDs selected below |

The ZIP and API key are never printed or sent to ESPN. They are used only for TV Media lineup requests.

After adding `TVMEDIA_API_KEY` and `HOME_ZIP`, discover the lineups returned for your ZIP:

```bash
python -m sports_tv_digest --list-lineups
```

Copy the IDs for the OTA and YouTube TV lineups into `TVMEDIA_LINEUP_IDS`. If that variable is empty, the script automatically chooses lineups whose type is `OTA` or whose provider/name contains `YouTube`. Explicit IDs are recommended so a provider naming change cannot silently select the wrong lineup.

TV Media's free Sample plan currently documents 50 calls per month but only 24 hours of future programming. The twice-weekly automation uses approximately five TV Media calls per run, but an eight-day digest requires a plan/trial that supplies the full requested future window. Missing or rejected TV Media data stops the email rather than treating games as unavailable.

## GitHub setup

1. Create a **private** GitHub repository and push this directory to its default branch.
2. In the Google account that will send mail, enable two-step verification and create an app password for this automation.
3. Open the GitHub repository's **Settings → Secrets and variables → Actions** and create all six repository secrets listed above.
4. Open **Actions → Weekly sports TV digest → Run workflow**, select `dry_run`, and inspect the output.
5. Run it again without `dry_run` and confirm the email arrives.

The workflow runs at 7:07 PM in `America/Menominee` every Sunday and Wednesday and follows daylight-saving time. The second run catches midweek broadcaster changes. GitHub may occasionally delay scheduled jobs. GitHub Actions will report a failed run; enable repository Actions notifications so provider failures are visible.

## Add or remove a team

Edit only the `teams` array in `config.json`. No Python change is needed:

```json
{
  "name": "Milwaukee Brewers",
  "sport": "Baseball",
  "league": "baseball/mlb",
  "provider": "espn",
  "provider_team_id": "8",
  "aliases": ["Brewers", "MIL"],
  "enabled": true
}
```

The `league` is the two-part path in an ESPN scoreboard URL. To find a team ID, open a date on which the team plays, for example:

```text
https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/scoreboard?dates=20260415
```

Search the response for the team's `displayName`; use the adjacent `team.id`. Then run configuration validation and a dry run. Set `enabled` to `false` to retain a team without including it. Multiple configured teams in one league share the same API requests.

## Change channel availability

`channel_aliases` standardizes alternate spellings. `channel_categories` controls the labels shown in email:

- `antenna`: local broadcast networks
- `youtube_tv`: national cable networks available through YouTube TV
- `streaming`: standalone streaming services
- `regional`: regional networks or additional league packages

`unavailable_channels` lists services you do not subscribe to; it initially contains `B1G+`. TV Media listing matches take precedence for linear television. `local_channel_team_ids` remains as a conservative fallback rule for fixtures and operation without a resolved listing.

New, unrecognized broadcaster names are omitted. If they are the only broadcaster data for a game, the game remains visible as **TV / streaming TBD**. Add a verified normalized name to the appropriate category when you want it shown.

## Replacing the schedule provider

Provider-specific JSON must not leak into the rest of the application. A replacement provider should implement `fetch_date(league, day)` from `providers/base.py` and return normalized `Game` records. Update provider construction in `app.py`, add recorded fixtures for the replacement schema, and leave rendering, classification, mail, and team selection unchanged.

## Security and operating behavior

- Secrets are read only at send time, never committed, logged, or included in diagnostic artifacts.
- Every league/date request must succeed before an email can be sent.
- A completely valid window with no configured-team games exits successfully without email.
- Temporary HTTP errors, rate limits, and timeouts are retried three times.
- Schema errors include the failing JSON path and upload a sanitized response sample for 14 days in failed GitHub runs.
