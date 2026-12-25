"""Replay the integrated session23 journey with a left toolbar and a list gutter.
Do not pass a real group name. Use an isolated synthetic run directory."""
from pathlib import Path
import sys,runpy
assert len(sys.argv)==2
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here))
import whole23 as helper
from PIL import ImageDraw,ImageFont
import os
render=helper.render
def with_list(scale,dark,variant=0,alt=None,offset=0):
    im=render(scale,dark,variant,alt,offset)
    k=scale/100
    x=round((309+offset)*k)
    d=ImageDraw.Draw(im)
    d.rectangle((x-round(46*k),round(114*k),x-round(15*k),round(664*k)),fill='#202020' if dark else '#ededed')
    f=ImageFont.truetype(os.environ['WINDIR']+'/Fonts/msyh.ttc',round(16*k))
    d.text((x-round(19*k),round(43*k)),'+',fill='#e4e4e4' if dark else '#111111',font=f,anchor='lt')
    return im
helper.render=with_list
runpy.run_path(str(here/'session23.py'),run_name='__main__')
print('PASS session with synthetic sidebar and misleading gutter')
