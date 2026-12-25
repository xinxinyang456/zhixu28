"""Diagnostic for the space after a check-in word. Only synthetic pixels from images251."""
from pathlib import Path
import sys,os
assert len(sys.argv)==2 and sys.flags.isolated and not sys.flags.optimize
sys.path.insert(0,str(Path(__file__).resolve().parent))
from whole23 import *
from collector.wx_backend.visual_backend import ocr_image
from unittest.mock import patch
records=[];orig=vis._norm_cjk
def watch(s):
    normalized=orig(s)
    if '打卡' in s:records.append([s,normalized])
    return normalized
with patch.object(vis,'_norm_cjk',watch):
    for f in ['caption-other','caption','short']:
        path=root/'evidence'/'before-pixels251'/(f+'.png')
        assert path.resolve()==path and path.is_file()
        with Image.open(path) as image:ocr_image(image)
print(records)
(ev/'raw.json').write_text(json.dumps(records,ensure_ascii=False,indent=2),'utf8')
assert records
