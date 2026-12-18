from dataclasses import dataclass

from core.models import CadFormat, CadVersion
from engines.base import ConversionEngine


@dataclass(frozen=True, slots=True)
class RouteKey:
    source_format: CadFormat
    target_format: CadFormat
    target_version: CadVersion | None = None


class RouteRegistry:
    def __init__(self) -> None:
        self._routes: dict[RouteKey, ConversionEngine] = {}

    def register(
        self,
        source_format: CadFormat,
        target_format: CadFormat,
        engine: ConversionEngine,
        target_version: CadVersion | None = None,
    ) -> None:
        key = RouteKey(source_format, target_format, target_version)
        self._routes[key] = engine

    def resolve(
        self,
        source_format: CadFormat,
        target_format: CadFormat,
        target_version: CadVersion | None = None,
    ) -> ConversionEngine | None:
        return self._routes.get(RouteKey(source_format, target_format, target_version))

    def list_routes(self) -> list[RouteKey]:
        return list(self._routes.keys())