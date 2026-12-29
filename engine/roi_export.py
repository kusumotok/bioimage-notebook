#!/usr/bin/env python3
"""Export editable ImageJ ROI ZIP through user-installed ImageJ Java runtime; no image upload."""
import argparse,json,os,re,subprocess,sys
from pathlib import Path
HERE=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__)
p.add_argument("run",type=Path)
p.add_argument("--kind",choices=["generated","hybrid","baseline","adaptive","stack-adaptive"],default="generated")
g=p.add_mutually_exclusive_group(required=True);g.add_argument("--ij-jar",type=Path);g.add_argument("--fiji",type=Path)
p.add_argument("--java",default="java");p.add_argument("--out",type=Path)
p.add_argument("--c",type=int,default=0,help="0=all channels, or 1-based C")
p.add_argument("--projection-xy",action="store_true",help="Export only for the separate 2D projected image, not any physical hyperstack plane")
p.add_argument("--plane-id",help="Required with --kind stack-adaptive, e.g. t0002_z0001")
p.add_argument("--z",type=int);p.add_argument("--t",type=int)
a=p.parse_args()
try:
    m=json.loads((a.run/"manifest.json").read_text(encoding="utf-8"))
    projected=m.get("format")=="nb-adaptive-projection-v1"
    if projected:
        if a.kind!="adaptive" or not a.projection_xy or a.z is not None or a.t is not None or a.c!=0 or a.plane_id is not None:
            raise ValueError("Projected XY has no physical Z: specify --kind adaptive --projection-xy only for the separate 2D projection; no --c/--z/--t")
    elif a.projection_xy:
        raise ValueError("--projection-xy is for projection runs only")
    src=a.run/("baseline.tif" if a.kind=="baseline" else a.kind+"/draft_labels.tif")
    if a.kind=="adaptive":
        import adaptive
        manifest,area,plan,ids=adaptive.selection(a.run)
        adaptive.prov.check_crops(a.run,manifest,area,ids)
        folder=a.run/"adaptive/result";info=json.loads((folder/"qc.json").read_text(encoding="utf-8"))
        if info["plan_sha256"] != adaptive.draft.sha(a.run/"adaptive/full/plan.json"):raise ValueError("Different adaptive plan")
        adaptive.verify(folder,info["artifacts"])
        if info.get("decoder")!=manifest["decoder"]:raise ValueError("Result decoder/filter mismatch")
        if info.get("mapping_review_required"):raise ValueError("Raw-to-native ID mapping requires review; repair/confirm in Fiji")
        if info["unresolved_pixels"] or adaptive.draft.read_gray(folder/"unresolved.png").any():raise ValueError("Unresolved annotation pixels remain; inspect/repair in Fiji before ROI export")
        src=folder/"draft_labels.tif"
    if a.kind=="stack-adaptive":
        import stack_adaptive as st
        import numpy as np
        manifest,plan,ids=st.selection(a.run)
        st.prov.check_crops(a.run,manifest,a.run,ids)
        info=json.loads((a.run/"result/qc.json").read_text(encoding="utf-8"))
        if info["plan_sha256"]!=st.draft.sha(a.run/"full/plan.json"):raise ValueError("Different stack adaptive plan")
        if info.get("decoder")!=manifest["decoder"]:raise ValueError("Result decoder/filter mismatch")
        matches=[v for v in info["planes"] if v["plane_id"]==a.plane_id]
        originals=[v for v in manifest["planes"] if v["plane_id"]==a.plane_id]
        if len(matches)!=1 or len(originals)!=1:raise ValueError("Select exactly one verified --plane-id")
        q=matches[0];orig=originals[0]
        if q.get("mapping_review_required"):raise ValueError("Raw-to-native ID mapping requires review; repair/confirm in Fiji")
        if (orig["t"],orig["z"])!=(q["t"],q["z"]):raise ValueError("Result T/Z mismatch")
        folder=a.run/"result"/a.plane_id
        st.a.verify(folder,q["artifacts"])
        if q["unresolved_pixels"] or np.any(st.draft.read_gray(folder/"unresolved.png")):
            raise ValueError("Unresolved annotation pixels remain in this plane; inspect/repair in Fiji before ROI export")
        src=folder/"draft_labels.tif"
        if st.draft.read_gray(src).shape!=(orig["height"],orig["width"]):raise ValueError("Wrong native label dimensions")
        m={"plane_id":a.plane_id,"decoder":manifest["decoder"]}
    elif a.plane_id:
        raise ValueError("--plane-id applies only to stack-adaptive output")
    import draft
    if draft.qc(draft.read_gray(src))["disconnected_ids"]:raise ValueError("Disconnected candidate IDs require manual review/repair; no automatic ROI for ambiguous separated regions")
    decoder=draft.checked_decoder(m)
    if a.kind in ("generated","hybrid"):
        result_meta=draft.load_json(src.parent/"qc.json");metadata=result_meta.get("decoder",{})
        if result_meta.get("mapping_review_required"):raise ValueError("Raw-to-native ID mapping requires review; repair/confirm in Fiji")
        if not all(metadata.get(k)==v for k,v in decoder.items()):raise ValueError("Legacy result decoder/filter mismatch")
    dest=a.out or src.with_name("baseline_rois.zip" if a.kind=="baseline" else "draft_rois.zip")
    if a.ij_jar: jar=a.ij_jar
    else:
        candidates=sorted(set(list((a.fiji/"jars").glob("ij-*.jar"))+list(a.fiji.glob("ij.jar"))))
        if len(candidates)!=1: raise ValueError("Expected exactly one Fiji ImageJ jar; pass --ij-jar explicitly")
        jar=candidates[0]
    sidecar=dest.with_name(dest.name+".provenance.json")
    if not jar.is_file() or not src.is_file() or dest.exists() or sidecar.exists():raise ValueError("ImageJ jar or label file absent, or destination already exists")
    pos=re.fullmatch(r"t(\d+)_z(\d+)",str(m.get("plane_id") or ""))
    z,t=(int(pos.group(2)),int(pos.group(1))) if pos else (0,0)
    if pos and ((a.z is not None and a.z!=z) or (a.t is not None and a.t!=t)):raise ValueError("Specified Z/T disagree with plane ID")
    if a.z is not None:z=a.z
    if a.t is not None:t=a.t
    r=m.get("route") or {};ox,oy=r.get("x",0),r.get("y",0)
    # No shell. Output local only; no overwrite. Compiled Java 8-compatible helper.
    tool=HERE/"labels_to_rois.jar"
    if not tool.is_file():raise ValueError("Local ROI converter JAR missing")
    subprocess.run([a.java,"-Djava.awt.headless=true","-cp",os.pathsep.join([str(tool.resolve()),str(jar.resolve())]),"LabelsToRois",str(src.resolve()),str(dest.resolve()),str(a.c),str(z),str(t),str(ox),str(oy)],check=True)
    with sidecar.open("x",encoding="utf-8") as f:json.dump(dict(kind=a.kind,decoder=decoder,decoder_applied=a.kind!="baseline",manifest_sha256=draft.sha(a.run/"manifest.json"),labels_sha256=draft.sha(src),roi_zip_sha256=draft.sha(dest)),f,indent=2)
except (OSError,ValueError,KeyError,subprocess.CalledProcessError) as e:
    print(f"ROI export stopped: {e}",file=sys.stderr);sys.exit(2)
