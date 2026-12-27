# Historical Data

## Importing history

New installations download the last 30 days automatically, about 20 minutes after the setup. To get more:

1. Go to **Developer Tools** → **Actions**.
2. Select **EyeOnWater: Import historical data**.
3. Enter the number of **days**, for example `365`, and run the action.

![Import Historical Data service](img/08-import-historical-data.png)

You can run it as often as you want and for any range. Overlapping hours are updated, not duplicated. If something goes wrong, the action shows the reason.

## Rebuilding damaged statistics

**EyeOnWater: Rebuild statistics** deletes the statistics of the water sensor and creates them again from downloaded history. Use it only if the Energy Dashboard shows wrong values that an import does not correct.

- **History older than the number of days you enter is lost.**
- Nothing is deleted if the download fails.
- The new history appears about 20 minutes later.

## How it works

EyeOnWater updates the current reading often, but publishes detailed hourly readings up to two days later. Home Assistant expects sensors to report what happens now, so late readings need special care:

1. Home Assistant records the **current reading** of `sensor.water_meter_xxxxx` and calculates usage from it, as for any meter.
2. When the **detailed readings** arrive, the integration replaces the rough hourly values. The total stays the same, only the split between hours changes.
3. When you import **older history**, the integration adds it in front and raises all later totals by the same amount.

### Why there were negative spikes

For every hour, Home Assistant stores the meter reading and a running total of the usage. The total starts at 0 when it sees the meter for the first time. Early versions imported the *meter reading* as total. Where imported and recorded hours met, the total fell by the whole meter reading, which showed as a huge negative bar ([#30](https://github.com/kdeyev/eyeonwater/issues/30)).

Versions 2.6 and 2.7 avoided this with a second, separate statistic. Since 2.8 the imported hours use the same starting point as Home Assistant, so one sensor is enough.

### Safeguards

- Only hours that Home Assistant has finished are imported. Otherwise it could lose that hour for all sensors.
- Detailed readings that are newer than the current reading have to wait.
- Detailed readings that do not fit the current reading at all are not imported, and a warning is logged. This is normal for a few days after your meter was replaced.
- After an outage, missing hours are downloaded.
