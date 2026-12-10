# Contributing

## Discord channels and webhooks

### Channel names

A channel is named `<area>-<message kind>`, lowercase, words joined by `-`:

- `data-alert`: data pipeline alerts
- `package-release`: new releases of `nautilus-bridge` and `methodica`

### Webhook environment variables

Each channel has one incoming webhook, read from the environment variable `DISCORD_WEBHOOK_<CHANNEL>`, where `<CHANNEL>` is the channel name in uppercase with `-` replaced by `_`:

- `data-alert` → `DISCORD_WEBHOOK_DATA_ALERT`
- `package-release` → `DISCORD_WEBHOOK_PACKAGE_RELEASE`

The shared prefix keeps every webhook together in a sorted `.env` and lists them with `grep ^DISCORD_WEBHOOK_`.

The data pipelines still read the `data-alert` webhook from `DATA_DISCORD_WEBHOOK_URL`, which predates this rule.
