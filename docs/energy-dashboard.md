# Energy Dashboard Setup

The water sensor of the EyeOnWater integration can be used directly in Home Assistant's Energy Dashboard.

## Adding Water Consumption

1. Go to **Settings** → **Dashboards** → **Energy**.
2. Scroll to the **Water Consumption** section.
3. Click **Add water source**.
4. Search for and select `sensor.water_meter_xxxxx`.

![Energy Dashboard configuration](img/05-energy-dashboard-config.png)

> **Upgrading from 2.6 or 2.7?** Replace `eyeonwater:water_meter_xxxxx` with the sensor. If both are selected, your water is counted twice. See [Upgrading to v2.8](migration-v2.8.md).

## Adding Water Cost (Optional)

Choose **Use a static price** or **Use an entity with current price** in the settings of the water source. See [Water Cost Tracking](cost-tracking.md).

## Viewing the Dashboard

Once configured, the Energy Dashboard shows your water consumption over time:

![Energy Dashboard with water data](img/07-energy-dashboard-water.png)

### Data Timing

EyeOnWater updates the **current reading** often, but publishes the **hourly details** later, sometimes 1-2 days later. How often depends on your water utility.

- Recent usage appears when the current reading changes, so several hours can show up as one bar.
- When the details arrive, each hour gets its real usage. The total does not change.

- After running the [historical data import](historical-data.md), past data will fill in retroactively.
- The dashboard will show hourly water usage broken down by day, week, or month.

## Next Steps

- [Import Historical Data](historical-data.md) — backfill past water usage
- [Water Cost Tracking](cost-tracking.md) — set a price
