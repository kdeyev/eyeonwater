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
- **Up to 10 diagnostic sensors** (only when the meter provides the data):

| Sensor | Unit | Description |
|--------|------|-------------|
| Temperature 7-day min | °C | Minimum water temperature over 7 days |
| Temperature 7-day avg | °C | Average water temperature over 7 days |
| Temperature 7-day max | °C | Maximum water temperature over 7 days |
| Temperature latest avg | °C | Latest average temperature reading |
| Usage this week | gal / L | Water used this week |
| Usage last week | gal / L | Water used last week |
| Usage this month | gal / L | Water used this month |
| Usage last month | gal / L | Water used last month |
| Battery level | % | Meter battery percentage |
| Signal strength | dB | Wireless signal strength |

![Device page with entities](img/03-device-entities.png)

---

## Unit and price

- To see your water in **another unit**, open `sensor.water_meter_xxxxx`, go to its settings and choose a unit of measurement.
- To track **costs**, set a price in the Energy Dashboard. See [Water Cost Tracking](cost-tracking.md).

If you upgraded from 2.6 or 2.7, **Configure** also shows a unit price and a display unit. They only apply to the old `eyeonwater:` statistics, see [Upgrading to v2.8](migration-v2.8.md).
