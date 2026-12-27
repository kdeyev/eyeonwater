# Troubleshooting

## Common Issues

### Integration not found after installation

**Symptom:** After installing via HACS or manually, "EyeOnWater" doesn't appear in the Add Integration dialog.

**Solution:**
1. Verify the files are in `config/custom_components/eyeonwater/`.
2. Restart Home Assistant (a full restart, not just "Reload").
3. Clear your browser cache and hard-refresh the page.

---

### Login fails with valid credentials

**Symptom:** The config flow rejects your username/password even though they work on the EyeOnWater website.

**Solution:**
- Make sure your Home Assistant **country** setting matches your EyeOnWater account region (US vs. Canada). The integration uses `eyeonwater.com` for US and `eyeonwater.ca` for Canada.
- Check that your password doesn't contain characters that might be misinterpreted (try resetting it to a simple alphanumeric password).
- Check Home Assistant logs for the specific error message.

---

### No data in the Energy Dashboard

**Symptom:** The Energy Dashboard shows "No data" or empty graphs even after setup.

**Solution:**
1. Make sure you selected **`sensor.water_meter_xxxxx`**.
2. Wait about 20 minutes after the setup or a restart. Home Assistant has to record the sensor first.
3. Check that the sensor is enabled and that you did not exclude it from the [recorder](https://www.home-assistant.io/integrations/recorder/).
4. Run the [import action](historical-data.md). It shows a reason if it cannot import anything.

---

### Negative water usage spikes

**Symptom:** The Energy Dashboard shows negative consumption values.

**Solution:** Versions up to 2.5.x caused this. [Upgrade to v2.8](migration-v2.8.md) and use `sensor.water_meter_xxxxx` in the Energy Dashboard. If the sensor itself shows wrong values, run [Rebuild statistics](historical-data.md#rebuilding-damaged-statistics).

---

### One hour shows the usage of the meter's whole life

**Symptom:** The first hour of your history shows a huge bar.

**Solution:** The old `eyeonwater:water_meter_xxxxx` statistic does this. [Switch to the sensor](migration-v2.8.md).

---

### Usage is twice as high as expected

**Solution:** Both `eyeonwater:water_meter_xxxxx` and `sensor.water_meter_xxxxx` are selected in the Energy Dashboard. Remove the first one.

---

### A whole day of usage appears in a single hour

**Symptom:** The Energy Dashboard shows all of the previous day's water usage lumped into one bar (often at midnight), even though the EyeOnWater website shows the same day broken down hour by hour.

**Solution:** For the last 1-2 days this is normal. EyeOnWater publishes hourly details later than the current reading, and each hour is corrected when they arrive.

If older days still look like this, run the [import action](historical-data.md) and check the log for warnings from `eyeonwater`.

---

### Sensors show "Unavailable"

**Symptom:** The water meter sensor or diagnostic sensors show "Unavailable."

**Solution:**
- Check your internet connection and that EyeOnWater's website is accessible.
- Check Home Assistant logs (`Settings` → `System` → `Logs`, filter for `eyeonwater`) for API errors.
- The EyeOnWater service may be temporarily down — wait and try again.

---

### Diagnostic sensors not appearing

**Symptom:** You only see the main water meter sensor, not the temperature/flow/battery/signal sensors.

**Solution:** Diagnostic sensors are only created when the meter provides the corresponding data. Not all meters support all diagnostic data. If your meter doesn't report temperature or battery, those sensors won't appear.

---

## Getting Help

- Search [existing issues](https://github.com/kdeyev/eyeonwater/issues) on GitHub.
- Open a [new issue](https://github.com/kdeyev/eyeonwater/issues/new/choose) with your HA version, integration version, and relevant logs.
- Include logs from **Settings** → **System** → **Logs** (filter for `eyeonwater`).
