// Optional Fiji Macro Bridge helper. Pass a NEW absolute .tif path via getArgument(),
// or replace only the next line with an explicitly approved output path.
// Does not overwrite/save original. Avoid using if ROI is active.
dest=getArgument();
if (dest=="") exit("Provide a new absolute .tif path (no dialog).");
if (File.exists(dest)) exit("Refuse overwrite.");
if (nImages==0) exit("No active image.");
if (selectionType()!=-1) exit("Active ROI would crop the duplicate. Clear/select intentionally first.");
orig=getImageID();
getDimensions(w,h,c,z,t);
if (bitDepth==24) exit("RGB input: export individual grayscale channels first.");
run("Duplicate...", "title=agy_export_copy duplicate channels=1-"+c+" slices=1-"+z+" frames=1-"+t);
copy=getImageID();
if (copy==orig) exit("Duplicate did not create a new image.");
getDimensions(ww,hh,cc,zz,tt);
if (ww!=w || hh!=h || cc!=c || zz!=z || tt!=t) {
    close();selectImage(orig);exit("Duplicate geometry mismatched. No file saved.");
}
saveAs("Tiff",dest);
selectImage(copy);close();selectImage(orig);
print("Exported TIFF copy: "+dest+"; confirm axes via xyzct.py. Source image unchanged.");
