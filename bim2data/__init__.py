"""bim2data: open converters from IFC, DXF and DWG to Excel, CSV, JSONL, GLB and SVG."""

__version__ = "0.1.0"

from .core import ConversionResult, UnsupportedFormat, convert, read  # noqa: E402,F401
