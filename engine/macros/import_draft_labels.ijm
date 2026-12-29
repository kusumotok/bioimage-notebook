// Open a 16-bit label TIFF (one XY plane) first. ROI names stay local to this plane.
// No reset, no overwrite and no measurements. Save manually as a candidate ROI ZIP.
requires("1.54f");
if (nImages==0) exit("Open a generated/hybrid draft_labels.tif first.");
getDimensions(w,h,c,z,t);
if (c!=1 || z!=1 || t!=1 || bitDepth!=16) exit("Expected a single 16-bit integer label plane.");
if (roiManager("count")!=0) exit("ROI Manager must be empty. Save current ROIs separately first.");
run("Select None");
getRawStatistics(n,mean,min,max);
if (min<0 || max>65535 || max<1) exit("Invalid or empty label image.");
for (id=1; id<=max; id++) {
    setThreshold(id,id,"raw");
    run("Create Selection");
    if (selectionType()!=-1) {
        roiManager("add");
        roiManager("select",roiManager("count")-1);
        roiManager("rename","draft_"+id);
    }
    run("Select None");
}
resetThreshold();
print("Candidate ROI count: "+roiManager("count")+". Save as a separate candidate ROI ZIP. Verify against correct C/Z/T plane before edits.");
