import re
import unicodedata
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field

from ezdxf.document import Drawing
from ezdxf.entities.dxfgfx import DXFGraphic

DEFAULT_REINFORCEMENT_LAYER_TOKENS: tuple[str, ...] = (
    # ES
    "REFUERZ",
    "ACERO",
    "ARMADURA",
    # DE
    "STAHL",
    "ARMIER",
    "VERSTARK",
    "VERSTAERK",
    "AUSSTEIF",
    # EN
    "REINF",
    "STEEL",
    "STIFFEN",
    "ARMATURE",
    # FR
    "RENFORT",
    "ACIER",
    # IT
    "RINFORZ",
    "ACCIAIO",
    "ARMATURA",
    # PT
    "REFORC",
    # PL
    "WZMOCN",
    "ZBROJEN",
    "STALOW",
    # NL
    "VERSTERK",
    "STAAL",
)

DEFAULT_REINFORCEMENT_EXACT_WORDS: tuple[str, ...] = (
    "STAL",
    "ACO",
)

DEFAULT_DASHED_LINETYPE_TOKENS: tuple[str, ...] = (
    "DASH",
    "HIDDEN",
    "TRAZO",
    "DISCONTIN",
    "ACAD_ISO02",
    "ACAD_ISO03",
)

DASHED_LINETYPE_ENTITY_TYPES: frozenset[str] = frozenset(
    {
        "LINE",
        "LWPOLYLINE",
        "POLYLINE",
        "ARC",
        "CIRCLE",
    }
)

_INTERNAL_BLOCK_PREFIXES: tuple[str, ...] = ("*MODEL_SPACE", "*PAPER_SPACE")
_WORD_SPLIT_RE = re.compile(r"[^A-Z0-9]+")


@dataclass(slots=True)
class ReinforcementFilterResult:
    removed_count: int = 0
    removed_by_layer: dict[str, int] = field(default_factory=dict)
    removed_by_reason: dict[str, int] = field(default_factory=dict)
    infos: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def _normalize_text(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    without_marks = "".join(ch for ch in decomposed if unicodedata.category(ch) != "Mn")
    return without_marks.upper()


def _matches_reinforcement_name(
    name: str,
    *,
    layer_tokens: tuple[str, ...],
    exact_words: frozenset[str],
) -> bool:
    normalized = _normalize_text(name)
    if not normalized:
        return False
    if any(token in normalized for token in layer_tokens):
        return True
    if exact_words:
        words = _WORD_SPLIT_RE.split(normalized)
        if any(word in exact_words for word in words if word):
            return True
    return False


def strip_reinforcement(
    doc: Drawing,
    *,
    layer_tokens: Sequence[str] = DEFAULT_REINFORCEMENT_LAYER_TOKENS,
    exact_words: Sequence[str] = DEFAULT_REINFORCEMENT_EXACT_WORDS,
    linetype_tokens: Sequence[str] = DEFAULT_DASHED_LINETYPE_TOKENS,
) -> ReinforcementFilterResult:
    normalized_layer_tokens = tuple(
        norm for t in layer_tokens if (norm := _normalize_text(t))
    )
    normalized_exact_words = frozenset(
        norm for w in exact_words if (norm := _normalize_text(w))
    )
    normalized_lt_tokens = tuple(
        norm for t in linetype_tokens if (norm := _normalize_text(t))
    )

    layer_linetypes = _build_layer_linetype_map(doc)
    msp = doc.modelspace()

    to_delete: list[DXFGraphic] = []
    removed_by_layer: Counter[str] = Counter()
    removed_by_reason: Counter[str] = Counter()
    blocks_with_reinforcement: set[str] = set()

    for entity in msp:
        layer_name = str(entity.dxf.get("layer", "0"))
        entity_type = entity.dxftype()

        if entity_type == "INSERT":
            reason, mixed_block_name = _classify_insert(
                doc=doc,
                entity=entity,
                layer_name=layer_name,
                layer_tokens=normalized_layer_tokens,
                exact_words=normalized_exact_words,
            )
            if reason is not None:
                to_delete.append(entity)
                removed_by_layer[layer_name] += 1
                removed_by_reason[reason] += 1
            elif mixed_block_name is not None:
                blocks_with_reinforcement.add(mixed_block_name)
            continue

        matches_layer = _matches_reinforcement_name(
            layer_name,
            layer_tokens=normalized_layer_tokens,
            exact_words=normalized_exact_words,
        )

        matches_linetype = False
        if entity_type in DASHED_LINETYPE_ENTITY_TYPES:
            effective_lt = _resolve_effective_linetype(entity, layer_name, layer_linetypes)
            lt_norm = _normalize_text(effective_lt)
            matches_linetype = any(token in lt_norm for token in normalized_lt_tokens)

        if matches_layer and matches_linetype:
            reason = "layer+linetype"
        elif matches_layer:
            reason = "layer"
        elif matches_linetype:
            reason = "linetype"
        else:
            reason = None

        if reason is not None:
            to_delete.append(entity)
            removed_by_layer[layer_name] += 1
            removed_by_reason[reason] += 1

    for entity in to_delete:
        msp.delete_entity(entity)

    infos: list[str] = []
    warnings: list[str] = []
    removed_count = len(to_delete)
    if removed_count > 0:
        layer_summary = ", ".join(
            f"{layer} ({count})" for layer, count in sorted(removed_by_layer.items())
        )
        infos.append(
            f"Filtro de refuerzo: se omitieron {removed_count} entidad(es) de capas/líneas "
            f"discontinuas ({layer_summary})."
        )

    if blocks_with_reinforcement:
        block_list = ", ".join(sorted(blocks_with_reinforcement))
        warnings.append(
            "Filtro de refuerzo: se encontraron bloques INSERT cuya definición contiene "
            f"posible refuerzo (no modificados para preservar bloques compartidos): {block_list}."
        )

    return ReinforcementFilterResult(
        removed_count=removed_count,
        removed_by_layer=dict(sorted(removed_by_layer.items())),
        removed_by_reason=dict(sorted(removed_by_reason.items())),
        infos=infos,
        warnings=warnings,
    )


def _build_layer_linetype_map(doc: Drawing) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for layer in doc.layers:
        name = str(layer.dxf.name)
        linetype = str(layer.dxf.get("linetype", "CONTINUOUS")).strip() or "CONTINUOUS"
        mapping[name.upper()] = linetype
    return mapping


def _resolve_effective_linetype(
    entity: DXFGraphic,
    layer_name: str,
    layer_linetypes: dict[str, str],
) -> str:
    raw_lt = str(entity.dxf.get("linetype", "BYLAYER")).strip()
    if not raw_lt or raw_lt.upper() == "BYLAYER":
        return layer_linetypes.get(layer_name.upper(), "CONTINUOUS")
    return raw_lt


def _is_internal_space_block(block_name: str) -> bool:
    upper = block_name.upper()
    return any(upper.startswith(prefix) for prefix in _INTERNAL_BLOCK_PREFIXES)


def _classify_insert(
    *,
    doc: Drawing,
    entity: DXFGraphic,
    layer_name: str,
    layer_tokens: tuple[str, ...],
    exact_words: frozenset[str],
) -> tuple[str | None, str | None]:
    block_name = str(entity.dxf.get("name", ""))

    if _matches_reinforcement_name(
        layer_name,
        layer_tokens=layer_tokens,
        exact_words=exact_words,
    ):
        return "layer", None

    if block_name and not _is_internal_space_block(block_name):
        if _matches_reinforcement_name(
            block_name,
            layer_tokens=layer_tokens,
            exact_words=exact_words,
        ):
            return "block_name", None

        has_reinforcement, has_non_reinforcement = _inspect_block_reinforcement(
            doc=doc,
            block_name=block_name,
            layer_tokens=layer_tokens,
            exact_words=exact_words,
            visited=set(),
        )
        if has_reinforcement and not has_non_reinforcement:
            return "block_reinforcement", None
        if has_reinforcement and has_non_reinforcement:
            return None, block_name

    return None, None


def _inspect_block_reinforcement(
    *,
    doc: Drawing,
    block_name: str,
    layer_tokens: tuple[str, ...],
    exact_words: frozenset[str],
    visited: set[str],
) -> tuple[bool, bool]:
    key = block_name.upper()
    if key in visited or _is_internal_space_block(block_name):
        return False, False
    visited.add(key)

    block = doc.blocks.get(block_name)
    if block is None:
        return False, False

    has_reinforcement = False
    has_non_reinforcement = False

    for entity in block:
        layer_name = str(entity.dxf.get("layer", "0"))
        if layer_name.upper() == "DEFPOINTS":
            continue

        if entity.dxftype() == "INSERT":
            nested_name = str(entity.dxf.get("name", ""))
            if _matches_reinforcement_name(
                layer_name,
                layer_tokens=layer_tokens,
                exact_words=exact_words,
            ) or (
                nested_name
                and not _is_internal_space_block(nested_name)
                and _matches_reinforcement_name(
                    nested_name,
                    layer_tokens=layer_tokens,
                    exact_words=exact_words,
                )
            ):
                has_reinforcement = True
            elif nested_name:
                nested_reinf, nested_non_reinf = _inspect_block_reinforcement(
                    doc=doc,
                    block_name=nested_name,
                    layer_tokens=layer_tokens,
                    exact_words=exact_words,
                    visited=visited,
                )
                has_reinforcement = has_reinforcement or nested_reinf
                has_non_reinforcement = has_non_reinforcement or nested_non_reinf
            continue

        if _matches_reinforcement_name(
            layer_name,
            layer_tokens=layer_tokens,
            exact_words=exact_words,
        ):
            has_reinforcement = True
        else:
            has_non_reinforcement = True

    return has_reinforcement, has_non_reinforcement
