"""Offline Kling 4.5 contract tests. No Codex, DNS, upload or generation."""
from hashlib import sha256
import io
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from uuid import UUID

from PIL import Image

import kling_api as api


URL = "https://cdn.example.org/a%2Fb.png?sig=SECRET%3D&doc=a+b"
TICKET = dict(upload_url="https://up.example.org/post?v=1", ticket="one-time-SECRET")
MP4 = b"\x00\x00\x00\x18ftypisom" + bytes(12)


def model():
    args = dict(duration=["3", "5", "45"], resolution=["480p", "1080p"],
                aspect_ratio=["9:16"], imageCount=["1"])
    return dict(model=api.MODEL,
                arguments=[dict(name="prompt", required=True)] +
                          [dict(name=k, allowedValues=v) for k, v in args.items()],
                inputs=[dict(name="first_image", allowedInputTypes=["URL"], required=True),
                        dict(name="tail_image", allowedInputTypes=["URL"])])


def item():
    return dict(mode="frames", shot="S01", seconds=5, prompt="动作连贯，原声。",
                images=[dict(role="first_frame"), dict(role="last_frame")])


class Response(io.BytesIO):
    def __init__(self, body, status=200, length=None):
        super().__init__(body)
        self.status = status
        self.length = length

    def getheader(self, key):
        assert key == "Content-Length"
        return self.length


class TestApi(unittest.TestCase):
    def setUp(self):
        self.trace = api.trace_id()
        self.host = MagicMock()
        self.host.tools = {k: {} for k in ("who_am_i", "file_upload", "image_to_video",
                                          "query_membership_and_credits", "query_tasks")}
        self.host.tools["who_am_i"] = dict(inputSchema=dict(properties=dict(tools=dict(type="array"))))
        self.host._media_cache = {}

    def test_session_and_uuid(self):
        self.assertEqual(UUID(self.trace).version, 7)
        self.assertNotEqual(self.trace, api.trace_id())
        with patch.object(api, "KlingHost") as cls:
            cls.return_value.__enter__.return_value = self.host
            with self.assertRaisesRegex(ValueError, "断开"):
                with api.session() as h:
                    h._media_cache["x"] = URL
                    raise api.KlingHostError("transport", "断开")
            self.assertFalse(self.host._media_cache)

    def test_live_contract(self):
        self.host.call.return_value = dict(availableModels=dict(image_to_video=dict(models=[model()])))
        self.assertEqual(api.capabilities(self.host, self.trace), model())
        self.host.call.assert_called_once_with("who_am_i", dict(taskTraceId=self.trace, tools=["image_to_video"]))
        self.host.call.return_value = dict(availableModels=dict(image_to_video=dict(models=[dict(model="other")])))
        with self.assertRaises(ValueError):
            api.capabilities(self.host, self.trace)
        del self.host.tools["file_upload"]
        with self.assertRaises(ValueError):
            api.capabilities(self.host, self.trace)
        self.assertEqual(self.host.call.call_count, 2)

    def test_balance(self):
        value = dict(membershipType="VIP", membershipTypeDescription="会员", availableRemainCredits=0)
        self.host.call.return_value = value
        self.assertEqual(api.balance(self.host, self.trace), dict(member="会员", credits=0))
        self.host.call.assert_called_once_with("query_membership_and_credits", dict(taskTraceId=self.trace))
        for bad in [None, {}, dict(availableRemainCredits=200), *(
                dict(value, availableRemainCredits=n) for n in [False, "100", -1, float("nan"), float("inf")])]:
            self.host.call.return_value = bad
            with self.assertRaises(ValueError):
                api.balance(self.host, self.trace)

    def test_request_shape(self):
        shot = item()
        answer = api.request(model(), self.trace, shot, [URL, URL + "2"])
        self.assertEqual(answer["taskTraceId"], self.trace)
        self.assertEqual(answer["model"], "kling-video-v4_5_preview")
        self.assertIn("S01", answer["rationale"])
        self.assertEqual({p["name"]: p["value"] for p in answer["arguments"]},
                         dict(prompt=shot["prompt"], duration="5", resolution="480p",
                              aspect_ratio="9:16", imageCount="1"))
        self.assertEqual(answer["inputs"], [dict(name="first_image", inputType="URL", url=URL),
                                            dict(name="tail_image", inputType="URL", url=URL + "2")])
        shot.update(mode="relay", images=shot["images"][:1])
        self.assertEqual(api.request(model(), self.trace, shot, [URL])["inputs"], answer["inputs"][:1])

    def test_fail_closed(self):
        for change in (dict(mode="omni"), dict(mode="relay"), dict(images=[]),
                       dict(images=item()["images"][::-1]), dict(seconds=4), dict(seconds=5.0), dict(prompt="")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                api.validate(model(), dict(item(), **change))
        for idx in range(5):
            m = model()
            if idx == 0:
                m["arguments"][2]["allowedValues"] = ["1080p"]
            elif idx == 1:
                m["inputs"][1]["allowedInputTypes"] = []
            elif idx == 2:
                m["arguments"].append(dict(name="new", required=True))
            elif idx == 3:
                m["inputs"].append(dict(name="new", required=True))
            else:
                m["model"] = "unapproved"
            with self.assertRaises(ValueError):
                api.validate(m, item())
        for urls in ([URL], [URL, "file:///local"]):
            with self.assertRaises(ValueError):
                api.request(model(), self.trace, item(), urls)


class TestTransfer(unittest.TestCase):
    def setUp(self):
        self.host = MagicMock()
        self.host._media_cache = {}
        self.host.call.return_value = TICKET
        self.trace = api.trace_id()
        td = TemporaryDirectory()
        self.addCleanup(td.cleanup)
        self.frame = Path(td.name) / "first.png"
        self.clip = self.frame.with_name("clip.mp4")
        Image.new("RGB", (320, 568)).save(self.frame)
        self.raw = self.frame.read_bytes()
        self.sha = sha256(self.raw).hexdigest()
        self.dns = self.enterContext(patch.object(api.socket, "getaddrinfo"))
        self.dns.return_value = [(2, 1, 6, "", ("93.184.216.34", 443))]
        self.connect = self.enterContext(patch.object(api.socket, "create_connection"))
        self.context = self.enterContext(patch.object(api.ssl, "create_default_context")).return_value
        self.conn = self.enterContext(patch.object(api.http.client, "HTTPSConnection")).return_value

    def upload(self):
        return api.upload(self.host, self.trace, self.frame, self.sha)

    def test_ticket_and_preserved_signed_url(self):
        self.conn.getresponse.return_value = Response(json.dumps(dict(data=dict(url=URL))).encode())
        self.assertEqual(self.upload(), URL)
        self.assertEqual(self.upload(), URL)
        self.host.call.assert_called_once_with("file_upload", dict(taskTraceId=self.trace, filename="first.png",
                                               size=len(self.raw), contentType="image/png"))
        self.conn.request.assert_called_once()
        args, kwargs = self.conn.request.call_args
        self.assertEqual(args, ("POST", "/post?v=1"))
        self.assertIn("multipart/form-data", kwargs["headers"]["Content-Type"])
        for part in (self.raw, TICKET["ticket"].encode(), b'name="ticket"', b'name="file"', b'image/png'):
            self.assertIn(part, kwargs["body"])
        self.frame.write_bytes(self.raw + b"tampering")
        with self.assertRaises(ValueError):
            self.upload()

    def test_image_limits_before_ticket(self):
        self.sha = "wrong"
        with self.assertRaises(ValueError):
            self.upload()
        for size, fmt in [((250, 400), "PNG"), ((301, 608), "JPEG"), ((320, 568), "GIF")]:
            Image.new("RGB", size).save(self.frame, format=fmt)
            self.sha = sha256(self.frame.read_bytes()).hexdigest()
            with self.assertRaises(ValueError):
                self.upload()
        self.host.call.assert_not_called()
        self.connect.assert_not_called()

    def test_ticket_expired_and_failure_redaction(self):
        self.host.call.return_value = dict(TICKET, expire_at=1)
        with self.assertRaises(ValueError):
            self.upload()
        self.connect.assert_not_called()
        self.host.call.return_value = TICKET
        for body in (b"SECRET", b'{"error":"SECRET"}', b'{"url":"http://localhost/SECRET"}'):
            self.conn.getresponse.return_value = Response(body)
            with self.assertRaises(ValueError) as caught:
                self.upload()
            self.assertNotIn("SECRET", str(caught.exception))
        self.assertEqual(self.conn.request.call_count, 3)

    def test_download_pinned_tls(self):
        self.conn.getresponse.return_value = Response(MP4, length=str(len(MP4)))
        api.download(URL, self.clip)
        self.connect.assert_called_once_with(("93.184.216.34", 443), timeout=15)
        self.assertEqual(self.context.wrap_socket.call_args.kwargs["server_hostname"], "cdn.example.org")
        self.assertEqual(self.conn.request.call_args.args, ("GET", "/a%2Fb.png?sig=SECRET%3D&doc=a+b"))
        self.assertEqual(self.clip.read_bytes(), MP4)

    def test_unsafe_destinations(self):
        for prefix in ("http://cdn.example.org", "https://127.0.0.1", "https://[::1]", "https://a.local",
                       "https://user@cdn.example.org", "https://cdn.example.org:8443", "https://localhost"):
            with self.assertRaises(ValueError) as caught:
                api.download(prefix + "/SECRET", self.clip)
            self.assertNotIn("SECRET", str(caught.exception))
        self.dns.assert_not_called()
        self.dns.return_value.append((2, 1, 6, "", ("192.168.0.1", 443)))
        with self.assertRaises(ValueError):
            api.download(URL, self.clip)
        self.connect.assert_not_called()

    def test_download_partial_cleanup(self):
        self.clip.write_bytes(b"previous")
        cases = [Response(b"html" * 4), Response(MP4, status=302), Response(MP4, status=206),
                 Response(MP4, length="99"), Response(MP4, length="31"), Response(MP4 * 2)]
        with patch.object(api, "_VIDEO_LIMIT", 32):
            for case in cases:
                self.conn.getresponse.return_value = case
                with self.assertRaises(ValueError) as caught:
                    api.download(URL, self.clip)
                self.assertNotIn("SECRET", str(caught.exception))
                self.assertEqual(self.clip.read_bytes(), b"previous")
                self.assertFalse(list(self.clip.parent.glob("*.part")))
        self.assertEqual(self.conn.request.call_count, len(cases))


if __name__ == "__main__":
    unittest.main()
