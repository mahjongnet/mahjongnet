"""Reads eight photos from Wikimedia Commons and counts the tiles that are right. Save them as commons/NN.img:
06 MahjongSet1a.jpg, 07 MahjongSet4a.jpg, 08 MahjongSet5a.jpg, 09 MahjongSet6a.jpg, 14 Mahjong eg Canton carving.jpg,
18 Ordinary mahjong.jpg, 20 13yao.JPG, 22 Western mahjong tiles eg.jpg. The second count is with 06 to 09 cut down to the hand."""
import sys
from photos import *; from collections import Counter
E=lambda t:[n+p[-1] for p in t.split() for n in p[:-1]]
TRUE={"20":E("19p 19m 19s 1234567z 5z"),"18":E("555s 111z 999p 111m 44p"),"22":E("159p 7z 159s 6z 159m 5z 1234z"),"06":E("777z 666z 555z 111p 9p"),"07":E("19p 19s 19m 1234567z"),"08":E("222z 333z 444z 9p 111z"),"09":E("1112345678999s"),"14":E("123456789p 123456789s 123456789m 1234567z")}
from PIL import Image
def test(crop, show=False):
    ok=n=ex=perfect=0
    for k,t in TRUE.items():
        im=ImageOps.exif_transpose(Image.open(f"commons/{k}.img")).convert("RGB")
        if crop and k in ("06","07","08","09"):
            W,H=im.size; b={"06":(.3,.55,.85,.8),"07":(.2,.55,.8,.82),"08":(.3,.6,.85,.9),"09":(.28,.62,.8,.86)}[k]; im=im.crop((int(b[0]*W),int(b[1]*H),int(b[2]*W),int(b[3]*H)))
        if k=="14": im=im.crop((0,0,im.width,int(im.height*.8)))
        o=go(im)[1]; g=[x["tile"] for x in o["tiles"] if x["tile"]]; c=sum((Counter(t)&Counter(g)).values()); ok+=c; n+=len(t); ex+=len(g)-c; perfect+=c==len(t)==len(g)
        print(k,f"{c}/{len(t)} extra {len(g)-c}",o["ms"],"ms; missed",dict(Counter(t)-Counter(g)),"extra",dict(Counter(g)-Counter(t)),"unsure",(o["hand"] or {}).get("unsure"))
    print("crop" if crop else "whole",ok,"/",n,"extra",ex,"perfect",perfect,"of",len(TRUE))
test(False); test(True)
