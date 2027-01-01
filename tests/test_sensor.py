"""Tests for EyeOnWater sensor entities."""

from unittest.mock import MagicMock

import pyonwater
import pytest
from homeassistant.components.sensor import SensorDeviceClass, SensorStateClass
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfTemperature,
    UnitOfVolume,
)
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from custom_components.eyeonwater.const import (
    DATA_COORDINATOR,
    DATA_SMART_METER,
    DOMAIN,
)
from custom_components.eyeonwater.sensor import (
    EyeOnWaterBatterySensor,
    EyeOnWaterSensor,
    EyeOnWaterTempSensor,
    async_setup_entry,
)
from custom_components.eyeonwater.statistic_helper import normalize_id

from .conftest import (
    MOCK_METER_UUID,
    FakeBattery,
    _make_meter,
)


@pytest.fixture
def coordinator() -> MagicMock:
    """Provide a mock coordinator."""
    coord = MagicMock(spec=DataUpdateCoordinator)
    coord.last_update_success = True
    coord.async_add_listener = MagicMock(return_value=lambda: None)
    return coord


# ---------- EyeOnWaterSensor ----------


class TestEyeOnWaterSensor:
    """Tests for the main water usage sensor."""

    def test_unique_id(self, coordinator) -> None:
        """Unique ID equals normalized meter UUID."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        assert sensor._attr_unique_id == normalize_id(MOCK_METER_UUID)

    def test_device_class(self, coordinator) -> None:
        """Device class must be WATER."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        assert sensor._attr_device_class == SensorDeviceClass.WATER

    def test_state_class(self, coordinator) -> None:
        """Home Assistant compiles statistics for the sensor."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        assert sensor.state_class == SensorStateClass.TOTAL_INCREASING

    def test_unit_gallons(self, coordinator) -> None:
        """GAL native unit maps to GALLONS."""
        meter = _make_meter(native_unit=pyonwater.NativeUnits.GAL)
        sensor = EyeOnWaterSensor(meter, coordinator)
        assert sensor._attr_native_unit_of_measurement == UnitOfVolume.GALLONS

    def test_unit_cubic_feet(self, coordinator) -> None:
        """CF native unit maps to CUBIC_FEET."""
        meter = _make_meter(native_unit=pyonwater.NativeUnits.CF)
        sensor = EyeOnWaterSensor(meter, coordinator)
        assert sensor._attr_native_unit_of_measurement == UnitOfVolume.CUBIC_FEET

    def test_available_follows_coordinator(self, coordinator) -> None:
        """Sensor availability follows coordinator.last_update_success."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        coordinator.last_update_success = True
        assert sensor.available is True
        coordinator.last_update_success = False
        assert sensor.available is False

    def test_native_value_returns_reading(self, coordinator) -> None:
        """native_value returns the meter reading value."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        value = sensor.native_value
        assert value == meter.reading.reading

    def test_native_value_returns_none_on_exception(self, coordinator) -> None:
        """native_value returns None when meter.reading raises."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        type(meter).reading = property(
            lambda _self: (_ for _ in ()).throw(
                pyonwater.EyeOnWaterException("Data was not fetched"),
            ),
        )
        assert sensor.native_value is None

    def test_extra_state_attributes(self, coordinator) -> None:
        """Extra state attributes include meter reading fields."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        attrs = sensor.extra_state_attributes
        assert "model" in attrs
        assert attrs["model"] == "TestModel"

    def test_device_info(self, coordinator) -> None:
        """Device info identifiers include the domain and normalized UUID."""
        meter = _make_meter()
        sensor = EyeOnWaterSensor(meter, coordinator)
        info = sensor._attr_device_info
        assert info is not None
        identifiers = info.get("identifiers")
        assert identifiers is not None
        assert (DOMAIN, normalize_id(MOCK_METER_UUID)) in identifiers


# ---------- EyeOnWaterTempSensor ----------


class TestEyeOnWaterTempSensor:
    """Tests for the temperature sensor."""

    def test_unique_id(self, coordinator) -> None:
        """Unique ID equals normalized UUID with _temperature suffix."""
        meter = _make_meter()
        sensor = EyeOnWaterTempSensor(meter, coordinator)
        assert sensor._attr_unique_id == f"{normalize_id(MOCK_METER_UUID)}_temperature"

    def test_device_class(self, coordinator) -> None:
        """Device class must be TEMPERATURE."""
        meter = _make_meter()
        sensor = EyeOnWaterTempSensor(meter, coordinator)
        assert sensor._attr_device_class == SensorDeviceClass.TEMPERATURE

    def test_unit(self, coordinator) -> None:
        """Native unit of measurement is CELSIUS."""
        meter = _make_meter()
        sensor = EyeOnWaterTempSensor(meter, coordinator)
        assert sensor._attr_native_unit_of_measurement == UnitOfTemperature.CELSIUS

    def test_native_value_none_when_no_temp(self, coordinator) -> None:
        """Returns None when no endpoint temperature sensor present."""
        meter = _make_meter()
        # Default FakeSensors has endpoint_temperature = None
        sensor = EyeOnWaterTempSensor(meter, coordinator)
        assert sensor.native_value is None

    def test_native_value_with_temp(self, coordinator) -> None:
        """Returns float value when endpoint temperature sensor is present."""
        meter = _make_meter()
        temp_mock = MagicMock()
        temp_mock.seven_day_min = 15.5
        meter.meter_info.sensors.endpoint_temperature = temp_mock

        sensor = EyeOnWaterTempSensor(meter, coordinator)
        assert sensor.native_value == 15.5


# ---------- EyeOnWaterBatterySensor ----------


class TestEyeOnWaterBatterySensor:
    """Tests for the battery level sensor."""

    def test_description(self, coordinator) -> None:
        """The sensor is a diagnostic battery percentage."""
        sensor = EyeOnWaterBatterySensor(_make_meter(), coordinator)
        assert sensor.unique_id == f"{normalize_id(MOCK_METER_UUID)}_battery_level"
        assert sensor.device_class == SensorDeviceClass.BATTERY
        assert sensor.native_unit_of_measurement == PERCENTAGE
        assert sensor.state_class == SensorStateClass.MEASUREMENT
        assert sensor.entity_category == EntityCategory.DIAGNOSTIC

    def test_native_value_follows_meter(self, coordinator) -> None:
        """The level is read from the latest meter data, which may lack it."""
        meter = _make_meter()
        sensor = EyeOnWaterBatterySensor(meter, coordinator)
        for battery, expected in (
            (FakeBattery(level=87), 87),
            (FakeBattery(level=0), 0),
            (FakeBattery(), None),
            (None, None),
        ):
            meter.meter_info.reading.battery = battery
            assert sensor.native_value == expected

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("battery", "created"),
        [
            (FakeBattery(level=87), True),
            (FakeBattery(level=0), True),
            (FakeBattery(), False),
            (None, False),
        ],
    )
    async def test_only_created_with_level(
        self,
        coordinator,
        battery: FakeBattery | None,
        created: bool,
    ) -> None:
        """Meters that do not report a battery level get no battery sensor."""
        meter = _make_meter()
        meter.meter_info.reading.battery = battery
        entry = MagicMock(entry_id="entry")
        hass = MagicMock()
        hass.data = {
            DOMAIN: {
                "entry": {
                    DATA_COORDINATOR: coordinator,
                    DATA_SMART_METER: MagicMock(meters=[meter]),
                },
            },
        }
        add_entities = MagicMock()
        await async_setup_entry(hass, entry, add_entities)
        entities = add_entities.call_args.args[0]
        assert created is any(
            isinstance(entity, EyeOnWaterBatterySensor) for entity in entities
        )
