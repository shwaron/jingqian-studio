"""Offline regression: 3 shots, one opening PNG, native voices, no target images."""
import base64,tempfile,threading,shutil
from pathlib import Path
from unittest.mock import patch
import board as b,workspace as w,routing,harness,director,media,ark,speech
from pipeline import Pipeline

def main():
    assert speech.cadence(dict(id='S',seconds=9,lines=[[1,3,'一句话']]))['trim']==5.5
    assert speech.compare(dict(lines=[[0,2,'她说可以']]),'他说可可以',[0,.5,1,1.2,1.5])[0]['label']=='疑似重复'
    with tempfile.TemporaryDirectory(dir=b.ROOT) as tmp,patch.object(b,'PROJECTS',Path(tmp)),patch.object(w,'PROJECTS',Path(tmp)):
        p=Path(tmp)/"demo"
        w.create(p,title="接力测试",idea="测试")
        draft=b.read(b.ROOT/"examples/首稿一镜.json")
        if not draft["shots"][0]["dialogue"]:
            who=next(a for a in draft["assets"] if a["kind"]=="角色")
            draft["shots"][0]["dialogue"]=[dict(start=.1,end=2.5,line="准备发车。",speaker=who["name"],actor=who["key"],kind="画外",read="清晰")]
        doc=director.normalize(b.board(p,True),b.read(p/"story.json"),'script',draft)
        doc['settings'].update(model="doubao-seedance-2-0-mini-260615",resolution="480p",generate_audio=True)
        doc['routing']=routing.POLICY
        doc['shots'][0]['generation']={'mode':'relay'}
        doc['shots']*=3
        b.put(p/'story.json',doc)
        assert not w.ready(b.board(p,True))
        (p/'frames').mkdir(exist_ok=True)
        duration=doc['shots'][0]['seconds']
        src=p/'sample.mp4'
        media.run(['ffmpeg','-nostdin','-v','error','-f','lavfi','-i',f'color=blue:s=496x864:r=24:d={duration}','-f','lavfi','-i',f'sine=frequency=440:duration={duration}','-c:v','libx264','-c:a','aac',src])
        for file in (p/'frames/K00.png',p/'tail.jpg'):
            media.run(['ffmpeg','-nostdin','-v','error','-i',src,'-frames:v','1',file])
        doc['assets'][0]['ref']='hero.png'
        shutil.copyfile(p/'frames/K00.png',p/'frames/hero.png')
        b.put(p/'story.json',doc)
        bd=w.snapshot(p,"接力")
        assert w.ready(bd) and routing.required_frames(bd)==[0]
        assert harness.studio_shot('demo','S02')['inputs']['last'] is None
        harness.studio_graph('demo')
        form=b.pending(bd)
        for row in form['decisions']:row['decision']='approve'
        b.record(p,bd,form,'offline')
        b.build(p,bd)
        t=Pipeline(p)
        ids=['S01','S02','S03']
        plan=w.batch_plan(t,ids)
        class Local:
            calls=[]
            download_tail=ark.Ark.download_tail
            def create(self,req):
                self.calls.append(req)
                return 'sample'
            def poll(self,tid,wait):
                return dict(id=tid,status='succeeded',content=dict(video_url="local",last_frame_url="tail"))
            def download(self,url,path):
                shutil.copyfile(src if url=='local' else p/'tail.jpg',path)
        client=Local()
        assert t.run_batch(ids,b.fingerprint(plan),10,threading.Event(),client)==''
        assert len(client.calls)==3
        for i,req in enumerate(client.calls):
            pics=[x for x in req['content'] if x['type']=='image_url']
            assert bool([x for x in req['content'] if x['type']=='audio_url'])==bool(i)
            assert len(pics)==1 and pics[0]['role']==('reference_image' if i else 'first_frame')
            if i:assert base64.b64decode(pics[0]['image_url']['url'].split(',')[1])==(p/'tail.jpg').read_bytes()
            assert '图片2' not in req['content'][0]['text']
            assert Pipeline(p).d['active']['qc']['last'] is None
            Pipeline(p).accept(ids[i],'fixture')
        Pipeline(p).verify()
        assert len(Pipeline(p).d['accepted'])==3
        print('OK relay, 1 opening, real JPEG tails, voice references, review and cadence')
if __name__=='__main__':main()
