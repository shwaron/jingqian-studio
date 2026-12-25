"""Offline stdio contract tests. The child is Python, never Codex or Kling."""
import sys
import unittest
from unittest.mock import patch

import kling_host as bridge


FAKE = r"""
import json, sys
mode = sys.argv[1]
def send(**msg):
    print(json.dumps(dict(jsonrpc="2.0", **msg)), flush=True)
def receive(method):
    req = json.loads(sys.stdin.readline())
    assert req["method"] == method, method
    return req
init = receive("initialize")
assert init["params"]["capabilities"]["experimentalApi"]
send(method="plugin/notice")
send(id=init["id"], result={})
assert "id" not in receive("initialized")
start = receive("thread/start")
assert start["params"] == dict(ephemeral=True, sandbox="read-only", approvalPolicy="never")
send(id=start["id"], result={"thread":{"id":"session"}})
for page in (None, "next"):
    item = receive("mcpServerStatus/list")
    assert item["params"]["threadId"] == "session" and item["params"]["cursor"] == page
    tools = {n:{"name":n} for n in ("who_am_i", "query_tasks", "image_to_video", "file_upload", "logout")}
    server = dict(name="kling-ai", pluginId="kling-ai-cn@test", authStatus="oAuth", tools=tools)
    if mode == "untrusted": server["pluginId"] = None
    if mode == "disconnected": server["authStatus"] = "notLoggedIn"
    if mode == "absent": server["name"] = "other"
    send(id=item["id"], result=dict(data=[server] if page else [],
         nextCursor="next" if mode=="loop" or not page else None))
for line in sys.stdin:
    req = json.loads(line)
    assert req["method"] == "mcpServer/tool/call"
    params = req["params"]
    assert params["server"] == "kling-ai" and params["threadId"] == "session"
    which = params["arguments"].get("test")
    def answer(result):
        send(id=req["id"], result=result)
    def text(s):
        return {"type":"text", "text":s}
    if which=="text":
        answer(dict(content=[text('{"generationId":"example","status":"RUNNING"}')]))
    elif which=="split":
        answer(dict(content=[text('{"ok":'),text('true}')]))
    elif which=="malformed":
        answer(dict(content=[text('secret.invalid/LOCAL-SECRET')]))
    elif which=="credentials":
        answer(dict(isError=True,content=[text('Unauthorized https://secret.invalid/LOCAL-SECRET')]))
    elif which=="timeout":
        # Input must be closed once the caller times out, with no second submission.
        for extra in sys.stdin:
            raise AssertionError("unexpected repeat")
        break
    elif which=="rpc":
        send(id=req["id"], error={"code":-32603, "message":"LOCAL-SECRET"})
    elif which=="eof":
        break
    elif which=="approval":
        send(id=20, method="mcpServer/elicitation/request", params={"reason":"LOCAL-SECRET"})
    else:
        answer(dict(structuredContent={"echo":params["arguments"]}, content=[text("ignored")]))
"""


def fake(mode="normal"):
    return patch.object(bridge, "_command", return_value=[sys.executable, "-B", "-X", "utf8", "-u", "-c", FAKE, mode])


class TestKlingHost(unittest.TestCase):
    def test_pagination_and_content(self):
        with fake(), bridge.KlingHost() as host:
            self.assertIn("logout", host.tools)
            self.assertEqual(host.tools["query_tasks"], {"name":"query_tasks"})
            self.assertEqual(host.call("who_am_i", {"note":"原声"}), {"echo":{"note":"原声"}})
            self.assertEqual(host.call("query_tasks", {"test":"text"}),
                             {"generationId":"example", "status":"RUNNING"})
            self.assertEqual(host.call("query_tasks", {"test":"split"}), {"ok":True})
            proc = host._proc
        self.assertIsNotNone(proc.poll())
        self.assertFalse(host.tools)
        with self.assertRaises(bridge.KlingHostError):
            host.call("who_am_i", {})

    def test_denied_before_send(self):
        with fake(), bridge.KlingHost() as host:
            for tool, args in [("logout", {}), ("omni_ref_video", {}),
                               ("image_to_video", {"bad":float("nan")}), ("query_tasks", [])]:
                with self.subTest(tool=tool), self.assertRaises(bridge.KlingHostError) as caught:
                    host.call(tool, args)
                self.assertFalse(caught.exception.uncertain)
            self.assertEqual(host.call("query_tasks", {}), {"echo":{}})

    def test_discovery_fails_closed(self):
        for mode, code in [("absent","plugin"), ("disconnected","auth"),
                           ("untrusted","plugin"), ("loop","protocol")]:
            host = bridge.KlingHost()
            with self.subTest(mode=mode), fake(mode), self.assertRaises(bridge.KlingHostError) as caught:
                with host:
                    self.fail("discovery should fail")
            self.assertEqual(caught.exception.code, code)
            self.assertIsNone(host._proc)

    def test_errors_are_redacted_and_not_retried(self):
        for mode, code in [("malformed","protocol"), ("credentials","auth"), ("timeout","timeout"),
                           ("rpc","provider"), ("eof","transport"), ("approval","interaction")]:
            with self.subTest(mode=mode), fake(), bridge.KlingHost() as host:
                host.timeout = 0.4
                with patch.object(host, "_rpc", wraps=host._rpc) as invoke:
                    with self.assertRaises(bridge.KlingHostError) as caught:
                        host.call("image_to_video", {"test":mode})
                invoke.assert_called_once()
                self.assertEqual(caught.exception.code, code)
                self.assertTrue(caught.exception.uncertain)
                self.assertNotIn("SECRET", repr(caught.exception))
                self.assertNotIn("secret.invalid", str(caught.exception))


if __name__ == "__main__":
    unittest.main()
