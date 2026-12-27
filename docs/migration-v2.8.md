# Upgrading to v2.8

Version 2.8.0 brings everything back to one sensor. `sensor.water_meter_xxxxx` shows the current reading **and** holds your detailed hourly history, so you can use it in the Energy Dashboard.

> ⚠️ **This version has breaking changes.** You have to change your Energy Dashboard and, if you track costs, your price settings.
>
> **Back up Home Assistant before you upgrade.** The upgrade writes to your long-term statistics.

## What changes

| | 2.6 and 2.7 | 2.8 |
|---|---|---|
| Energy Dashboard source | `eyeonwater:water_meter_xxxxx` | `sensor.water_meter_xxxxx` |
| Cost | `eyeonwater:water_cost_xxxxx` | Price set in the Energy Dashboard |
| Recent usage | 1-2 days late | Follows the current reading, then corrected by hour |

The old `eyeonwater:` statistics keep working during 2.8.x. They are not changed, and a later version will remove them. New installations do not get them.

## What to do

1. **Upgrade and restart** Home Assistant.
2. **Wait about 20 minutes.** Your history is copied to the sensor automatically.
3. **Replace the source.** Go to **Settings** → **Dashboards** → **Energy**, edit your water source and choose `sensor.water_meter_xxxxx`. Home Assistant shows a notice under **Settings** → **Repairs** until this is done.

   > Do not add the sensor *next to* the old statistic. Your water would be counted twice.
4. **Set a price**, if you track costs. See [Water Cost Tracking](cost-tracking.md).

## Good to know

- **Past costs are not carried over.** Home Assistant calculates cost from the moment you set a price. You can keep `eyeonwater:water_cost_xxxxx` as the cost source until it is removed. If you depend on past costs, please [tell us](https://github.com/kdeyev/eyeonwater/issues).
- **Mixed units.** If the old statistic contains readings in different units, it is not copied. You get a notice, and the last 30 days are downloaded instead. Use the [import action](historical-data.md) for more.
- **Automations.** The action `import_historical_data` now writes to the sensor, needs at least 1 day, and fails with an error if nothing could be imported.
- **Going back to 2.7.x** is possible, because the old statistics are untouched. Home Assistant will then report that the sensor no longer has a state class.
