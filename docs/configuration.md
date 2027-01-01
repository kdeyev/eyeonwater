# Configuration

## Adding the Integration

After [installing](installation.md) the integration, add it through the UI:

1. Go to **Settings** → **Devices & Services**.
2. Click **+ Add Integration** and search for **EyeOnWater**.
3. Enter your EyeOnWater credentials — the same email and password you use at [eyeonwater.com](https://eyeonwater.com) or [eyeonwater.ca](https://eyeonwater.ca).

![Config flow — entering credentials](img/02-integration-card.png)

### Automatic detection

The integration reads two settings from your Home Assistant configuration:

| HA Setting | Effect |
|-----------|--------|
| **Country** (`Settings` → `General`) | If set to Canada, the integration uses `eyeonwater.ca` instead of `eyeonwater.com` |
| **Unit System** (`Settings` → `General`) | Switches between metric (liters) and US customary (gallons) |

You don't need to configure these separately — they are picked up automatically.

### What gets created

After successful setup you'll see:

- **1 device** per water meter linked to your EyeOnWater account.
- **1 primary sensor** (`sensor.water_meter_xxxxx`) — the current meter reading, with hourly history for the Energy Dashboard.
- **Up to 2 more sensors** (only when the meter provides the data):

| Sensor | Unit | Description |
|--------|------|-------------|
| Temperature | °C | Minimum water temperature over 7 days |
| Battery | % | Meter battery percentage |

![Device page with entities](img/03-device-entities.png)

---

## Unit and price

- To see your water in **another unit**, open `sensor.water_meter_xxxxx`, go to its settings and choose a unit of measurement.
- To track **costs**, set a price in the Energy Dashboard. See [Water Cost Tracking](cost-tracking.md).

If you upgraded from 2.6 or 2.7, **Configure** also shows a unit price and a display unit. They only apply to the old `eyeonwater:` statistics, see [Upgrading to v2.8](migration-v2.8.md).
