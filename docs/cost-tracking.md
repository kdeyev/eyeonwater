# Water Cost Tracking

Home Assistant calculates the cost of your water from the water sensor and a price that you set in the Energy Dashboard.

## Setup

1. Go to **Settings** → **Dashboards** → **Energy** and edit your water source (`sensor.water_meter_xxxxx`).
2. Choose **Use a static price**, or **Use an entity with current price**.
3. Enter the price **per gallon**, or **per m³** if Home Assistant uses the metric system. The unit of the sensor does not matter.

Home Assistant then creates a cost sensor by itself.

- A new price applies to new usage only. Past costs stay as they are.
- Cost is calculated from the moment you set the price. There is no cost for imported history.
- Cost is added when the current reading changes, not in the exact hour the water was used.

## Converting the price on your bill

| Your bill says | Enter per gallon | Enter per m³ |
|---|---|---|
| $5.00 per 1,000 gallons | 5 ÷ 1000 = `0.005` | 5 ÷ 3.785 = `1.321` |
| $4.00 per CCF (100 ft³) | 4 ÷ 748.05 = `0.00535` | 4 ÷ 2.832 = `1.413` |
| $3.00 per m³ | 3 ÷ 264.17 = `0.01136` | `3.0` |

## Tiered rates

If the price depends on how much you used this month, let a template provide it:

1. Create a **Utility Meter** helper that counts `sensor.water_meter_xxxxx` monthly, for example `sensor.water_this_month`.
2. Add a template sensor with the current price:

   ```yaml
   template:
     - sensor:
         - name: "Water price"
           unit_of_measurement: "USD/gal"
           state: >
             {% set used = states('sensor.water_this_month') | float(0) %}
             {{ 0.005 if used < 4000 else 0.008 }}
   ```
3. Choose this sensor under **Use an entity with current price**.

## The old cost statistic

Versions 2.6 and 2.7 created `eyeonwater:water_cost_xxxxx`. If you use it, it keeps working during 2.8.x and will then be removed. It has two known problems that will not be fixed:

- After a price change the cost jumps once, because the new price is applied to the whole meter reading.
- The price is per *native* unit of the meter, even if you chose another display unit.
