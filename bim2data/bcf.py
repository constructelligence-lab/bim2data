"""BCF 2.1 issue files from QC results and diffs.

One topic per check (or per kind of change), with every affected element selected by its
IFC GlobalId, so the issues open in Solibri, BIMcollab, Revit, Navisworks, BlenderBIM/Bonsai and
other BCF tools with the elements highlighted. IFC only: DXF handles are not IFC GUIDs.
"""

from __future__ import annotations

import uuid
import zipfile
from datetime import datetime, timezone
from typing import Dict, List
from xml.sax.saxutils import escape

from . import __version__

MAX_COMPONENTS = 2000  # BCF viewers slow down badly beyond this


def _topic(title: str, description: str, priority: str, ifc_guids: List[str], topic_type: str) -> Dict[str, str]:
    tid, vid = str(uuid.uuid4()), str(uuid.uuid4())
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    markup = f"""<?xml version="1.0" encoding="UTF-8"?>
<Markup>
  <Topic Guid="{tid}" TopicType="{escape(topic_type)}" TopicStatus="Open">
    <Title>{escape(title[:200])}</Title>
    <Priority>{escape(priority)}</Priority>
    <CreationDate>{now}</CreationDate>
    <CreationAuthor>bim2data {__version__}</CreationAuthor>
    <Description>{escape(description)}</Description>
  </Topic>
  <Viewpoints Guid="{vid}">
    <Viewpoint>viewpoint.bcfv</Viewpoint>
  </Viewpoints>
</Markup>
"""
    comps = "\n".join(f'        <Component IfcGuid="{escape(g)}"/>' for g in ifc_guids[:MAX_COMPONENTS])
    viewpoint = f"""<?xml version="1.0" encoding="UTF-8"?>
<VisualizationInfo Guid="{vid}">
  <Components>
    <Selection>
{comps}
    </Selection>
    <Visibility DefaultVisibility="true"/>
  </Components>
</VisualizationInfo>
"""
    return {"guid": tid, "markup": markup, "viewpoint": viewpoint}


def _write(path: str, topics: List[Dict[str, str]]) -> int:
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("bcf.version", '<?xml version="1.0" encoding="UTF-8"?>\n<Version VersionId="2.1"/>\n')
        for t in topics:
            z.writestr(f"{t['guid']}/markup.bcf", t["markup"])
            z.writestr(f"{t['guid']}/viewpoint.bcfv", t["viewpoint"])
    return len(topics)


def qc_to_bcf(ds, path: str, min_severity: str = "warning") -> int:
    """Write one topic per failing check at or above min_severity. Returns the topic count."""
    rank = {"error": 0, "warning": 1, "info": 2}
    by_check: Dict[str, List[str]] = {}
    for issue in ds.tables.get("qc_issues", []):
        if rank[issue["severity"]] <= rank[min_severity] and issue.get("id"):
            by_check.setdefault(issue["check"], []).append(issue["id"])
    topics = []
    for c in ds.tables.get("qc_summary", []):
        ids = by_check.get(c["check"])
        if not ids:
            continue
        note = f" Only the first {MAX_COMPONENTS} are selected." if len(ids) > MAX_COMPONENTS else ""
        topics.append(_topic(f"{c['check']} ({len(ids)})", f"{c['description']} {len(ids)} elements.{note}",
                             {"error": "Critical", "warning": "Major", "info": "Minor"}[c["severity"]], ids, "Issue"))
    return _write(path, topics)


def diff_to_bcf(diff, path: str) -> int:
    topics = []
    for change, title in (("added", "Added elements"), ("removed", "Removed elements"), ("modified", "Modified elements")):
        ids = [r["id"] for r in diff.records if r["change"] == change]
        if ids:
            desc = f"{len(ids)} elements {change} between the two versions."
            if change == "removed":
                desc += " Removed elements exist only in the old model; open the topic against it."
            topics.append(_topic(f"{title} ({len(ids)})", desc, "Normal", ids, "Change"))
    return _write(path, topics)
