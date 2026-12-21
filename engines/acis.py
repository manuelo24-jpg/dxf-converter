import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from ezdxf.acis import const as acis_const
from ezdxf.acis import sab as acis_sab
from ezdxf.acis import sat as acis_sat
from ezdxf.document import Drawing
from ezdxf.entities.acis import Region
from ezdxf.layouts.layout import Modelspace
from ezdxf.math import Matrix44, Vec3

AcisEntityRecord = acis_sat.SatEntity | acis_sab.SabEntity

ACIS_3D_ENTITIES: frozenset[str] = frozenset(
    {
        "3DSOLID",
        "BODY",
        "SURFACE",
        "PLANESURFACE",
        "EXTRUDEDSURFACE",
        "LOFTEDSURFACE",
        "REVOLVEDSURFACE",
        "SWEPTSURFACE",
    }
)

ACIS_ALL_ENTITIES: frozenset[str] = ACIS_3D_ENTITIES | frozenset({"REGION"})


@dataclass(slots=True)
class RegionExtractionResult:
    regions_total: int = 0
    regions_exploded: int = 0
    regions_failed: int = 0
    edges_created: int = 0
    unsupported_curves: dict[str, int] = field(default_factory=dict)
    infos: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def find_acis_3d_entities(msp: Modelspace) -> dict[str, int]:
    counts = Counter(
        entity.dxftype()
        for entity in msp
        if entity.dxftype() in ACIS_3D_ENTITIES
    )
    return dict(sorted(counts.items()))


def explode_regions_in_drawing(doc: Drawing) -> RegionExtractionResult:
    return extract_region_edges_to_msp(doc.modelspace(), remove_regions=True)


def extract_region_edges_to_msp(
    msp: Modelspace,
    *,
    remove_regions: bool = False,
) -> RegionExtractionResult:
    regions = [entity for entity in msp if isinstance(entity, Region)]
    if not regions:
        return RegionExtractionResult()

    result = RegionExtractionResult(regions_total=len(regions))
    unsupported_curves: Counter[str] = Counter()

    for region in regions:
        base_attribs = _copy_basic_dxf_attribs(region)
        acis_entities = _parse_region_acis_entities(region)
        if acis_entities is None:
            result.regions_failed += 1
            continue

        transform = _extract_body_transform(acis_entities)
        edges_added, skipped = _add_acis_edges_to_msp(
            msp=msp,
            acis_entities=acis_entities,
            base_attribs=base_attribs,
            transform=transform,
        )
        unsupported_curves.update(skipped)
        if edges_added > 0:
            result.regions_exploded += 1
            result.edges_created += edges_added
            if remove_regions:
                msp.delete_entity(region)
        else:
            result.regions_failed += 1

    result.unsupported_curves = dict(sorted(unsupported_curves.items()))

    if result.regions_exploded > 0:
        result.infos.append(
            f"Se extrajeron {result.edges_created} arista(s) 2D de "
            f"{result.regions_exploded} entidad(es) ACIS REGION."
        )
    if result.unsupported_curves:
        summary = ", ".join(
            f"{ctype} ({count})" for ctype, count in result.unsupported_curves.items()
        )
        result.warnings.append(
            f"Curvas ACIS dentro de REGION no soportadas en extracción 2D: {summary}."
        )
    if result.regions_failed > 0:
        result.warnings.append(
            f"Entidades ACIS REGION que no se pudieron descomponer a 2D: REGION ({result.regions_failed})."
        )
    return result


def _copy_basic_dxf_attribs(region: Region) -> dict[str, Any]:
    attribs: dict[str, Any] = {"layer": str(region.dxf.get("layer", "0"))}
    if region.dxf.hasattr("color"):
        attribs["color"] = int(region.dxf.color)
    if region.dxf.hasattr("linetype"):
        attribs["linetype"] = str(region.dxf.linetype)
    return attribs


def _parse_region_acis_entities(region: Region) -> Sequence[AcisEntityRecord] | None:
    try:
        if region.has_binary_data:
            try:
                return acis_sab.parse_sab(region.sab).entities
            except (acis_const.ParsingError, ValueError, TypeError, IndexError):
                # Respaldo: algunos adaptadores (ej. ACadSharp) escriben texto SAT en el campo SAB
                text = region.sab.decode("ascii", errors="strict")
                return acis_sat.parse_sat(text.splitlines()).entities
        if region.sat:
            return acis_sat.parse_sat(region.sat).entities
    except (acis_const.ParsingError, UnicodeDecodeError, ValueError, TypeError, IndexError):
        return None
    return None


def _acis_value(item: Any) -> Any:
    if isinstance(item, acis_sab.Token):
        return item.value
    return item


def _acis_float(item: Any) -> float:
    return float(_acis_value(item))


def _leading_floats(data: Sequence[Any], count: int) -> list[float] | None:
    result: list[float] = []
    for item in data:
        if isinstance(item, (acis_sat.SatEntity, acis_sab.SabEntity)):
            continue
        try:
            result.append(_acis_float(item))
        except (TypeError, ValueError):
            break
        if len(result) == count:
            return result
    return None


def _extract_body_transform(acis_entities: Sequence[AcisEntityRecord]) -> Matrix44 | None:
    for ent in acis_entities:
        if ent.name != "body":
            continue
        for item in ent.data:
            if isinstance(item, (acis_sat.SatEntity, acis_sab.SabEntity)) and item.name == "transform":
                nums = _leading_floats(item.data, 13)
                if nums is not None:
                    scale = nums[12]
                    # ACIS transform: 3x3 row-major rotation + translation + scale
                    return Matrix44(
                        [
                            nums[0] * scale, nums[3] * scale, nums[6] * scale, 0.0,
                            nums[1] * scale, nums[4] * scale, nums[7] * scale, 0.0,
                            nums[2] * scale, nums[5] * scale, nums[8] * scale, 0.0,
                            nums[9], nums[10], nums[11], 1.0,
                        ]
                    )
    return None


def _add_acis_edges_to_msp(
    msp: Modelspace,
    acis_entities: Sequence[AcisEntityRecord],
    base_attribs: dict[str, Any],
    transform: Matrix44 | None,
) -> tuple[int, Counter[str]]:
    added = 0
    skipped: Counter[str] = Counter()

    for ent in acis_entities:
        if ent.name != "edge":
            continue

        verts = [
            item
            for item in ent.data
            if isinstance(item, (acis_sat.SatEntity, acis_sab.SabEntity)) and item.name == "vertex"
        ]
        curve = next(
            (
                item
                for item in ent.data
                if isinstance(item, (acis_sat.SatEntity, acis_sab.SabEntity))
                and item.name.endswith("-curve")
            ),
            None,
        )
        if len(verts) < 2 or curve is None:
            continue

        start_pt = _vertex_point(verts[0])
        end_pt = _vertex_point(verts[1])
        if start_pt is None or end_pt is None:
            continue

        if curve.name == "straight-curve":
            p1 = transform.transform(start_pt) if transform is not None else start_pt
            p2 = transform.transform(end_pt) if transform is not None else end_pt
            msp.add_line(p1, p2, dxfattribs=dict(base_attribs))
            added += 1
        elif curve.name == "ellipse-curve":
            if _add_acis_ellipse_edge(
                msp=msp,
                curve_data=curve.data,
                start_pt=start_pt,
                end_pt=end_pt,
                reversed_sense=any(_acis_value(item) == "reversed" for item in ent.data),
                base_attribs=base_attribs,
                transform=transform,
            ):
                added += 1
            else:
                skipped["ellipse-curve"] += 1
        else:
            skipped[curve.name] += 1

    return added, skipped


def _vertex_point(vertex: AcisEntityRecord) -> Vec3 | None:
    point_ent = next(
        (
            item
            for item in vertex.data
            if isinstance(item, (acis_sat.SatEntity, acis_sab.SabEntity)) and item.name == "point"
        ),
        None,
    )
    if point_ent is None:
        return None
    coords = _leading_floats(point_ent.data, 3)
    if coords is None:
        return None
    return Vec3(coords[0], coords[1], coords[2])


def _add_acis_ellipse_edge(
    msp: Modelspace,
    curve_data: Sequence[Any],
    start_pt: Vec3,
    end_pt: Vec3,
    reversed_sense: bool,
    base_attribs: dict[str, Any],
    transform: Matrix44 | None,
) -> bool:
    nums = _leading_floats(curve_data, 10)
    if nums is None:
        return False
    try:
        center = Vec3(nums[0], nums[1], nums[2])
        normal = Vec3(nums[3], nums[4], nums[5]).normalize()
        major_axis = Vec3(nums[6], nums[7], nums[8])
        ratio = nums[9]
    except ZeroDivisionError:
        return False

    if major_axis.magnitude_square <= 1e-12 or ratio <= 0.0:
        return False

    minor_axis = normal.cross(major_axis) * ratio
    if minor_axis.magnitude_square <= 1e-12:
        return False

    is_closed = start_pt.isclose(end_pt, abs_tol=1e-6)

    if transform is not None:
        center = transform.transform(center)
        major_axis = transform.transform_direction(major_axis)
        normal = transform.transform_direction(normal).normalize()
        start_pt = transform.transform(start_pt)
        end_pt = transform.transform(end_pt)
        minor_axis = normal.cross(major_axis) * ratio

    # Si es un círculo/arco en el plano XY (ratio ≈ 1 y normal paralela a Z),
    # generar CIRCLE o ARC nativo (compatible con R12 y todos los visores CAD).
    is_circle = abs(ratio - 1.0) <= 1e-6
    is_xy_plane = abs(normal.x) <= 1e-6 and abs(normal.y) <= 1e-6 and abs(normal.z) > 0.999999
    if is_circle and is_xy_plane:
        radius = major_axis.magnitude
        if is_closed:
            msp.add_circle(center=center, radius=radius, dxfattribs=dict(base_attribs))
            return True

        # En XY estándar (extrusión +Z), ARC barre en sentido antihorario (+Z).
        # Si normal.z < 0 o reversed_sense (XOR), el barrido ACIS es horario en XY,
        # por lo que en ARC (+Z) el ángulo inicial y final se intercambian.
        sweep_cw_in_xy = (normal.z < 0.0) != reversed_sense
        p_from, p_to = (end_pt, start_pt) if sweep_cw_in_xy else (start_pt, end_pt)
        start_angle = math.degrees(math.atan2(p_from.y - center.y, p_from.x - center.x))
        end_angle = math.degrees(math.atan2(p_to.y - center.y, p_to.x - center.x))
        msp.add_arc(
            center=center,
            radius=radius,
            start_angle=start_angle,
            end_angle=end_angle,
            dxfattribs=dict(base_attribs),
        )
        return True

    def _param(pt: Vec3) -> float:
        rel = pt - center
        x = rel.dot(major_axis) / major_axis.magnitude_square
        y = rel.dot(minor_axis) / minor_axis.magnitude_square
        return math.atan2(y, x)

    if is_closed:
        start_param = 0.0
        end_param = math.tau
    else:
        t1 = _param(start_pt)
        t2 = _param(end_pt)
        start_param, end_param = (t2, t1) if reversed_sense else (t1, t2)

    attribs = dict(base_attribs)
    attribs["extrusion"] = normal
    msp.add_ellipse(
        center=center,
        major_axis=major_axis,
        ratio=ratio,
        start_param=start_param,
        end_param=end_param,
        dxfattribs=attribs,
    )
    return True
