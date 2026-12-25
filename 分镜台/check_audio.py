"""Offline native-audio regression. Two synthetic takes, no provider access."""
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch
import numpy as np
import board
import media
from pipeline import Pipeline

def main():
    with tempfile.TemporaryDirectory(dir=board.ROOT) as folder,patch('ark.Ark',side_effect=AssertionError('offline only')):
        root=Path(folder)/'audio-test'
        (root/'frames').mkdir(parents=True)
        shot=dict(name="测试",seconds=4,action="等待",motion="固定",entry="蓝色",exit="蓝色",check="颜色稳定",
            lines=[[.3,2,"车到了。"]],sound="风声",refs=[],
            direction=dict(arc="听见",subtext="等车",blocking="空镜",light="蓝光",continuity="画面不动",
              beats=[dict(end=4,label="静止",expression="无人",action="风吹",camera="机位固定")],
              voices=[dict(speaker="站长",kind="画外",read="轻声")]))
        story=dict(title='测试',idea='等待',look='蓝色',assets=[],settings=dict(model="doubao-seedance-2-0-mini-260615",resolution="480p",generate_audio=True),
                   shots=[shot,dict(shot,lines=[],direction=dict(shot["direction"],voices=[]))])
        board.put(root/'story.json',story)
        def ff(*args):media.run(['ffmpeg','-nostdin','-v','error',*args])
        ff('-f','lavfi','-i','color=blue:s=496x864:r=24:d=4','-an','-c:v','libx264',root/'mute.mp4')
        for i in range(3):
            ff('-i',root/'mute.mp4','-frames:v','1',root/'frames'/f'K{i:02}.png')
        b=board.board(root)
        form=board.pending(b)
        for row in form["decisions"]:row.update(decision="approve",note="temporary offline fixture")
        board.record(root,b,form,"offline")
        def flow():return Pipeline(root)
        for n,sound in enumerate(['anullsrc=r=48000:cl=stereo','sine=frequency=440:sample_rate=44100','sine=frequency=880:sample_rate=48000']):
            ff('-i',root/'mute.mp4','-f','lavfi','-i',sound,'-t','4','-c:v','copy','-c:a','aac',root/f'{n}.mp4')
        for path in (root/'mute.mp4',root/'0.mp4'):
            q=flow().ingest('S01',path)['qc']
            assert not q['audio']['ok']
            try:flow().accept('S01','must fail',True)
            except ValueError as e:assert '原声' in str(e)
            else:raise AssertionError('Silent footage accepted')
            flow().reject('S01','no sound')
        for i in (1,2):
            sid=f'S{i:02}'
            folder,req=flow().package(sid)
            assert req['generate_audio'] is True and req["resolution"]=="480p"
            assert ('“车到了。”' in req['content'][0]['text'])==(i==1)
            assert '480p · 原生音频' in (folder/'交接说明.txt').read_text(encoding='utf8')
            assert not (folder/'kling-bailian.template.json').exists()
            qc=flow().ingest(sid,root/f'{i}.mp4')['qc']
            assert qc['audio']['ok']
            flow().accept(sid,'tone')
        result=flow().join()
        out=Path(result["path"])
        assert (result['stats']['width'],result['stats']['height'])==(496,864)
        assert result['stats']['count']==191 and result['stats']['audio']['channels']==2
        edits=board.read(out.parent/'edit.json')
        assert edits['audio']=='native' and edits['cuts'][1]['audio_trim_samples']==2000
        pcm=subprocess.check_output(['ffmpeg','-v','error','-i',str(out),'-map','0:a:0','-ar','48000','-ac','1','-f','s16le','pipe:1'])
        samples=np.frombuffer(pcm,dtype='<i2')
        for t,freq in ((1,440),(5,880)):
            chunk=samples[t*48000:(t+1)*48000]
            assert np.argmax(abs(np.fft.rfft(chunk)))==freq
        print('OK native sound, voice / FX only, silent input rejected, 440 Hz then 880 Hz, 191 frames, stereo',result['stats']['audio'])

if __name__=='__main__':main()
