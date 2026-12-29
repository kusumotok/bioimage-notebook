"""Create synthetic shapes (not microscopy, labels, or calibration) without model calls."""
import argparse
from pathlib import Path
import numpy as np
from PIL import Image

def make_demo(folder):
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=False)
    y, x = np.mgrid[:144, :192]
    centers = ((42, 45), (78, 87), (75, 110), (106, 151))
    v = np.maximum.reduce([220*np.exp(-((y-a)**2/64+(x-b)**2/36)) for a,b in centers])
    rings = np.maximum.reduce([185*np.exp(-((np.hypot(y-a,x-b)-13)/2.2)**2) for a,b in centers])
    blue = v.astype('uint8')
    Image.fromarray(blue).save(folder/'shapes.png')
    Image.fromarray(np.stack([blue*0, rings.astype('uint8'), blue],axis=-1)).save(folder/'composite.png')
    np.save(folder/'stack.npy', np.stack([blue//2, blue, blue//3]))
    return folder

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('new_folder')
    print(make_demo(p.parse_args().new_folder))
