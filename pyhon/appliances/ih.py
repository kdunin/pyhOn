from typing import Any, Dict

from pyhon.appliances.base import ApplianceBase

_ZONES = range(1, 5)
_ZONE_VALUES = ("power", "temp", "remainingTimeHH", "remainingTimeMM")


class Appliance(ApplianceBase):
    def _zones(self) -> range | list[int]:
        return [self.parent.zone] if self.parent.zone else _ZONES

    def attributes(self, data: Dict[str, Any]) -> Dict[str, Any]:
        data = super().attributes(data)
        parameters = data.get("parameters", {})
        if not self.parent.connection:
            for zone in self._zones():
                for name in ("onOffStatus", *_ZONE_VALUES):
                    if (parameter := parameters.get(f"{name}Z{zone}")) is not None:
                        parameter.value = "0"
        data["active"] = any(
            (parameter := parameters.get(f"onOffStatusZ{zone}")) is not None
            and parameter.value == 1
            for zone in self._zones()
        )
        return data
