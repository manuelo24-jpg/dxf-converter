from pathlib import Path
from typing import Protocol

from core.models import ConversionRequest, ConversionResult


class ConversionEngine(Protocol):
    name: str
    version: str

    def convert(
        self,
        request: ConversionRequest,
        temp_output_path: Path,
    ) -> ConversionResult:
        """Convierte request.source_path y guarda el resultado en temp_output_path."""
        ...