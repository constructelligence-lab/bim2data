"""The format-neutral result every reader produces and every writer consumes."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class Mesh:
    """One element's triangulated geometry, in metres, Z up."""

    element_id: str
    name: str
    verts: List[float]  # flat x, y, z
    faces: List[int]  # flat triangle indices
    # one material index per triangle, into Dataset.materials
    face_materials: List[int] = field(default_factory=list)
    extras: Dict[str, Any] = field(default_factory=dict)


@dataclass
class Material:
    name: str
    rgba: tuple = (0.8, 0.8, 0.8, 1.0)


@dataclass
class Dataset:
    """Everything read from one source file.

    records: one dict per element (IFC) or entity (DXF). Nested values are allowed;
             writers flatten them for tabular outputs.
    tables:  extra named tables (list of flat dicts), e.g. quantities by type, layers,
             block counts. Each becomes a CSV and an Excel sheet.
    meta:    source, schema, units, counts.
    """

    kind: str  # "ifc" | "dxf" | "image" (a plan image read by a vision model)
    records: List[Dict[str, Any]] = field(default_factory=list)
    tables: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    meta: Dict[str, Any] = field(default_factory=dict)
    warnings: List[str] = field(default_factory=list)
    meshes: List[Mesh] = field(default_factory=list)
    materials: List[Material] = field(default_factory=list)
    svg: Optional[str] = None
    # graph: nodes that are not element records (spatial, types, materials, systems), and
    # relationships {source, relation, target} between any node ids; see graph.py
    nodes: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    relations: List[Dict[str, Any]] = field(default_factory=list)

    @property
    def main_table(self) -> str:
        """Name of the records table in tabular outputs."""
        return {"ifc": "elements", "image": "detections"}.get(self.kind, "entities")

    def warn(self, message: str) -> None:
        if message not in self.warnings:
            self.warnings.append(message)
