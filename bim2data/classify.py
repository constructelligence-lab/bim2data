"""Indicative mapping from IFC classes to MasterFormat divisions and Uniformat II codes.

This puts every element in the bucket an estimator would start from. It is a starting
point, not a classification of record: a wall can be concrete, masonry or drywall, so
walls and frames are refined by material keywords, and doors and walls by IsExternal.
Every record says how it was classified (classification_basis) so nobody mistakes a
guess for a fact. Classifications written into the IFC by the author are exported
separately, untouched, in the record's `classifications` field.
"""

from __future__ import annotations

from typing import Any, Dict, Iterable, Optional

MASTERFORMAT = {
    "02": "Existing Conditions", "03": "Concrete", "04": "Masonry", "05": "Metals",
    "06": "Wood, Plastics, and Composites", "07": "Thermal and Moisture Protection",
    "08": "Openings", "09": "Finishes", "10": "Specialties", "11": "Equipment",
    "12": "Furnishings", "13": "Special Construction", "14": "Conveying Equipment",
    "21": "Fire Suppression", "22": "Plumbing", "23": "HVAC",
    "25": "Integrated Automation", "26": "Electrical", "27": "Communications",
    "28": "Electronic Safety and Security", "31": "Earthwork",
    "32": "Exterior Improvements", "33": "Utilities", "34": "Transportation",
}

UNIFORMAT = {
    "A1010": "Standard Foundations", "A1020": "Special Foundations", "A1030": "Slab on Grade",
    "B1010": "Floor Construction", "B1020": "Roof Construction", "B2010": "Exterior Walls",
    "B2020": "Exterior Windows", "B2030": "Exterior Doors", "B3010": "Roof Coverings",
    "B3020": "Roof Openings", "C1010": "Partitions", "C1020": "Interior Doors",
    "C1030": "Fittings", "C2010": "Stair Construction", "C3010": "Wall Finishes",
    "C3020": "Floor Finishes", "C3030": "Ceiling Finishes", "D1010": "Elevators and Lifts",
    "D2010": "Plumbing Fixtures", "D2020": "Domestic Water Distribution",
    "D2030": "Sanitary Waste", "D3040": "Distribution Systems",
    "D3050": "Terminal and Package Units", "D3020": "Heat Generating Systems",
    "D3030": "Cooling Generating Systems", "D4010": "Sprinklers",
    "D5010": "Electrical Service and Distribution", "D5020": "Lighting and Branch Wiring",
    "D5030": "Communications and Security", "E2010": "Fixed Furnishings",
    "E2020": "Movable Furnishings", "G2010": "Roadways", "G2050": "Landscaping",
    "G1020": "Site Demolitions and Relocations", "G3010": "Water Supply", "G3020": "Sanitary Sewer",
}

# class -> (masterformat division, uniformat code)
BY_CLASS = {
    "IfcFooting": ("03", "A1010"), "IfcPile": ("31", "A1020"),
    "IfcSlab": ("03", "B1010"), "IfcColumn": ("03", "B1010"), "IfcBeam": ("05", "B1010"),
    "IfcMember": ("05", "B1010"), "IfcPlate": ("05", "B1010"),
    "IfcWall": ("04", "C1010"), "IfcWallStandardCase": ("04", "C1010"),
    "IfcWallElementedCase": ("06", "C1010"),
    "IfcRoof": ("07", "B3010"), "IfcChimney": ("04", "B3020"),
    "IfcCurtainWall": ("08", "B2020"), "IfcWindow": ("08", "B2020"),
    "IfcWindowStandardCase": ("08", "B2020"),
    "IfcDoor": ("08", "C1020"), "IfcDoorStandardCase": ("08", "C1020"),
    "IfcStair": ("05", "C2010"), "IfcStairFlight": ("05", "C2010"),
    "IfcRamp": ("03", "B1010"), "IfcRampFlight": ("03", "B1010"),
    "IfcRailing": ("05", "C2010"), "IfcCovering": ("09", "C3010"),
    "IfcShadingDevice": ("10", "B2010"),
    "IfcReinforcingBar": ("03", None), "IfcReinforcingMesh": ("03", None),
    "IfcTendon": ("03", None), "IfcMechanicalFastener": ("05", None),
    "IfcFurniture": ("12", "E2020"), "IfcFurnishingElement": ("12", "E2020"),
    "IfcSystemFurnitureElement": ("12", "E2010"),
    "IfcTransportElement": ("14", "D1010"),
    "IfcSanitaryTerminal": ("22", "D2010"), "IfcWasteTerminal": ("22", "D2030"),
    "IfcPipeSegment": ("22", "D2020"), "IfcPipeFitting": ("22", "D2020"),
    "IfcValve": ("22", "D2020"), "IfcPump": ("22", "D2020"), "IfcTank": ("22", "D2020"),
    "IfcFireSuppressionTerminal": ("21", "D4010"),
    "IfcDuctSegment": ("23", "D3040"), "IfcDuctFitting": ("23", "D3040"),
    "IfcAirTerminal": ("23", "D3040"), "IfcDamper": ("23", "D3040"),
    "IfcFan": ("23", "D3040"), "IfcAirTerminalBox": ("23", "D3040"),
    "IfcUnitaryEquipment": ("23", "D3050"), "IfcBoiler": ("23", "D3020"),
    "IfcChiller": ("23", "D3030"), "IfcCoolingTower": ("23", "D3030"),
    "IfcSpaceHeater": ("23", "D3050"), "IfcCoil": ("23", "D3050"),
    "IfcHeatExchanger": ("23", "D3020"), "IfcAirToAirHeatRecovery": ("23", "D3040"),
    "IfcCableSegment": ("26", "D5020"), "IfcCableFitting": ("26", "D5020"),
    "IfcCableCarrierSegment": ("26", "D5020"), "IfcCableCarrierFitting": ("26", "D5020"),
    "IfcLightFixture": ("26", "D5020"), "IfcLamp": ("26", "D5020"),
    "IfcOutlet": ("26", "D5020"), "IfcSwitchingDevice": ("26", "D5020"),
    "IfcElectricDistributionBoard": ("26", "D5010"), "IfcProtectiveDevice": ("26", "D5010"),
    "IfcTransformer": ("26", "D5010"), "IfcElectricGenerator": ("26", "D5010"),
    "IfcElectricAppliance": ("11", None), "IfcCommunicationsAppliance": ("27", "D5030"),
    "IfcAlarm": ("28", "D5030"), "IfcSensor": ("25", None), "IfcActuator": ("25", None),
    "IfcController": ("25", None), "IfcUnitaryControlElement": ("25", None),
    "IfcGeographicElement": ("32", "G2050"), "IfcCourse": ("32", "G2010"),
    "IfcPavement": ("32", "G2010"), "IfcKerb": ("32", "G2010"),
    "IfcEarthworksFill": ("31", None), "IfcEarthworksCut": ("31", None),
    "IfcReinforcedSoil": ("31", None), "IfcDeepFoundation": ("31", "A1020"),
    "IfcCaissonFoundation": ("31", "A1020"), "IfcBearing": ("05", None),
    "IfcTrackElement": ("34", None), "IfcRail": ("34", None), "IfcSignal": ("34", None),
    "IfcSign": ("10", None), "IfcSurfaceFeature": ("32", None),
    "IfcDistributionChamberElement": ("33", None), "IfcDiscreteAccessory": ("05", None),
    "IfcFastener": ("05", None), "IfcBuildingElementPart": (None, None),
    "IfcLiquidTerminal": ("22", None), "IfcInterceptor": ("22", "D2030"),
    "IfcMedicalDevice": ("11", None), "IfcAudioVisualAppliance": ("27", "D5030"),
    "IfcMobileTelecommunicationsAppliance": ("27", "D5030"), "IfcFireSuppressionTerminalType": ("21", "D4010"),
}

# IFC2x3 generic distribution classes are only meaningful through their type
BY_TYPE_CLASS = {
    "IfcPipeSegmentType": "IfcPipeSegment", "IfcPipeFittingType": "IfcPipeFitting",
    "IfcDuctSegmentType": "IfcDuctSegment", "IfcDuctFittingType": "IfcDuctFitting",
    "IfcCableCarrierSegmentType": "IfcCableCarrierSegment",
    "IfcCableSegmentType": "IfcCableSegment", "IfcAirTerminalType": "IfcAirTerminal",
    "IfcLightFixtureType": "IfcLightFixture", "IfcSanitaryTerminalType": "IfcSanitaryTerminal",
    "IfcValveType": "IfcValve", "IfcPumpType": "IfcPump", "IfcFanType": "IfcFan",
    "IfcOutletType": "IfcOutlet", "IfcSwitchingDeviceType": "IfcSwitchingDevice",
    "IfcFireSuppressionTerminalType": "IfcFireSuppressionTerminal",
}

COVERING = {
    "CEILING": ("09", "C3030"), "FLOORING": ("09", "C3020"), "ROOFING": ("07", "B3010"),
    "CLADDING": ("07", "B2010"), "INSULATION": ("07", None), "MEMBRANE": ("07", None),
    "SKIRTINGBOARD": ("06", "C3010"), "MOLDING": ("06", "C3010"),
}

MATERIAL_WORDS = (
    ("03", ("concrete", "beton", "cast-in-place", "cast in place", "precast", "c25", "c30", "c32", "c35", "c40")),
    ("04", ("brick", "masonry", "cmu", "block", "stone", "mauerwerk")),
    ("05", ("steel", "metal", "alumin", "s235", "s275", "s355", "stahl")),
    ("06", ("wood", "timber", "lumber", "clt", "glulam", "plywood", "osb", "holz")),
    ("09", ("gypsum", "plasterboard", "drywall", "stud", "gips")),
)
MATERIAL_REFINED = {
    "IfcWall", "IfcWallStandardCase", "IfcColumn", "IfcBeam", "IfcMember", "IfcSlab",
    "IfcStair", "IfcStairFlight", "IfcPlate", "IfcFooting", "IfcRailing", "IfcRamp",
    "IfcRampFlight",
}


def _is_external(rec: Dict[str, Any]) -> Optional[bool]:
    for source in ("psets", "type_psets"):
        for set_name, props in (rec.get(source) or {}).items():
            if (set_name.endswith("Common") or set_name == "IFC5") and "IsExternal" in props:
                v = props["IsExternal"]
                return bool(v) if isinstance(v, bool) else str(v).lower() in ("true", "1", ".t.")
    return None


def _material_division(materials: Iterable[str], type_name: Optional[str], wall: bool = False) -> Optional[str]:
    text = " ".join([*(materials or []), type_name or ""]).lower()
    if not text.strip():
        return None
    order = MATERIAL_WORDS
    if wall:
        # "gypsum board on steel stud" is a drywall partition (09), not metals (05)
        order = tuple(m for m in MATERIAL_WORDS if m[0] == "09") + tuple(m for m in MATERIAL_WORDS if m[0] != "09")
    for div, words in order:
        if any(w in text for w in words):
            return div
    return None


def classify_record(rec: Dict[str, Any]) -> Dict[str, Any]:
    cls = rec.get("ifc_class") or ""
    if cls not in BY_CLASS and rec.get("type_class") in BY_TYPE_CLASS:
        cls = BY_TYPE_CLASS[rec["type_class"]]
    basis = ["ifc_class"]
    mf, uf = BY_CLASS.get(cls, (None, None))
    predefined = (rec.get("predefined_type") or "").upper()

    if cls == "IfcCovering" and predefined in COVERING:
        mf, uf = COVERING[predefined]
        basis.append("predefined_type")
    if cls == "IfcSlab":
        if predefined == "BASESLAB":
            uf = "A1030"
        elif predefined == "ROOF":
            uf = "B1020"
        if predefined:
            basis.append("predefined_type")

    if cls in MATERIAL_REFINED:
        div = _material_division(rec.get("materials") or [], rec.get("type_name"), wall=cls.startswith("IfcWall"))
        if div and not (div == "09" and not cls.startswith("IfcWall")):
            mf = div
            basis.append("material")

    if cls.startswith(("IfcWall", "IfcDoor")):
        ext = _is_external(rec)
        if ext is not None:
            basis.append("IsExternal")
            if cls.startswith("IfcWall"):
                uf = "B2010" if ext else "C1010"
            else:
                uf = "B2030" if ext else "C1020"

    if cls == "IfcSpace":
        basis = ["space"]  # a room or zone, not something built; areas live in the quantities
    elif cls == "IfcElementAssembly":
        basis = ["assembly"]  # its parts are exported and classified individually
    elif mf is None and uf is None:
        basis = ["unmapped"]
    return {
        "masterformat": mf,
        "masterformat_title": MASTERFORMAT.get(mf) if mf else None,
        "uniformat": uf,
        "uniformat_title": UNIFORMAT.get(uf) if uf else None,
        "classification_basis": "+".join(basis),
    }
