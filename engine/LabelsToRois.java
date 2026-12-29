import ij.ImagePlus;
import ij.gui.Roi;
import ij.io.Opener;
import ij.io.RoiDecoder;
import ij.io.RoiEncoder;
import ij.plugin.filter.ThresholdToSelection;
import ij.process.ImageProcessor;
import java.awt.Rectangle;
import java.nio.file.*;
import java.util.*;
import java.util.zip.*;

/** ImageJ-native exact threshold-to-selection conversion; no GUI or measurement. */
class LabelsToRois {
    static void check(boolean ok, String msg) { if (!ok) throw new IllegalArgumentException(msg); }
    static void verify(Roi roi, ImageProcessor ip, int id, int expected, int ox, int oy) {
        Rectangle b=roi.getBounds();
        ImageProcessor mask=roi.getMask();
        int covered=0;
        for(int yy=0;yy<b.height;yy++) for(int xx=0;xx<b.width;xx++) {
            if (mask!=null && mask.get(xx,yy)==0) continue;
            int x=b.x+xx-ox, y=b.y+yy-oy;
            check(x>=0&&y>=0&&x<ip.getWidth()&&y<ip.getHeight()&&ip.get(x,y)==id,
                  "ROI rasterization includes a foreign pixel for label "+id);
            covered++;
        }
        check(covered==expected,"ROI rasterization lost pixels for label "+id+": "+covered+" != "+expected);
    }
    public static void main(String[] args) throws Exception {
        check(args.length==7,"Usage: LabelsToRois.java labels.tif new.zip C Z T offsetX offsetY");
        Path src=Paths.get(args[0]), dest=Paths.get(args[1]).toAbsolutePath();
        int c=Integer.parseInt(args[2]),z=Integer.parseInt(args[3]),t=Integer.parseInt(args[4]);
        int ox=Integer.parseInt(args[5]),oy=Integer.parseInt(args[6]);
        check(c>=0&&z>=0&&t>=0&&ox>=0&&oy>=0,"Negative position/offset");
        check(Files.isRegularFile(src)&&!Files.exists(dest)&&Files.isDirectory(dest.getParent()),"Input absent, output already exists, or parent missing");
        ImagePlus imp=new Opener().openImage(src.toString());
        check(imp!=null&&imp.getBitDepth()==16&&imp.getStackSize()==1,"Expected single 16-bit label TIFF");
        ImageProcessor ip=imp.getProcessor();Map<Integer,Integer> counts=new TreeMap<>();
        for(int y=0;y<ip.getHeight();y++) for(int x=0;x<ip.getWidth();x++) {
            int v=ip.get(x,y);if(v>0)counts.put(v,counts.getOrDefault(v,0)+1);
        }
        check(!counts.isEmpty(),"No candidate labels");
        Path temp=Files.createTempFile(dest.getParent(),".agy-draft-",".zip");
        try {
            try(ZipOutputStream zip=new ZipOutputStream(Files.newOutputStream(temp))) {
                for(Map.Entry<Integer,Integer> e:counts.entrySet()){
                    int id=e.getKey();ip.setThreshold(id,id,ImageProcessor.NO_LUT_UPDATE);
                    Roi roi=new ThresholdToSelection().convert(ip);
                    check(roi!=null,"Could not create ROI for "+id);
                    verify(roi,ip,id,e.getValue(),0,0);
                    Rectangle rect=roi.getBounds();roi.setLocation(rect.x+ox,rect.y+oy);
                    String name=String.format(Locale.ROOT,"draft_z%04d_t%04d_id%05d",z,t,id);
                    roi.setName(name);roi.setPosition(c,z,t);
                    byte[] data=RoiEncoder.saveAsByteArray(roi);
                    check(data!=null,"Could not encode ROI "+id);
                    Roi decoded=new RoiDecoder(data,name).getRoi();
                    verify(decoded,ip,id,e.getValue(),ox,oy);
                    check(decoded.getCPosition()==c&&decoded.getZPosition()==z&&decoded.getTPosition()==t,"C/Z/T encoding mismatch: "+id);
                    ZipEntry entry=new ZipEntry(name+".roi");entry.setTime(0);zip.putNextEntry(entry);zip.write(data);zip.closeEntry();
                }
            }
            Files.move(temp,dest);
            System.out.println("Verified "+counts.size()+" exact ROI masks and C/Z/T; saved "+dest);
        } finally { Files.deleteIfExists(temp); }
    }
}
