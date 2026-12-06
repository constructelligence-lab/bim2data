# Third-party software

bim2data's own code is MIT-licensed (see LICENSE). It installs and imports these libraries,
which keep their own licences. bim2data does not copy or modify their source.

| Library | Licence | Used for |
| --- | --- | --- |
| [IfcOpenShell](https://ifcopenshell.org) | LGPL-3.0-or-later | Reading IFC, geometry, quantities |
| [ezdxf](https://ezdxf.mozman.at) | MIT | Reading DXF, SVG rendering, ODA File Converter bridge |
| [openpyxl](https://openpyxl.readthedocs.io) | MIT | Writing Excel |
| [NumPy](https://numpy.org) | BSD-3-Clause | GLB buffers |
| [Pillow](https://python-pillow.org) | MIT-CMU | Required by ezdxf's drawing add-on |
| [PyYAML](https://pyyaml.org) (optional) | MIT | YAML rules files |

Because IfcOpenShell is LGPL, a product that ships bim2data must let users replace the
IfcOpenShell library, which installing it as a separate Python package already does.

DWG conversion runs external programs the user installs separately: the ODA File Converter
(freeware, Open Design Alliance terms) or LibreDWG's `dwg2dxf` (GPL-3.0). bim2data does not
bundle either one; it calls whichever it finds on the PATH.

The BCF output follows the buildingSMART BCF-XML 2.1 schema.
