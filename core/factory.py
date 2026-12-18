from core.converter import Converter
from core.models import CadFormat, CadVersion
from core.registry import RouteRegistry
from engines.dwg import (
    DWG_TARGET_VERSIONS,
    DWG_TO_DXF_DIRECT_VERSIONS,
    DXF_TO_DXF_ACADSHARP_VERSIONS,
    DwgEngine,
)
from engines.dxf import DXF_SUPPORTED_TARGET_VERSIONS, DxfEngine
from engines.emf import EmfEngine, EmfOptions


def build_registry(emf_options: EmfOptions | None = None) -> RouteRegistry:
    registry = RouteRegistry()
    dxf_engine = DxfEngine()
    dwg_engine = DwgEngine(dxf_engine=dxf_engine)
    emf_engine = EmfEngine(dwg_engine=dwg_engine, options=emf_options)

    registry.register(CadFormat.DXF, CadFormat.EMF, emf_engine, None)
    registry.register(CadFormat.DWG, CadFormat.EMF, emf_engine, None)

    for version in DXF_SUPPORTED_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DXF, dxf_engine, version)

    for version in DXF_TO_DXF_ACADSHARP_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DXF, dwg_engine, version)

    for version in DWG_TARGET_VERSIONS:
        registry.register(CadFormat.DXF, CadFormat.DWG, dwg_engine, version)
        registry.register(CadFormat.DWG, CadFormat.DWG, dwg_engine, version)

    for version in DWG_TO_DXF_DIRECT_VERSIONS:
        registry.register(CadFormat.DWG, CadFormat.DXF, dwg_engine, version)

    registry.register(CadFormat.DWG, CadFormat.DXF, dwg_engine, CadVersion.R12)
    return registry


def build_converter(
    emf_options: EmfOptions | None = None,
    *,
    enable_validation: bool = True,
    bbox_rel_tolerance: float = 1e-3,
) -> Converter:
    return Converter(
        build_registry(emf_options=emf_options),
        enable_validation=enable_validation,
        bbox_rel_tolerance=bbox_rel_tolerance,
    )
