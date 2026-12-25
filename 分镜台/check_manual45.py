"""Check precision cuts and keep manual samples isolated from Ark."""
from copy import deepcopy
import tempfile
from pathlib import Path
from unittest.mock import patch
from PIL import Image
import board as b,workspace as w,routing,ark,performance
from pipeline import Pipeline

def check_action_cuts(source):
    shot=deepcopy(source)
    direction=shot["direction"]
    direction.pop("actionCuts",None)
    direction["beats"][0]["end"]=.5
    direction["beats"][1]["end"]=1.25
    direction["beats"][1]["camera"]="切至手腕特写"
    def prompt(model=routing.KLING45,native=True):
        return performance.to_prompt(shot,"测试画风",model,native)

    legacy=prompt()
    assert "【一镜到底】" in legacy and "[0–0.5秒]" not in legacy
    other=[("doubao-seedance-2-0-mini-260615",True),
           ("doubao-seedance-2-5-260628",True),(b.KLING,False)]
    before=[prompt(*args) for args in other]
    for flag in (False,None,"true",1):
        direction["actionCuts"]=flag
        assert prompt()==legacy
    direction["actionCuts"]=True
    actual=prompt()
    assert "一镜到底" not in actual and "【实速动作分镜】" in actual
    assert actual.index("[0–0.5秒]")<actual.index("[0.5–1.25秒]")<actual.index("切至手腕特写")
    assert [prompt(*args) for args in other]==before
    assert all("一镜到底" in text and "[0–0.5秒]" not in text for text in before)
    print('OK Kling 4.5 explicit actionCuts only, subsecond beats, unchanged legacy prompts')

def run():
    with tempfile.TemporaryDirectory(dir=b.ROOT) as parent,patch.object(ark,'Ark',side_effect=AssertionError('offline only')):
        import director
        p=Path(parent)/"manual"
        w.create(p,title='本地测试',idea='测试')
        empty=b.read(p/'story.json')
        doc=director.normalize(b.board(p,True),empty,'script',b.read(b.ROOT/'examples/首稿一镜.json'))
        check_action_cuts(doc['shots'][0])
        doc['settings'].update(model=routing.KLING45,resolution='480p',generate_audio=True)
        doc['shots'][0]['generation']={'mode':'relay'}
        b.put(p/'story.json',doc)
        Image.new('RGB',(480,854),'blue').save(p/'frames/K00.png')
        bd=w.snapshot(p,'测试')
        form=b.pending(bd)
        for d in form['decisions']:d['decision']='approve'
        b.record(p,bd,form,'isolated fixture')
        t=Pipeline(p)
        folder,req=t.package('S01')
        assert req['manual'] and req['resolution']=='480p' and req['audio']
        assert not (folder/'kling-bailian.template.json').exists()
        assert '4.5 Preview' in (folder/'交接说明.txt').read_text(encoding='utf8')
        for check in [lambda:w.batch_plan(t,['S01']),lambda:t.submit('S01','',False),lambda:ark.body(bd,0,None,None)]:
            try:check()
            except ValueError as err:assert '方舟' in str(err)
            else:raise AssertionError("expected manual only")
        print('OK local 480p handoff, no Ark submission or batch')
if __name__=='__main__':run()
