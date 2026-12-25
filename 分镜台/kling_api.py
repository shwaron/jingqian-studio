"""Kling CN 4.5 draft contract and media transport. No generation calls here."""
from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import http.client
import io
import ipaddress
import json
import math
from pathlib import Path
import re
import secrets
import socket
import ssl
import tempfile
import time
from urllib.parse import urlsplit
from uuid import UUID

from PIL import Image
from urllib3.filepost import encode_multipart_formdata

from kling_host import KlingHost, KlingHostError


MODEL = "kling-video-v4_5_preview"
_TOOLS = {"who_am_i", "query_membership_and_credits", "file_upload", "image_to_video", "query_tasks"}
_FIXED = {"resolution": "480p", "aspect_ratio": "9:16", "imageCount": "1"}
_IMAGE_LIMIT = 30_000_000
_VIDEO_LIMIT = 800_000_000


def trace_id():
    """RFC 9562 UUIDv7 on Python versions before uuid.uuid7."""
    return str(UUID(int=((time.time_ns() // 1_000_000) << 80) | (7 << 76)
                    | (secrets.randbits(12) << 64) | (2 << 62) | secrets.randbits(62)))


@contextmanager
def session():
    try:
        with KlingHost() as host:
            host._media_cache = {}
            try:
                yield host
            finally:
                host._media_cache.clear()
    except KlingHostError as exc:
        raise ValueError(str(exc)) from None


def _require(ok, message):
    if not ok:
        raise ValueError(message)


def _fields(rows):
    _require(isinstance(rows, list), "可灵未提供有效的模型参数列表。")
    fields = {}
    for row in rows:
        key = row.get("name") if isinstance(row, dict) else None
        _require(isinstance(key, str) and key and key not in fields, "可灵模型字段缺失或重复。")
        fields[key] = row
    return fields


def _contract(model):
    _require(isinstance(model, dict) and model.get("model") == MODEL, "账号没有可灵 4.5 Preview 图生视频权限。")
    args, inputs = _fields(model.get("arguments")), _fields(model.get("inputs"))
    _require({"prompt", "duration", *_FIXED} <= args.keys() and "first_image" in inputs,
             "可灵模型参数不完整，无法按审核规格制作。")
    for key, value in _FIXED.items():
        choices = args[key].get("allowedValues")
        _require(isinstance(choices, list) and value in choices,
                 "当前可灵账号不支持 480p、9:16 的单条样片，请核对账号规格。")
    return args, inputs


def capabilities(host, trace):
    _require(_TOOLS <= host.tools.keys(), "可灵图生视频、素材或查询工具未完整加载，请刷新插件。")
    params = {"taskTraceId": trace}
    props = host.tools["who_am_i"].get("inputSchema", {}).get("properties", {})
    if props.get("tools", {}).get("type") == "array":
        params["tools"] = ["image_to_video"]
    result = host.call("who_am_i", params)
    try:
        models = result["availableModels"]["image_to_video"]["models"]
        matches = [m for m in models if isinstance(m, dict) and m.get("model") == MODEL]
    except (KeyError, TypeError):
        matches = []
    _require(len(matches) == 1, "当前账号未返回可灵 4.5 Preview 图生视频规格，不能自动切换其他模型。")
    _contract(matches[0])
    return matches[0]


def balance(host, trace):
    result = host.call("query_membership_and_credits", {"taskTraceId": trace})
    _require(isinstance(result, dict), "未能核实可灵会员和余额。")
    member = result.get("membershipTypeDescription") or result.get("membershipType")
    credits = result.get("availableRemainCredits")
    _require(isinstance(member, str) and 0 < len(member.strip()) <= 64 and
             type(credits) in (int, float) and 0 <= credits < math.inf, "未能核实可灵会员和余额。")
    return {"member": member.strip(), "credits": credits}


def validate(model, item):
    """Check a shot against live account limits before obtaining upload tickets."""
    args, inputs = _contract(model)
    _require(isinstance(item, dict) and item.get("mode") in ("relay", "frames"), "可灵 4.5 仅接收首帧或首尾帧。")
    roles = ["first_frame"] + (["last_frame"] if item["mode"] == "frames" else [])
    images = item.get("images")
    _require(isinstance(images, list) and len(images) == len(roles) and
             all(isinstance(im, dict) and im.get("role") == role for im, role in zip(images, roles)),
             "可灵图片数量或首尾顺序与分镜不一致。")
    slots = ["first_image"] + (["tail_image"] if len(images) == 2 else [])
    _require(all(isinstance(inputs.get(k, {}).get("allowedInputTypes"), list)
                 and "URL" in inputs[k]["allowedInputTypes"] for k in slots) and
             all(k in slots or not v.get("required") for k,v in inputs.items()),
             "当前可灵规格不支持审核过的首尾图输入。")
    seconds, prompt = item.get("seconds"), item.get("prompt")
    choices = args["duration"].get("allowedValues")
    _require(type(seconds) is int and 3 <= seconds <= 45 and isinstance(choices, list)
             and str(seconds) in choices, "当前可灵模型不支持此分镜时长。")
    _require(isinstance(prompt, str) and prompt.strip(), "可灵分镜提示词不能为空。")
    _require(all(k in {"prompt", "duration", *_FIXED} or not v.get("required") for k,v in args.items()),
             "可灵模型增加了必填参数，请更新工作台再制作。")
    return slots


def request(model, trace, item, urls):
    """Build arguments for one image_to_video. The caller owns approval and billing."""
    slots = validate(model, item)
    _require(isinstance(urls, list) and len(urls) == len(slots), "可灵已上传的图片数量与分镜不一致。")
    for url in urls:
        _parse_url(url)
    values = {"prompt": item["prompt"], "duration": str(item["seconds"]), **_FIXED}
    mode = "首尾帧" if len(slots) == 2 else "首帧"
    return dict(model=MODEL, taskTraceId=trace,
                arguments=[dict(name=k, value=v) for k,v in values.items()],
                inputs=[dict(name=k, inputType="URL", url=url) for k,url in zip(slots, urls)],
                rationale=f"人审通过的单镜 {item['shot']}，按{mode}和原稿制作 {item['seconds']} 秒 9:16 竖屏 480p 样片，供剪辑和验收。")


def _public(ip):
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local)


def _parse_url(url):
    error = "可灵返回的媒体地址不安全或不完整。"
    _require(isinstance(url, str) and 0 < len(url) <= 65536 and url.isascii()
             and url.isprintable() and not any(c in url for c in (" ", "#", "\\")), error)
    try:
        parsed = urlsplit(url)
        host = parsed.hostname or ""
        port = parsed.port
    except ValueError:
        raise ValueError(error) from None
    _require(parsed.scheme == "https" and parsed.username is None and parsed.password is None
             and host and "%" not in host and port in (None, 443), error)
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        _require(re.fullmatch(r"[a-z0-9.-]+\.[a-z][a-z0-9-]*", host) and not host.endswith(
            (".localhost", ".internal", ".local", ".localdomain")), error)
    else:
        _require(_public(ip), error)
    return parsed


@contextmanager
def _https(url, body=None, content_type=None):
    """One direct TLS request. Pin DNS results while preserving hostname and signed path."""
    parsed = _parse_url(url)
    host = parsed.hostname
    try:
        ips = [ipaddress.ip_address(x[4][0]) for x in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)]
    except (OSError, ValueError, UnicodeError):
        raise ValueError("可灵媒体地址解析失败。") from None
    _require(ips and all(map(_public, ips)), "禁止连接本机或内网媒体地址。")
    address = min(ips, key=lambda ip: ip.version)
    headers = {"Content-Type": content_type} if body is not None else {}
    target = (parsed.path or "/") + ("?" + parsed.query if parsed.query else "")
    context = ssl.create_default_context()
    try:
        with closing(http.client.HTTPSConnection(host, timeout=90, context=context)) as conn:
            conn.auto_open = False
            with socket.create_connection((str(address), 443), timeout=15) as tcp:
                conn.sock = context.wrap_socket(tcp, server_hostname=host)
                conn.sock.settimeout(90)
                conn.request("POST" if body is not None else "GET", target, body=body, headers=headers)
                with conn.getresponse() as response:
                    _require(200 <= response.status < 300, f"可灵媒体传输返回 HTTP {response.status}，未重试或跟随重定向。")
                    yield response
    except (OSError, http.client.HTTPException):
        raise ValueError("可灵媒体传输失败，请核对连接和下载链接有效期。") from None


def _image(path, expected_sha):
    with path.open("rb") as stream:
        raw = stream.read(_IMAGE_LIMIT + 1)
    _require(0 < len(raw) <= _IMAGE_LIMIT, "可灵上传图片不能为空或超过 30 MB。")
    _require(hashlib.sha256(raw).hexdigest() == expected_sha, "图片内容与审核时的哈希不一致，已停止上传。")
    try:
        with Image.open(io.BytesIO(raw)) as image:
            mime = {"PNG":"image/png", "JPEG":"image/jpeg"}.get(image.format)
            _require(mime and not getattr(image, "is_animated", False), "可灵仅接收 PNG 或 JPG 静帧。")
            small, large = sorted(image.size)
            _require(300 <= small and large < 4096 and large <= 2 * small,
                     "可灵图片短边至少 300 像素，长边小于 4096 像素，长宽比不超过 2:1。")
            image.verify()
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
    except (Image.DecompressionBombError, OSError, SyntaxError):
        raise ValueError("可灵上传图片损坏或尺寸无效。") from None
    return raw, mime


def _expiry(value):
    if value is None:
        return
    try:
        if isinstance(value, str) and not value.isdigit():
            expiry = datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
        else:
            expiry = float(value)
            if expiry > 1e11:
                expiry /= 1000
    except (ValueError, TypeError, OverflowError, OSError):
        raise ValueError("可灵上传凭据有效期异常。") from None
    _require(time.time() < expiry < math.inf, "可灵上传凭据已失效。")


def upload(host, trace, path, expected_sha):
    path = Path(path)
    raw, mime = _image(path, expected_sha)
    cache = getattr(host, "_media_cache", {})
    if expected_sha in cache:
        return cache[expected_sha]
    data = host.call("file_upload", dict(taskTraceId=trace, filename=path.name, size=len(raw), contentType=mime))
    if isinstance(data.get("data"), dict):
        data = data["data"]
    ticket = data.get("ticket")
    _require(isinstance(ticket, str) and ticket.strip(), "未获得可灵单次上传凭据。")
    _expiry(data.get("expireAt", data.get("expire_at")))
    body, kind = encode_multipart_formdata([("ticket", ticket), ("file", (path.name, raw, mime))])
    with _https(data.get("uploadUrl") or data.get("upload_url"), body, kind) as response:
        payload = response.read(1_000_001)
    _require(len(payload) <= 1_000_000, "可灵上传响应过大。")
    try:
        uploaded = json.loads(payload)
    except (ValueError, RecursionError):
        raise ValueError("可灵未返回有效的上传结果。") from None
    _require(isinstance(uploaded, dict) and uploaded.get("success") is not False
             and not uploaded.get("error"), "可灵上传失败。")
    data = uploaded.get("data", uploaded)
    url = data.get("url") if isinstance(data, dict) else None
    _parse_url(url)
    cache[expected_sha] = url
    return url


def download(url, path):
    """Publish only a complete MP4 into the existing take directory."""
    path = Path(path)
    partial = None
    try:
        with _https(url) as response:
            size = response.getheader("Content-Length")
            _require(response.status == 200 and (size is None or
                     re.fullmatch(r"[0-9]{1,10}", size) and 0 < int(size) <= _VIDEO_LIMIT),
                     "可灵视频不完整或超过 800 MB。")
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False) as stream:
                partial = Path(stream.name)
                while block := response.read(256 * 1024):
                    _require(stream.tell() + len(block) <= _VIDEO_LIMIT, "可灵视频超过 800 MB。")
                    stream.write(block)
                _require(stream.tell() > 8 and (size is None or stream.tell() == int(size)), "可灵视频下载不完整。")
                stream.seek(4)
                _require(stream.read(4) == b"ftyp", "可灵未返回有效 MP4 视频。")
        partial.replace(path)
    finally:
        if partial is not None:
            partial.unlink(missing_ok=True)
