"""Offline QA checks for a generated issue with a single-use browser profile."""
from pathlib import Path
import json
from playwright.sync_api import sync_playwright
root=Path(__file__).resolve().parent
def check():
    with sync_playwright() as p:
        browser=p.chromium.launch(channel="chrome",headless=True)
        page=browser.new_page(viewport=dict(width=1400,height=960))
        errors=[]
        page.on("pageerror",lambda e:errors.append(str(e)))
        page.goto((root/"视频选题中心.html").as_uri())
        assert not errors,errors
        assert page.locator("article").count()==10
        assert page.locator("article button.make").count()==10
        target=page.evaluate("""() => {
            let url;const original=window.open;
            try{ window.open=x=>{url=x};document.querySelectorAll('button.make')[2].click() }
            finally{ window.open=original }
            return url
        }""")
        issue=json.loads(page.locator("#data").text_content())[0]
        assert target==f"http://127.0.0.1:18736/?day={issue['day']}&pick=3"
        assert issue==json.loads((root/"archive"/(issue["day"]+".json")).read_text(encoding="utf-8"))
        assert (root/"今日选题.md").read_text(encoding="utf-8").count("\n## ")==11
        assert page.locator("article a").count()>=10
        assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
        page.screenshot(path=str(root/"work"/"desktop.png"))
        page.locator(".star").first.click()
        page.reload()
        page.locator("#stars").click()
        assert page.locator("article").count()==1
        page.locator(".star").click()
        assert page.locator("article").count()==0
        page.locator("#stars").click()
        page.locator("#search").fill(issue["cards"][1]["title"])
        assert page.locator("article").count()==1
        page.locator("#search").fill("")
        page.locator("#filters button").nth(1).click()
        assert page.locator("article").count()==sum(c["tag"]==issue["cards"][0]["tag"] for c in issue["cards"])
        page.locator("#filters button").first.click()
        page.set_viewport_size(dict(width=375,height=812))
        page.screenshot(path=str(root/"work"/"mobile.png"))
        page.locator("article details summary").first.click()
        assert not page.evaluate("document.documentElement.scrollWidth>innerWidth")
        assert not errors,errors
        browser.close()
        print("OK",issue["day"],"desktop + mobile / 10 cards / sources / filters / saved / archive")
if __name__=="__main__":check()
