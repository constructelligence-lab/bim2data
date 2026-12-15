"""Build the small sample files in examples/ (and the test fixtures) from code.

    python examples/make_samples.py [out_dir]

sample-house.ifc      two storeys: walls, slabs, columns, a door, a window, a space,
                      property sets, base quantities on some walls, one proxy, one duplicate
sample-house-v2.ifc   the same model with changes, for `bim2data diff`
sample-plan.dxf       a floor plan: walls, doors as blocks with attributes, text, a hatch,
                      a duplicate line and an entity on layer 0
"""

from __future__ import annotations

import hashlib
import os
import sys

import ezdxf
import ifcopenshell
import ifcopenshell.api as api
import ifcopenshell.guid


def _wall(f, body, storey, name, start, length, height, thickness, wall_type, external, quantities=True):
    import numpy as np

    w = api.run("root.create_entity", f, ifc_class="IfcWall", name=name, predefined_type="STANDARD")
    api.run("type.assign_type", f, related_objects=[w], relating_type=wall_type)
    rep = api.run("geometry.add_wall_representation", f, context=body, length=length, height=height, thickness=thickness)
    api.run("geometry.assign_representation", f, product=w, representation=rep)
    m = np.eye(4)
    m[0, 3], m[1, 3] = start[0], start[1]
    if len(start) > 2 and start[2]:
        # rotate 90 degrees about Z for walls running along Y
        m[:3, :3] = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
    m[2, 3] = 0.0
    api.run("geometry.edit_object_placement", f, product=w, matrix=m)
    api.run("spatial.assign_container", f, products=[w], relating_structure=storey)
    pset = api.run("pset.add_pset", f, product=w, name="Pset_WallCommon")
    api.run("pset.edit_pset", f, pset=pset, properties={"IsExternal": external, "FireRating": "1HR" if external else "",
                                                         "LoadBearing": external})
    if quantities:
        q = api.run("pset.add_qto", f, product=w, name="Qto_WallBaseQuantities")
        api.run("pset.edit_qto", f, qto=q, properties={"Length": length, "Height": height, "Width": thickness,
                                                       "NetVolume": round(length * height * thickness, 4),
                                                       "NetSideArea": round(length * height, 4)})
    return w


def build_ifc(path: str, version: int = 1) -> None:
    import numpy as np

    f = api.run("project.create_file", version="IFC4")
    project = api.run("root.create_entity", f, ifc_class="IfcProject", name="Sample House")
    metre = api.run("unit.add_si_unit", f, unit_type="LENGTHUNIT")
    area = api.run("unit.add_si_unit", f, unit_type="AREAUNIT")
    volume = api.run("unit.add_si_unit", f, unit_type="VOLUMEUNIT")
    api.run("unit.assign_unit", f, units=[metre, area, volume])
    model = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=model)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name="Site")
    building = api.run("root.create_entity", f, ifc_class="IfcBuilding", name="House A")
    api.run("aggregate.assign_object", f, products=[site], relating_object=project)
    api.run("aggregate.assign_object", f, products=[building], relating_object=site)
    storeys = []
    for i, (name, elev) in enumerate((("Ground Floor", 0.0), ("First Floor", 3.0))):
        s = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=name)
        s.Elevation = elev
        api.run("aggregate.assign_object", f, products=[s], relating_object=building)
        m = np.eye(4)
        m[2, 3] = elev
        api.run("geometry.edit_object_placement", f, product=s, matrix=m)
        storeys.append(s)

    concrete = api.run("material.add_material", f, name="Concrete C30/37", category="concrete")
    brick = api.run("material.add_material", f, name="Brick masonry", category="brick")
    gypsum = api.run("material.add_material", f, name="Gypsum board on steel stud", category="gypsum")

    ext_type = api.run("root.create_entity", f, ifc_class="IfcWallType", name="EXT-300 Brick cavity")
    api.run("material.assign_material", f, products=[ext_type], material=brick)
    int_type = api.run("root.create_entity", f, ifc_class="IfcWallType", name="INT-100 Drywall")
    api.run("material.assign_material", f, products=[int_type], material=gypsum)

    walls = []
    for s_i, storey in enumerate(storeys):
        walls.append(_wall(f, body, storey, f"W{s_i}01", (0, 0), 10.0, 3.0, 0.3, ext_type, True))
        walls.append(_wall(f, body, storey, f"W{s_i}02", (0, 8, 0), 10.0, 3.0, 0.3, ext_type, True))
        walls.append(_wall(f, body, storey, f"W{s_i}03", (0.3, 0, 1), 8.0, 3.0, 0.3, ext_type, True, quantities=False))
        length = 6.0 if (version == 2 and s_i == 0) else 5.0  # v2: an interior wall got longer
        walls.append(_wall(f, body, storey, f"W{s_i}04", (5.0, 0.3, 1), length, 3.0, 0.1, int_type, False, quantities=False))
        if version == 1 or s_i == 0:
            walls.append(_wall(f, body, storey, f"W{s_i}05", (10.0, 0, 1), 8.0, 3.0, 0.3, ext_type, True))

        slab = api.run("root.create_entity", f, ifc_class="IfcSlab", name=f"S{s_i}01",
                       predefined_type="BASESLAB" if s_i == 0 else "FLOOR")
        rep = api.run("geometry.add_slab_representation", f, context=body, depth=0.25,
                      polyline=[(0, 0), (10.3, 0), (10.3, 8.3), (0, 8.3)])
        api.run("geometry.assign_representation", f, product=slab, representation=rep)
        api.run("geometry.edit_object_placement", f, product=slab, matrix=np.eye(4))
        api.run("spatial.assign_container", f, products=[slab], relating_structure=storey)
        api.run("material.assign_material", f, products=[slab], material=concrete)

        for c_i, (x, y) in enumerate(((5.0, 4.0),) if s_i == 0 else ()):
            col = api.run("root.create_entity", f, ifc_class="IfcColumn", name=f"C{s_i}0{c_i + 1}")
            prof = f.create_entity("IfcRectangleProfileDef", ProfileType="AREA", XDim=0.3, YDim=0.3)
            rep = api.run("geometry.add_profile_representation", f, context=body, profile=prof, depth=3.0)
            api.run("geometry.assign_representation", f, product=col, representation=rep)
            m = np.eye(4)
            m[0, 3], m[1, 3] = x + (0.5 if version == 2 else 0.0), y  # v2: column moved 500 mm
            api.run("geometry.edit_object_placement", f, product=col, matrix=m)
            api.run("spatial.assign_container", f, products=[col], relating_structure=storey)
            api.run("material.assign_material", f, products=[col], material=concrete)

    door = api.run("root.create_entity", f, ifc_class="IfcDoor", name="D001", predefined_type="DOOR")
    rep = api.run("geometry.add_door_representation", f, context=body, overall_height=2.1, overall_width=0.9)
    api.run("geometry.assign_representation", f, product=door, representation=rep)
    m = np.eye(4)
    m[0, 3], m[1, 3] = 2.0, 0.0
    api.run("geometry.edit_object_placement", f, product=door, matrix=m)
    api.run("spatial.assign_container", f, products=[door], relating_structure=storeys[0])
    pset = api.run("pset.add_pset", f, product=door, name="Pset_DoorCommon")
    api.run("pset.edit_pset", f, pset=pset, properties={"IsExternal": True, "FireRating": "30MIN"})

    window = api.run("root.create_entity", f, ifc_class="IfcWindow", name="WN001", predefined_type="WINDOW")
    rep = api.run("geometry.add_window_representation", f, context=body, overall_height=1.2, overall_width=1.5)
    api.run("geometry.assign_representation", f, product=window, representation=rep)
    m = np.eye(4)
    m[0, 3], m[1, 3], m[2, 3] = 6.0, 0.0, 0.9
    api.run("geometry.edit_object_placement", f, product=window, matrix=m)
    api.run("spatial.assign_container", f, products=[window], relating_structure=storeys[0])

    space = api.run("root.create_entity", f, ifc_class="IfcSpace", name="G.01")
    space.LongName = "Living room"
    rep = api.run("geometry.add_slab_representation", f, context=body, depth=2.75,
                  polyline=[(0.3, 0.3), (5.0, 0.3), (5.0, 7.7), (0.3, 7.7)])
    api.run("geometry.assign_representation", f, product=space, representation=rep)
    api.run("geometry.edit_object_placement", f, product=space, matrix=np.eye(4))
    api.run("aggregate.assign_object", f, products=[space], relating_object=storeys[0])

    # an element the authoring tool could not classify, with no storey
    proxy = api.run("root.create_entity", f, ifc_class="IfcBuildingElementProxy", name="Generic Model 1")
    del proxy
    # a duplicate: a second copy of the first ground-floor wall, same place, same type
    _wall(f, body, storeys[0], "W001", (0, 0), 10.0, 3.0, 0.3, ext_type, True)

    if version == 2:
        light = api.run("root.create_entity", f, ifc_class="IfcLightFixture", name="L001")
        api.run("spatial.assign_container", f, products=[light], relating_structure=storeys[1])
        system = f.create_entity("IfcDistributionSystem", GlobalId=ifcopenshell.guid.new(), Name="Lighting circuit 1",
                                 PredefinedType="LIGHTING")
        f.create_entity("IfcRelAssignsToGroup", GlobalId=ifcopenshell.guid.new(), RelatedObjects=[light],
                        RelatingGroup=system)
        f.create_entity("IfcRelServicesBuildings", GlobalId=ifcopenshell.guid.new(), RelatingSystem=system,
                        RelatedBuildings=[storeys[1]])

    # relationships with no geometry of their own, so quantities stay as they are:
    # wall corners, door and window hosted in W001, the walls around G.01, and a zone
    def rel(cls, **kw):
        return f.create_entity(cls, GlobalId=ifcopenshell.guid.new(), **kw)

    by_name = {w.Name: w for w in walls}
    for s_i in range(len(storeys)):
        for a, b in (("01", "03"), ("02", "03"), ("01", "05"), ("02", "05"), ("01", "04"), ("02", "04")):
            wa, wb = by_name.get(f"W{s_i}{a}"), by_name.get(f"W{s_i}{b}")
            if wa is not None and wb is not None:
                rel("IfcRelConnectsPathElements", RelatingElement=wa, RelatedElement=wb, RelatingPriorities=[],
                    RelatedPriorities=[], RelatingConnectionType="ATPATH", RelatedConnectionType="ATSTART")
    host = by_name["W001"]
    for filler in (door, window):
        opening = api.run("root.create_entity", f, ifc_class="IfcOpeningElement", name=f"Opening {filler.Name}")
        rel("IfcRelVoidsElement", RelatingBuildingElement=host, RelatedOpeningElement=opening)
        rel("IfcRelFillsElement", RelatingOpeningElement=opening, RelatedBuildingElement=filler)
    for n, side in (("W001", "EXTERNAL"), ("W002", "EXTERNAL"), ("W003", "EXTERNAL"), ("W004", "INTERNAL")):
        rel("IfcRelSpaceBoundary", RelatingSpace=space, RelatedBuildingElement=by_name[n],
            PhysicalOrVirtualBoundary="PHYSICAL", InternalOrExternalBoundary=side)
    zone = f.create_entity("IfcZone", GlobalId=ifcopenshell.guid.new(), Name="Apartment A")
    rel("IfcRelAssignsToGroup", RelatedObjects=[space], RelatingGroup=zone)

    # stable GlobalIds from class + name, so v1 and v2 match element for element the way
    # re-exports from one authoring model do
    seen = {}
    for el in f.by_type("IfcRoot"):
        key = f"{el.is_a()}|{getattr(el, 'Name', '')}"
        seen[key] = seen.get(key, 0) + 1
        digest = hashlib.md5(f"{key}|{seen[key]}".encode()).hexdigest()
        el.GlobalId = ifcopenshell.guid.compress(digest)
    f.write(path)


def build_dxf(path: str) -> None:
    doc = ezdxf.new("R2018", setup=True)
    doc.header["$INSUNITS"] = 4  # millimetres
    for name, color in (("A-WALL", 7), ("A-DOOR", 3), ("A-ANNO-TEXT", 2), ("A-FLOR-PATT", 8), ("A-HIDDEN", 1)):
        doc.layers.add(name, color=color)
    doc.layers.get("A-HIDDEN").off()

    door = doc.blocks.new("DOOR-900")
    door.add_line((0, 0), (900, 0))
    door.add_arc((0, 0), 900, 0, 90)
    door.add_attdef("MARK", (0, -200), dxfattribs={"height": 100})
    door.add_attdef("FIRE", (0, -350), dxfattribs={"height": 100})

    msp = doc.modelspace()
    msp.add_lwpolyline([(0, 0), (10000, 0), (10000, 8000), (0, 8000)], close=True, dxfattribs={"layer": "A-WALL"})
    msp.add_lwpolyline([(300, 300), (9700, 300), (9700, 7700), (300, 7700)], close=True, dxfattribs={"layer": "A-WALL"})
    msp.add_line((5000, 300), (5000, 7700), dxfattribs={"layer": "A-WALL"})
    msp.add_line((5000, 300), (5000, 7700), dxfattribs={"layer": "A-WALL"})  # duplicate
    for i, (x, mark, fire) in enumerate(((2000, "D01", "30MIN"), (6000, "D02", ""), (8000, "D03", "60MIN"))):
        ref = msp.add_blockref("DOOR-900", (x, 0), dxfattribs={"layer": "A-DOOR"})
        ref.add_auto_attribs({"MARK": mark, "FIRE": fire})
    msp.add_blockref("DOOR-900", (5000, 4000), dxfattribs={"layer": "A-DOOR", "rotation": 90})  # no attributes
    msp.add_text("LIVING 37.0 m²", height=250, dxfattribs={"layer": "A-ANNO-TEXT"}).set_placement((1500, 4000))
    msp.add_mtext("KITCHEN\\PBuilt-in units", dxfattribs={"layer": "A-ANNO-TEXT", "char_height": 250}).set_location((6500, 4000))
    hatch = msp.add_hatch(color=8, dxfattribs={"layer": "A-FLOR-PATT"})
    hatch.set_pattern_fill("ANSI31", scale=40)
    hatch.paths.add_polyline_path([(5000, 300), (9700, 300), (9700, 7700), (5000, 7700)], is_closed=True)
    msp.add_circle((2500, 6000), 400, dxfattribs={"layer": "0"})
    msp.add_line((0, -1000), (0, -1000), dxfattribs={"layer": "A-WALL"})  # zero length
    msp.add_line((0, 9000), (3000, 9000), dxfattribs={"layer": "A-HIDDEN"})
    doc.saveas(path)


if __name__ == "__main__":
    out = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    os.makedirs(out, exist_ok=True)
    build_ifc(os.path.join(out, "sample-house.ifc"), version=1)
    build_ifc(os.path.join(out, "sample-house-v2.ifc"), version=2)
    build_dxf(os.path.join(out, "sample-plan.dxf"))
    print("wrote samples to", out)
