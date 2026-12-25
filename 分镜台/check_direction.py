"""Offline script review checks without generating footage."""
import director
import speech

def main():
    for op in ("script","rewrite","audit"):
        assert director.CRAFT in director.write_prompt({},op,"")
    shot=dict(lines=[[0,1,"来了来了！"],[1.05,3,"我听到了。"]],
              direction=dict(voices=[dict(actor="a",read="短促，连读。"),
                                     dict(actor="b",read="先轻声说「我」。")]))
    notes=speech.delivery_notes(shot)
    assert len(notes)==2 and all("第 2 句" in s for s in notes)
    shot["direction"]["voices"][1]["read"]="轻声起，句尾放松。"
    shot["lines"][1][0]=1.25
    assert not speech.delivery_notes(shot)
    assert not speech.delivery_notes(dict(lines=[]))
    assert not speech.delivery_notes(dict(lines=shot["lines"]))
    shot["direction"]["voices"][0]["read"]="来了来了！"
    assert len(speech.delivery_notes(shot))==1
    print("OK director guidance, quote checks, turn-taking, intentional speech and legacy shots")

if __name__=="__main__":main()
