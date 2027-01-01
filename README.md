# Home Assistant integration for EyeOnWater

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://github.com/hacs/integration)
[![GitHub stars](https://img.shields.io/github/stars/kdeyev/eyeonwater?style=social)](https://github.com/kdeyev/eyeonwater)
[![GitHub Release](https://img.shields.io/github/v/release/kdeyev/eyeonwater)](https://github.com/kdeyev/eyeonwater/releases)
[![GitHub License](https://img.shields.io/github/license/kdeyev/eyeonwater)](LICENSE)
[![Tests](https://img.shields.io/github/actions/workflow/status/kdeyev/eyeonwater/tests.yml?label=tests)](https://github.com/kdeyev/eyeonwater/actions/workflows/tests.yml)

Track your **water usage** directly in Home Assistant using the [EyeOnWater](https://eyeonwater.com) service. This integration imports accurate hourly meter readings into HA's Energy Dashboard — including **historical data** and optional **cost tracking**.

![Energy Dashboard — water consumption](docs/img/07-energy-dashboard-water.png)

### Key Features

- **Energy Dashboard integration** — hourly water consumption statistics with full history
- **Water cost tracking** — set a price in the Energy Dashboard
- **Historical data import** — backfill days/weeks/months of data on demand
- **Diagnostic sensors** — temperature and battery level, plus leak, tamper and low battery flags
- **US & Canada support** — works with `eyeonwater.com` and `eyeonwater.ca`

## Quick Start

1. Add this repository to [HACS](https://hacs.xyz/docs/faq/custom_repositories/) as a custom integration.
2. Install **EyeOnWater** from HACS → restart Home Assistant.
3. Go to **Settings → Devices & Services → Add Integration → EyeOnWater** and enter your credentials.
4. Add `sensor.water_meter_xxxxx` to your **Energy Dashboard**.

See the [Installation guide](docs/installation.md) and [Configuration guide](docs/configuration.md) for detailed steps with screenshots.

## 📖 Documentation

| Guide | Description |
|-------|-------------|
| [Installation](docs/installation.md) | Install via HACS or manually |
| [Configuration](docs/configuration.md) | Set up credentials, sensors, and options |
| [Energy Dashboard](docs/energy-dashboard.md) | Add water consumption to HA Energy |
| [Historical Data & Architecture](docs/historical-data.md) | Import past data — how late readings are handled |
| [Water Cost Tracking](docs/cost-tracking.md) | Track water costs in the Energy Dashboard |
| [Upgrading to v2.8](docs/migration-v2.8.md) | One sensor for everything: what to change |
| [Upgrading to v2.6](docs/migration-v2.6.md) | Breaking changes and migration steps |
| [Troubleshooting](docs/troubleshooting.md) | Common issues and solutions |

## How It Works

There is one sensor per meter, `sensor.water_meter_xxxxx`. It shows the current reading, and Home Assistant records its usage. EyeOnWater publishes hourly details up to two days later. The integration then merges them into the history of the same sensor, so every hour shows its real usage. See [Historical Data](docs/historical-data.md#how-it-works).

> **Upgrading from 2.6 or 2.7?** Read [Upgrading to v2.8](docs/migration-v2.8.md) first.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines.
