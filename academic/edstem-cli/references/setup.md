## Setup

Requires `ED_API_TOKEN` (and optional `ED_BASE_URL`), read from the environment or from a skill-root `.env` file (`.env` in this skill's root directory — the primary location, per `scripts/ed_cli.py`); derived copies such as `~/.gemini/config/skills/edstem-cli/.env` are fallback only:

```bash
# Get your token at:
#   - Australia / Global (UTS, USYD, UNSW, etc.): https://edstem.org/settings/api-tokens
#   - US: https://edstem.org/us/settings/api-tokens
ED_API_TOKEN=your_ed_api_token
```

By default, requests route to `https://edstem.org/api/` (Australia / Global). To use the US endpoint, set:
```bash
ED_BASE_URL=https://us.edstem.org/api/
```
