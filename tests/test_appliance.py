"""Regression tests for HonAppliance attribute access.

These cover a bug where dotted-path lookups (e.g.
"attributes.parameters.onOffStatus") returned the raw internal
HonAttribute wrapper instead of its unwrapped value, while the
equivalent undotted lookup ("onOffStatus") already unwrapped it. Any
caller comparing the result to a scalar (as Home Assistant's binary
sensors do via `on_value`) silently always mismatched, regardless of
the appliance's real state.
"""

from pyhon.appliance import HonAppliance
from pyhon.attributes import HonAttribute


def make_appliance(zone: int = 0) -> HonAppliance:
    appliance = HonAppliance(
        None,
        {"applianceTypeId": 3, "macAddress": "aa-bb-cc-dd-ee-ff", "zone": "4"},
        zone=zone,
    )
    appliance._attributes = {
        "parameters": {
            "onOffStatusZ1": HonAttribute("1"),
            "onOffStatusZ2": HonAttribute("0"),
            "hotStatusZ1": HonAttribute("1"),
            "powerZ1": HonAttribute("6"),
        },
        "lastConnEvent": {"category": "CONNECTED"},
    }
    return appliance


def test_undotted_parameter_returns_unwrapped_value():
    appliance = make_appliance(zone=1)
    value = appliance.get("onOffStatus")
    assert value == 1
    assert isinstance(value, (int, float))


def test_dotted_parameter_returns_unwrapped_value():
    """Regression test: this used to return a raw HonAttribute object."""
    appliance = make_appliance(zone=1)
    value = appliance.get("attributes.parameters.onOffStatus")
    assert value == 1
    assert isinstance(value, (int, float))
    assert not isinstance(value, HonAttribute)


def test_dotted_and_undotted_parameter_access_agree():
    appliance = make_appliance(zone=1)
    assert appliance.get("onOffStatus") == appliance.get(
        "attributes.parameters.onOffStatus"
    )


def test_zone_suffix_applied_to_dotted_lookup():
    zone1 = make_appliance(zone=1)
    zone2 = make_appliance(zone=2)
    assert zone1.get("attributes.parameters.onOffStatus") == 1
    assert zone2.get("attributes.parameters.onOffStatus") == 0


def test_zone_suffix_applied_to_undotted_lookup():
    zone1 = make_appliance(zone=1)
    zone2 = make_appliance(zone=2)
    assert zone1.get("onOffStatus") == 1
    assert zone2.get("onOffStatus") == 0


def test_missing_dotted_key_returns_default():
    appliance = make_appliance(zone=1)
    assert appliance.get("attributes.parameters.doesNotExist") is None
    assert appliance.get("attributes.parameters.doesNotExist", "fallback") == "fallback"


def test_missing_undotted_key_returns_default():
    appliance = make_appliance(zone=1)
    assert appliance.get("doesNotExist") is None
    assert appliance.get("doesNotExist", "fallback") == "fallback"


def test_dotted_lookup_falls_back_to_unzoned_key_when_not_zone_specific():
    """Not every attribute has a per-zone variant (e.g. connection status
    is device-wide). A zone sub-device must still resolve it via the
    unzoned key instead of raising because "...categoryZ1" doesn't exist.
    """
    appliance = make_appliance(zone=1)
    assert appliance.get("attributes.lastConnEvent.category") == "CONNECTED"


def test_undotted_lookup_falls_back_to_unzoned_key_when_not_zone_specific():
    appliance = make_appliance(zone=1)
    appliance._attributes["sharedFlag"] = "yes"
    assert appliance.get("sharedFlag") == "yes"


def test_zoned_key_still_preferred_over_unzoned_when_both_exist():
    appliance = make_appliance(zone=1)
    appliance._attributes["parameters"]["ambiguousZ1"] = HonAttribute("1")
    appliance._attributes["parameters"]["ambiguous"] = HonAttribute("0")
    assert appliance.get("ambiguous") == 1


def test_bracket_access_matches_get_for_dotted_key():
    appliance = make_appliance(zone=1)
    assert appliance["attributes.parameters.onOffStatus"] == appliance.get(
        "attributes.parameters.onOffStatus"
    )


def test_mqtt_status_update_adds_unknown_parameter():
    """Regression test: an unknown parName used to raise KeyError and drop the update."""
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from pyhon.connection.mqtt import MQTTClient

    appliance = make_appliance()
    appliance.info["topics"] = {"subscribe": ["t/appliancestatus"]}
    appliance.sync_params_to_command = MagicMock()
    client = MQTTClient.__new__(MQTTClient)
    client._appliances = [appliance]
    client._hon = MagicMock()
    payload = b'{"parameters": [{"parName": "newPar", "parNewVal": "7"}]}'
    data = SimpleNamespace(
        publish_packet=SimpleNamespace(payload=payload, topic="t/appliancestatus")
    )
    client._on_publish_received(data)
    assert appliance.attributes["parameters"]["newPar"].value == 7


def test_connectivity_and_features_from_unified_api():
    appliance = HonAppliance(
        None,
        {
            "applianceTypeId": 3,
            "macAddress": "aa",
            "connectivity": "wifi|ble",
            "sections": {"chatbot": True, "demo": False},
        },
    )
    assert appliance.connectivity == ["wifi", "ble"]
    assert appliance.features == {"chatbot": True, "demo": False}
    assert appliance.supports("chatbot") and not appliance.supports("demo")
    assert not appliance.supports("missing")
    bare = HonAppliance(None, {"applianceTypeId": 3, "macAddress": "aa"})
    assert bare.connectivity == [] and bare.features == {}


def _ih_hook(zone: int, connected: bool):
    from pyhon.appliances.ih import Appliance

    parent = make_appliance(zone=zone)
    parent._connection = connected
    return parent, Appliance(parent)


def test_ih_active_follows_zone():
    parent, hook = _ih_hook(zone=1, connected=True)
    assert hook.attributes(parent._attributes)["active"] is True
    parent, hook = _ih_hook(zone=2, connected=True)
    assert hook.attributes(parent._attributes)["active"] is False
    parent, hook = _ih_hook(zone=0, connected=True)
    assert hook.attributes(parent._attributes)["active"] is True


def test_ih_disconnected_zeroes_zone_values():
    parent, hook = _ih_hook(zone=1, connected=False)
    data = hook.attributes(parent._attributes)
    assert data["active"] is False
    assert data["parameters"]["powerZ1"].value == 0


# --- ports of pyhon-revived fixes -------------------------------------------


def _command(parameters):
    from pyhon.commands import HonCommand

    return HonCommand("settings", {"parameters": parameters}, make_appliance())


def test_optional_parameter_without_value_is_not_sent():
    command = _command(
        {
            "mand": {"typology": "fixed", "fixedValue": "1", "mandatory": 1},
            "opt": {
                "typology": "range",
                "minimumValue": "0",
                "maximumValue": "9",
                "incrementValue": "1",
            },
            "dflt": {"typology": "fixed", "fixedValue": "2"},
        }
    )
    groups = command.parameter_groups["parameters"]
    assert "opt" not in groups and {"mand", "dflt"} <= set(groups)
    command.parameters["opt"].value = 4
    assert "opt" in command.parameter_groups["parameters"]


def test_send_specific_sends_only_changed_and_mandatory():
    command = _command(
        {
            "mand": {"typology": "fixed", "fixedValue": "1", "mandatory": 1},
            "a": {"typology": "fixed", "fixedValue": "2"},
            "b": {"typology": "fixed", "fixedValue": "3"},
        }
    )
    sent = {}

    async def fake_send(params):
        sent.update(params)
        return True

    command.send_parameters = fake_send
    import asyncio

    asyncio.run(command.send_specific(["a"]))
    assert set(sent) == {"mand", "a"}


def test_reported_range_value_is_rounded_to_step():
    from pyhon.parameter.range import HonParameterRange

    setting = HonParameterRange(
        "t", {"minimumValue": "2", "maximumValue": "14", "incrementValue": "1"}, "p"
    )
    HonAppliance._set_reported_range_value(setting, 7.8)
    assert setting.value == 8


def test_reported_value_outside_program_limits_resets_limits():
    from pyhon.parameter.range import HonParameterRange

    setting = HonParameterRange(
        "t", {"minimumValue": "0", "maximumValue": "10", "incrementValue": "1"}, "p"
    )
    setting.max = 5  # limit left behind by a previously started program
    HonAppliance._set_reported_range_value(setting, 9)
    assert setting.value == 9


def test_str_to_float_keeps_fractional_floats():
    from pyhon.helper import str_to_float

    assert str_to_float(7.5) == 7.5
    assert str_to_float(7.0) == 7 and isinstance(str_to_float(7.0), int)
    assert str_to_float("7,5") == 7.5


def test_mqtt_update_reaches_every_zone_appliance():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from pyhon.connection.mqtt import MQTTClient

    appliances = [make_appliance(zone=z) for z in (0, 1, 2)]
    for a in appliances:
        a.info["topics"] = {"subscribe": ["t/appliancestatus"]}
        a.sync_params_to_command = MagicMock()
    client = MQTTClient.__new__(MQTTClient)
    client._appliances = appliances
    client._hon = MagicMock()
    payload = b'{"parameters": [{"parName": "newPar", "parNewVal": "7"}]}'
    client._on_publish_received(
        SimpleNamespace(
            publish_packet=SimpleNamespace(payload=payload, topic="t/appliancestatus")
        )
    )
    assert all(a.attributes["parameters"]["newPar"].value == 7 for a in appliances)
    client._hon.notify.assert_called_once()


# --- second batch of pyhon-revived ports ------------------------------------


def test_update_parameters_resolves_option_aliases():
    appliance = make_appliance()
    appliance._appliance_model = {"options": {"opt1": "powerZ1"}}
    appliance.update_parameters([{"parName": "opt1", "parNewVal": "9"}])
    assert appliance.attributes["parameters"]["powerZ1"].value == 9
    assert "opt1" not in appliance.attributes["parameters"]


def test_enum_accepts_value_with_different_case():
    from pyhon.parameter.enum import HonParameterEnum

    enum = HonParameterEnum("x", {"enumValues": ["A", "b"], "defaultValue": "A"}, "p")
    enum.value = "a"
    assert enum.value == "a"


def test_trigger_lookup_is_case_insensitive():
    from pyhon.parameter.fixed import HonParameterFixed

    calls = []
    param = HonParameterFixed("x", {"fixedValue": "1"}, "p")
    param.add_trigger("ABC", calls.append, "rule")
    param.value = "abc"
    assert calls == ["rule"]


def test_mqtt_status_recomputes_derived_attributes():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from pyhon.connection.mqtt import MQTTClient

    appliance = make_appliance()
    appliance.info["topics"] = {"subscribe": ["t/appliancestatus"]}
    appliance.sync_params_to_command = MagicMock()
    appliance.refresh_derived_attributes = MagicMock()
    client = MQTTClient.__new__(MQTTClient)
    client._appliances = [appliance]
    client._hon = MagicMock()
    payload = b'{"parameters": [{"parName": "powerZ1", "parNewVal": "3"}]}'
    client._on_publish_received(
        SimpleNamespace(
            publish_packet=SimpleNamespace(payload=payload, topic="t/appliancestatus")
        )
    )
    appliance.refresh_derived_attributes.assert_called_once()


def test_connection_setter_keeps_last_conn_event_in_step():
    appliance = make_appliance()
    appliance.connection = False
    assert appliance.attributes["lastConnEvent"]["category"] == "DISCONNECTED"
    appliance.connection = True
    assert appliance.attributes["lastConnEvent"]["category"] == "CONNECTED"


def test_mqtt_status_message_marks_appliance_online():
    from types import SimpleNamespace
    from unittest.mock import MagicMock

    from pyhon.connection.mqtt import MQTTClient

    appliance = make_appliance()
    appliance.connection = False
    appliance.info["topics"] = {"subscribe": ["t/appliancestatus"]}
    appliance.sync_params_to_command = MagicMock()
    client = MQTTClient.__new__(MQTTClient)
    client._appliances = [appliance]
    client._hon = MagicMock()
    payload = b'{"parameters": [{"parName": "powerZ1", "parNewVal": "3"}]}'
    client._on_publish_received(
        SimpleNamespace(
            publish_packet=SimpleNamespace(payload=payload, topic="t/appliancestatus")
        )
    )
    assert appliance.connection is True


def test_laundry_hooks_detect_pause():
    import importlib

    for module in ("td", "wd", "wm"):
        appliance = make_appliance()
        appliance._attributes = {"parameters": {"machMode": HonAttribute("3")}}
        hook = importlib.import_module(f"pyhon.appliances.{module}").Appliance(
            appliance
        )
        assert hook.attributes(appliance._attributes)["pause"] is True
        appliance._attributes = {"parameters": {"machMode": HonAttribute("1")}}
        assert hook.attributes(appliance._attributes)["pause"] is False
