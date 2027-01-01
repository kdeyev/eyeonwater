# Changelog

## 2.8.0-beta.4

### Added

- **Battery level sensor** (%), for meters that report it.

### Fixed

- The documentation listed flow, signal strength and extra temperature sensors that the integration does not create. It now lists only the sensors that exist.

## 2.8.0-beta.3

### Fixed

- **The notice to switch the Energy Dashboard to the sensor works with Home Assistant 2027.1**, which stores its Energy settings in a new format ([#205](https://github.com/kdeyev/eyeonwater/pull/205)). Thanks to @Rustam751.
- Copying your existing history to the sensor now waits until Home Assistant has saved all pending statistics. Otherwise it could miss them. Thanks to @smcneece for reporting this.

## 2.8.0-beta.2

### Fixed

- **Leak, tamper, low battery and the other binary sensors now report the meter's flags.** They always showed "off", because updates never reached the state Home Assistant reads.

## 2.8.0-beta.1

### ⚠️ Breaking changes

**Back up Home Assistant before you install this version.** It writes to your long-term statistics. Then follow [Upgrading to v2.8](docs/migration-v2.8.md).

1. **You have to change your Energy Dashboard.** Replace `eyeonwater:water_meter_*` with `sensor.water_meter_*`. Do not add the sensor next to the old source, or your water is counted twice. A notice under Repairs reminds you.
2. **Cost is set up differently.** Set a fixed price or a price entity on the water source in the Energy Dashboard. **Past costs are not carried over**, and imported history has no cost.
3. **The `eyeonwater:water_meter_*` and `eyeonwater:water_cost_*` statistics will be removed in a later version.** During 2.8.x they keep working, unchanged, for existing users. New installations do not get them, nor the unit price and display unit options.
4. **`import_historical_data` works differently.** It writes to the sensor instead of the old statistics, covers all accounts, needs at least 1 day, and now fails with an error if nothing could be imported. Check automations that use it.

### Changed

- **One sensor for everything.** `sensor.water_meter_*` now shows the current reading *and* holds your detailed hourly history.

### Added

- Existing history is copied to the sensor once after the upgrade. New installations download the last 30 days.
- Action `rebuild_statistics` replaces damaged statistics of the sensor with downloaded history.

### Fixed

- **No more spikes from late data.** Imported totals now start where Home Assistant's own do. Before, the first imported hour showed the usage of the meter's whole life, and mixing imported and recorded hours caused the negative bars of [#30](https://github.com/kdeyev/eyeonwater/issues/30).
- Hours that EyeOnWater publishes more than two days late are no longer skipped, and longer outages are filled in.
- A replaced meter no longer shows as negative usage.

## 2.7.15

### Fixed

- **More private error logs.** With `pyonwater` 0.3.46, failed requests, validation errors and export failures report what went wrong without including raw response bodies in routine logs. Skipped CSV row warnings omit account and meter IDs ([kdeyev/pyonwater#73](https://github.com/kdeyev/pyonwater/pull/73)). Redact personal information from debug logs before sharing them.
- HACS and the English setup screen now both display **EyeOnWater** ([#199](https://github.com/kdeyev/eyeonwater/pull/199)). Thanks to @cybergrimes for both fixes.

There are no code or dependency changes since 2.7.15-beta.1.

## 2.7.15-beta.1

### Fixed

- Failed requests, validation errors and export failures no longer include raw response bodies in routine Home Assistant logs. Warnings for skipped CSV rows omit account and meter IDs ([kdeyev/pyonwater#73](https://github.com/kdeyev/pyonwater/pull/73)). **Debug logs may still contain personal information.** Redact them before sharing.
- HACS and the English setup screen now use the same **EyeOnWater** spelling ([#199](https://github.com/kdeyev/eyeonwater/pull/199)). Thanks to @cybergrimes for both fixes.

### Changed

- `pyonwater` 0.3.45 → **0.3.46**.

## 2.7.14

### Fixed

- **Historical imports now accept decimal commas** in readings and flow values, such as `11,265` ([#195](https://github.com/kdeyev/eyeonwater/issues/195)). If a previous import skipped rows, run `eyeonwater.import_historical_data` again for the affected period.
- After a successful manual import, the next poll skips readings already imported. Importing an older range does not move the last imported time backwards ([#177](https://github.com/kdeyev/eyeonwater/pull/177)).
- An empty response for today is logged at debug level while the utility is still posting readings. Missing data for earlier days still triggers a warning ([kdeyev/pyonwater#71](https://github.com/kdeyev/pyonwater/pull/71)).

### Changed

- `pyonwater` 0.3.42 → **0.3.45**. The integration still imports hourly data. There are no code changes since 2.7.14-beta.1.

## 2.7.14-beta.1

### Fixed

- **Historical imports now work for meters whose export CSVs use a decimal comma** (for example `11,265`). Previously every row was skipped with "could not convert string to float" ([#195](https://github.com/kdeyev/eyeonwater/issues/195), [kdeyev/pyonwater#72](https://github.com/kdeyev/pyonwater/pull/72)). `pyonwater` detects the decimal separator from the whole file. If the file is ambiguous, it picks the interpretation closest to the meter's current reading.
- **The next poll no longer re-imports data that `eyeonwater.import_historical_data` just imported.** The service now advances the same import watermark that polling uses. It only moves the watermark forward, so importing an older range doesn't cause newer points to be re-imported. Thanks to @disforw ([#177](https://github.com/kdeyev/eyeonwater/pull/177)).
- **No more nightly "Empty response from API … on <today>" warnings.** An empty response for today is normal until the day's readings are posted, so it is now logged at debug level. Empty responses for past days still log a warning ([kdeyev/pyonwater#71](https://github.com/kdeyev/pyonwater/pull/71)). Thanks to @meeowgler.

### Changed

- `pyonwater` 0.3.42 → **0.3.45**. Version 0.3.45 also lets callers choose the aggregation and units for `Meter.read_historical_data` ([kdeyev/pyonwater#65](https://github.com/kdeyev/pyonwater/pull/65)). The defaults are unchanged, and the integration still imports hourly data.

## 2.7.13

First stable release since 2.7.12. **Upgrade if you run Home Assistant 2026.11 or newer**: 2.7.12 can no longer import statistics there. This release collects 2.7.13-beta.1 through beta.4, whose individual entries follow.

### Fixed

- **Statistics import again on Home Assistant 2026.11 and newer.**
  - The cost statistic now declares `unit_class: None`, which Home Assistant requires in statistics metadata ([#190](https://github.com/kdeyev/eyeonwater/issues/190), [#191](https://github.com/kdeyev/eyeonwater/pull/191)). Thanks to @gjohansson-ST.
  - Hourly and quarter-hour data points now use top-of-interval timestamps. EyeOnWater labels such as `:59` were rejected with "Invalid timestamp: timestamps must be from the top of the hour" ([#193](https://github.com/kdeyev/eyeonwater/issues/193)).
- **No more "Detected blocking call to open" warning.** `pyonwater` now loads timezone data and parses export CSVs in worker threads instead of on the event loop ([#186](https://github.com/kdeyev/eyeonwater/issues/186), [#194](https://github.com/kdeyev/eyeonwater/issues/194)).
- **Meters using 10-cubic-meter billing units can now complete setup.**
- **Request URLs no longer contain a doubled slash.** The client also no longer tracks a sign-in cookie that was always empty, and sign-in now logs the cookies the session actually holds ([#180](https://github.com/kdeyev/eyeonwater/issues/180)).

### Changed

- **The minimum Home Assistant version is now 2025.11.0** (`hacs.json`). It is the first release that accepts `unit_class` in statistics metadata, which the volume statistic already relied on.
- `pyonwater` 0.3.37 → **0.3.42**.
- The README now explains why statistics are hourly, and the daily-lump symptom from versions before 2.6.0 ([#124](https://github.com/kdeyev/eyeonwater/issues/124), [#183](https://github.com/kdeyev/eyeonwater/pull/183)).

### Notes

- [#180](https://github.com/kdeyev/eyeonwater/issues/180) (sign-in failing with HTTP 400), listed as a known issue in 2.7.12, was closed after the reporter signed in again by re-entering their credentials. If sign-in fails for you, use the reauthentication prompt. If that doesn't help, please open a new issue.

## 2.7.13-beta.4

### Fixed

- **Cost statistics import again on Home Assistant 2026.12 and newer** ([#190](https://github.com/kdeyev/eyeonwater/issues/190), [#191](https://github.com/kdeyev/eyeonwater/pull/191)). Home Assistant now rejects statistics metadata without a `unit_class`, and the cost statistic had none. It now declares `unit_class: None`, since currencies have no unit converter. Thanks to @gjohansson-ST.

### Changed

- `hacs.json` now declares a minimum Home Assistant version of **2025.11.0**, the first release that accepts `unit_class` in statistics metadata, which the volume statistic already relied on.

## 2.7.13-beta.3

### Fixed

- **Historical data no longer performs timezone file I/O on Home Assistant's event loop.** `pyonwater` now resolves meter timezones and parses export CSV data in worker threads, preventing the blocking `open` warning reported in [#186](https://github.com/kdeyev/eyeonwater/issues/186).

## 2.7.13-beta.2

### Changed

- `pyonwater` 0.3.38 → **0.3.41**.

### Fixed

- **Meters using 10-cubic-meter billing units can now complete setup.** EyeOnWater's `10 CM` response unit is accepted and converted to native cubic meters correctly.
- **Historical interval timestamps are consistent.** Hourly and quarter-hour consumption data now use bucket-start timestamps, and export labels such as `:14`, `:29`, `:44`, and `:59` are normalized to their interval boundaries.

## 2.7.13-beta.1

### Changed

- `pyonwater` 0.3.37 → **0.3.38**.

### Fixed

- **Removed cookie tracking that never held anything.** The client stored `resp.cookies` from the sign-in response, but EyeOnWater sets its session cookie on an intermediate redirect, so that value was always empty and passing it back on every request did nothing. Authentication has in fact been carried by the HTTP session's cookie jar throughout. The dead attribute is gone, sign-in now logs the cookies the jar actually holds, and a session that cannot store cookies is now called out instead of failing silently. Thanks to @Spiff-of-Space for spotting this while testing 2.7.12 ([#180](https://github.com/kdeyev/eyeonwater/issues/180)).
- **Request URLs no longer contain a doubled slash.** The base URL ends with `/` while most endpoints begin with one, so requests went to `https://eyeonwater.com//api/...`. The server tolerated it, but it is no longer relied on.

### Known issues

- **Login is still broken for accounts migrated to EyeOnWater's new identity provider** ([#180](https://github.com/kdeyev/eyeonwater/issues/180)). Nothing in this release changes that. The work here improves diagnostics and removes a misleading code path found while investigating it.

## 2.7.12

First stable release since 2.7.8. Everything below shipped through the 2.7.9–2.7.12 betas.

### Added

- Three new binary sensors, all **disabled by default** so existing installations are unaffected ([#178](https://github.com/kdeyev/eyeonwater/pull/178)):
  - **Encoder Leak** — secondary leak indicator reported by the encoder
  - **Endpoint Reading Missed** — the meter endpoint failed to report on schedule
  - **Device Alert** — general device-level alert
- **Reauthentication flow.** When credentials stop being accepted, Home Assistant now prompts for a new password instead of leaving the integration broken. Previously the only recovery was deleting and re-adding it.

### Fixed

- **Setup failed completely for meters that omit the `flags` field** ([#179](https://github.com/kdeyev/eyeonwater/issues/179)). The field was mandatory in the API model, so one missing key produced a validation error and the account got no entities at all.
- **One malformed meter no longer takes down a whole account.** Meters that cannot be parsed are skipped with a warning; healthy meters on the same account still load. If every meter fails, the error is still raised.
- **Authentication failures are no longer silent** ([#180](https://github.com/kdeyev/eyeonwater/issues/180)). An unauthenticated session makes meter discovery return an empty list rather than an error, so setup used to complete "successfully" with zero entities and nothing in the UI indicating a problem. Discovering no meters now fails setup with an explanatory message.
- **Misleading diagnostics.** A 33 KB login page was logged as `Response: 200 (0 bytes)`, and `Successfully retrieved login token` was printed even when the login had failed. Both made the above far harder to diagnose.
- **Multi-day historical imports** now use the pyonwater export path ([#167](https://github.com/kdeyev/eyeonwater/pull/167)).
- **Historical data** uses the meter's own timezone when deciding which day is "today".

### Changed

- `pyonwater` 0.3.32 → **0.3.37**.
- The CI test workflow was pinned to `pyonwater==0.3.22`, four versions behind the shipped requirement, so tests did not run against the version users actually receive. All version pins now agree.

### Known issues

- **Login is broken for some accounts** ([#180](https://github.com/kdeyev/eyeonwater/issues/180)). EyeOnWater appears to be migrating authentication to a new identity provider, and the current login method stops working once an account is migrated. This release makes that failure visible and recoverable, but does **not** fix it. Investigation is ongoing.

---

> Entries for 2.6.1 through 2.7.11 were not recorded here at the time.
> See [GitHub Releases](https://github.com/kdeyev/eyeonwater/releases) for those versions.

---

## 2.6.0

### ⚠️ Breaking Changes

- **Statistic ID format changed:** The water usage statistic ID has changed from `sensor.eyeonwater:water_meter_xxxxx` to `eyeonwater:water_meter_xxxxx`. The source changed from `recorder` to `eyeonwater`. **You must reconfigure your Energy Dashboard and re-import historical data after upgrading.** See the [migration guide](README.md#migration-steps) for details.
- **Statistics API changed:** The integration now uses `async_add_external_statistics` instead of `async_import_statistics`, which eliminates negative water usage spikes caused by HA's internal statistics pipeline conflicting with retroactive data imports ([#30](https://github.com/kdeyev/eyeonwater/issues/30)).
- **Live sensor no longer has `state_class`:** The `sensor.water_meter_xxxxx` entity no longer carries a `state_class` attribute. This prevents HA from auto-compiling statistics for it, which was the root cause of the negative spikes. The sensor is now display-only; all statistics come from the external `eyeonwater:` statistic.

### Added

- 10 new diagnostic sensor entities (created only when the meter provides the data):
  - **Temperature sensors:** 7-day min, 7-day avg, 7-day max, latest avg (°C)
  - **Flow sensors:** usage this week, last week, this month, last month (meter's native unit)
  - **Battery sensor:** battery level (%)
  - **Signal sensor:** signal strength (dB)
- Description-based sensor pattern (`EyeOnWaterSensorDescription`) for cleaner sensor definitions.
- Conditional `StatisticMeanType.NONE` support for newer HA Core versions.

### Removed

- `EyeOnWaterStatistic` sensor entity — statistics are now imported directly by the coordinator, no dedicated sensor entity needed.

### Fixed

- Negative water usage values in Energy Dashboard ([#30](https://github.com/kdeyev/eyeonwater/issues/30)).
