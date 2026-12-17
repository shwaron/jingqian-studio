"""Test isolated Seedream review and replay protection without Internet access."""
import base64
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from datetime import datetime,timedelta,timezone
import os
from PIL import Image
import app, board, harness, seedream, workspace, workflow

def rejected(fn):
    try:fn()
    except ValueError:return
    raise AssertionError("Expected rejection")

def main():
    with TemporaryDirectory(dir=board.ROOT/"projects") as tmp,patch.dict(os.environ,ARK_API_KEY="local-fixture"),patch("seedream.requests.post") as post:
        root=Path(tmp)/"sample"
        doc=board.read(board.ROOT/'examples'/'首稿一镜.json')
        workspace.create(root,title=doc['title'],idea=doc['idea'])
        b=board.board(root,True)
        draft,_=harness.prepare(root,b,None,doc)
        workspace.replace(root,b,draft,"example")
        b=board.board(root,True)
        target=b['assets'][0]['key']
        for model in seedream.MODELS:
            p=seedream.plan(root,b,target,model)
            assert p['request']['output_format']=='png' and 'image' not in p['request']
        rejected(lambda:seedream.plan(root,b,target,'unknown'))
        rejected(lambda:seedream.plan(root,b,'K89'))
        info=seedream.plan(root,b,'K00')
        assert info['request']['size']=='1152x2048'
        args=dict(op="seedream",model=info['request']['model'],version=b["version"],key='K00',
                  prompt=info['request']['prompt'],reviewed=info['reviewed'],confirm=True)
        for change in (dict(confirm=False),dict(prompt='different'),dict(key=target),dict(version='old')):
            rejected(lambda:app.dispatch(root,{**args,**change}))
        assert not post.called
        post.side_effect=seedream.requests.Timeout()
        rejected(lambda:app.dispatch(root,args))
        rejected(lambda:app.dispatch(root,args))
        assert post.call_count==1
        post.side_effect=None
        post.return_value.status_code=200
        post.return_value.json.return_value={"data":[{"b64_json":"bad"}]}
        args.update(reviewed=seedream.plan(root,b,'K00')['reviewed'])
        rejected(lambda:app.dispatch(root,args))
        assert not list((root/'proposals').glob('*.json'))
        buf=BytesIO()
        Image.new("RGB",(1152,2048),"gray").save(buf,"PNG")
        post.return_value.json.return_value={"data":[{"b64_json":base64.b64encode(buf.getvalue()).decode()}]}
        args.update(reviewed=seedream.plan(root,b,'K00')['reviewed'])
        r=app.dispatch(root,args)
        rejected(lambda:app.dispatch(root,args))
        assert post.call_count==3 and not post.call_args.kwargs['allow_redirects']
        item=board.read(root/'proposals'/(r['id']+'.json'))
        assert workflow.proposal_png(root,item).read_bytes()==buf.getvalue()
        sha=item['media']['sha']
        path=root/'seedream'/'originals'/(sha+'.json')
        assert seedream.source(root,sha)['inWindow']
        board.put(path,{**board.read(path),"created":(datetime.now(timezone.utc)-timedelta(days=31)).isoformat()})
        assert not seedream.source(root,sha)['inWindow']
        app.dispatch(root,dict(op='decline',proposal=r['id'],note='test',version=b['version']))
        assert board.board(root,True)['version']==b["version"] and not (root/'frames'/'K00.png').exists()
        print('OK text-only models, stale and replay rejection, timeout, invalid PNG, original bytes, expiry and declined draft')

if __name__=='__main__':main()
