# ATHRIX 2.0.0 icon generator
from PIL import Image, ImageDraw, ImageFont
import os
out=os.path.dirname(os.path.abspath(__file__))
for size in [256]:
    im=Image.new("RGBA",(size,size),(247,244,238,255))
    d=ImageDraw.Draw(im)
    d.rectangle([8,8,size-9,size-9],outline=(27,42,65,255),width=6)
    d.rectangle([22,22,size-23,size-23],outline=(122,46,58,255),width=3)
    try: f=ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",150)
    except: f=ImageFont.load_default()
    d.text((size/2,size/2-8),"A",font=f,fill=(27,42,65,255),anchor="mm")
    im.save(f"{out}/athrix.png")
    im.save(f"{out}/athrix.ico",sizes=[(16,16),(32,32),(48,48),(64,64),(128,128),(256,256)])
print("icon ok")
