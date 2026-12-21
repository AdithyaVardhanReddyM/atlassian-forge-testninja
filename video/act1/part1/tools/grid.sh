#!/bin/zsh
# grid.sh <take> <t> : frame from hi/<take>.mp4 at 1440 wide with a 200 px (source) grid, for measuring shot coordinates
cd ${0:A:h}/..
out=/private/tmp/claude-501/s/995701111845/scratchpad/g_$1_$2.png
ffmpeg -loglevel error -y -ss $2 -i hi/$1.mp4 -frames:v 1 -vf "drawgrid=w=200:h=200:t=2:c=red@0.5,scale=1440:-1" $out
uv run -q --with pillow python - $out <<PY
import sys
from PIL import Image, ImageDraw
p=sys.argv[1]; im=Image.open(p); d=ImageDraw.Draw(im)
for x in range(0,2880,200): d.text((x/2+2,2),str(x),fill=(255,0,0))
for y in range(0,1620,200): d.text((2,y/2+2),str(y),fill=(255,0,0))
im.save(p)
PY
echo $out
