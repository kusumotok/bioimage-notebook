// Read-only geometry and metadata; no assumption about calibration validity.
if (nImages==0) exit("No active image.");
getDimensions(w,h,c,z,t);
getPosition(cc,zz,tt);
getPixelSize(unit,pw,ph,pd);
print("title="+getTitle());
print("image_id="+getImageID());
print("width="+w+" height="+h+" C="+c+" Z="+z+" T="+t);
print("position C="+cc+" Z="+zz+" T="+tt+" (1-based)");
print("reported calibration unit="+unit+" px_width="+pw+" px_height="+ph+" z_spacing="+pd+" (verify provenance before using)");
print("bit_depth="+bitDepth+" selection_type="+selectionType());
