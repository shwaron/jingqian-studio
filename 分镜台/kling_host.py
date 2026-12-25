"""Serial, single-attempt access to the installed Kling CN plugin.

Codex owns OAuth and MCP. This process only opens an ephemeral app-server
thread, with no model turn, login prompts, credential store or project config.
"""
import json
import os
from pathlib import Path
import queue
import shutil
import subprocess
import threading


_SERVER = "kling-ai"
_GENERATE = {"image_to_video", "omni_ref_video"}
_ALLOWED = _GENERATE | {"who_am_i", "query_membership_and_credits", "file_upload", "query_tasks"}
_LOGIN = "请在可灵中国区插件详情中完成账号授权，再检查连接。"
_PLUGIN = "未找到可用的可灵中国区插件，请在 Codex 中安装并启用后重试连接。"
_UNCONFIRMED = "生成是否受理和扣点尚未确认。请先核对可灵任务记录，切勿重复提交。"


class KlingHostError(RuntimeError):
    """Only expose locally constructed messages, never server logs or URLs."""
    def __init__(self, code, message, *, uncertain=False):
        self.code, self.uncertain = code, uncertain
        super().__init__(message + (_UNCONFIRMED if uncertain else ""))


def _command():
    # Never use a relative launcher supplied by a project folder.
    search = os.pathsep.join(p for p in os.get_exec_path() if os.path.isabs(p))
    binary = shutil.which("codex", path=search)
    if not binary and os.name == "nt":
        wrapper = Path.home() / "AppData/Roaming/npm/codex.cmd"
        if wrapper.is_file():
            binary = str(wrapper)
    if not binary or not os.path.isabs(binary):
        raise KlingHostError("cli", "找不到 Codex CLI，请安装并确认工作台可从 PATH 启动 codex。")
    return [binary, "app-server", "--listen", "stdio://"]


def _failure(payload):
    # Match known cases internally. The response may include prompts, signed
    # download links, account details or the full upload ticket.
    data = json.dumps(payload, ensure_ascii=False).lower()
    if any(k in data for k in ("notloggedin", "not_logged_in", "unauthorized",
                               "login required", "authentication required", "invalid_token", "未登录")):
        return KlingHostError("auth", _LOGIN)
    if "membershipneed" in data:
        return KlingHostError("membership", "当前账号没有此模型或规格的使用权限。")
    if "insufficient" in data and "credit" in data or "灵感值不足" in data:
        return KlingHostError("credits", "可灵可用灵感值不足。")
    return KlingHostError("provider", "可灵插件未能完成请求，请在可灵中核对服务状态及参数。")


def _payload(response):
    """Accept MCP structuredContent or one unambiguous JSON object in text."""
    if response.get("isError"):
        raise _failure(response)
    value = response.get("structuredContent")
    if isinstance(value, dict) and value:
        return value
    parts = [part["text"] for part in response.get("content") or []
             if isinstance(part, dict) and part.get("type") == "text"
             and isinstance(part.get("text"), str)]
    candidates = []
    for part in [*parts, *(["".join(parts)] if len(parts) > 1 else [])]:
        try:
            decoded = json.loads(part)
        except (ValueError, RecursionError):
            continue
        if isinstance(decoded, dict) and decoded and decoded not in candidates:
            candidates.append(decoded)
    if len(candidates) != 1:
        raise KlingHostError("protocol", "可灵响应缺少唯一有效的 JSON 对象。")
    return candidates[0]


def _exchange(proc, request, expected, responses):
    """One bounded round trip on a worker, including a potentially blocked write."""
    try:
        proc.stdin.write(request)
        proc.stdin.flush()
        while True:
            line = proc.stdout.readline(32 * 1024 * 1024)
            if not line or not line.endswith(b"\n"):
                break
            msg = json.loads(line)
            if not isinstance(msg, dict):
                break
            if "id" not in msg and "method" in msg:
                continue  # notification
            if "method" in msg:
                responses.put(KlingHostError("interaction", "Codex 需要用户操作，请打开插件详情核对授权。"))
                return
            if msg.get("id") != expected:
                break
            if "error" in msg:
                responses.put(_failure(msg["error"]))
                return
            if isinstance(msg.get("result"), dict):
                responses.put(msg["result"])
                return
            break
    except (OSError, ValueError, RecursionError):
        pass
    responses.put(KlingHostError("transport", "Codex 插件连接中断或返回格式无效。"))


class KlingHost:
    """Use as a context manager. calls never retry, including on timeout."""
    def __init__(self, *, timeout=90):
        self.timeout = timeout
        self.tools = {}
        self._proc = self._thread = None
        self._seq = 0
        self._lock = threading.RLock()

    def __enter__(self):
        with self._lock:
            if self._proc is not None:
                raise KlingHostError("state", "此可灵会话已打开。")
            try:
                self._proc = subprocess.Popen(
                    _command(), cwd=Path.home(), stdin=subprocess.PIPE,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            except OSError:
                raise KlingHostError("cli", "无法启动 Codex CLI，请检查安装路径和执行权限。") from None
            try:
                self._rpc("initialize", {"clientInfo": {"name": "jingqian", "version": "1.0.0"},
                                         "capabilities": {"experimentalApi": True}})
                started = self._rpc("thread/start", {"ephemeral": True, "sandbox": "read-only",
                                                     "approvalPolicy": "never"})
                thread = started.get("thread")
                if not isinstance(thread, dict) or not isinstance(thread.get("id"), str) or not thread["id"]:
                    raise KlingHostError("protocol", "未能启动 Codex 临时会话。")
                self._thread = thread["id"]
                self.tools = self._discover()
                return self
            except BaseException:
                self.close()
                raise

    def _discover(self):
        cursor, seen, found = None, set(), None
        while True:
            page = self._rpc("mcpServerStatus/list", {"threadId": self._thread, "limit": 40, "cursor": cursor})
            if not isinstance(page.get("data"), list):
                raise KlingHostError("protocol", "Codex 未返回有效插件列表，请检查版本。")
            for server in page["data"]:
                if not isinstance(server, dict) or server.get("name") != _SERVER:
                    continue
                plugin = server.get("pluginId")
                if found is not None or not isinstance(plugin, str) or not plugin.startswith("kling-ai-cn@"):
                    raise KlingHostError("plugin", "可灵服务来源与中国区插件不符，请核对是否存在重名服务。")
                found = server
            cursor = page.get("nextCursor")
            if not cursor:
                break
            if not isinstance(cursor, str) or cursor in seen or len(seen) >= 100:
                raise KlingHostError("protocol", "Codex 插件列表分页异常。")
            seen.add(cursor)
        if not found:
            raise KlingHostError("plugin", _PLUGIN)
        if found.get("authStatus") != "oAuth":
            raise KlingHostError("auth", _LOGIN)
        if not isinstance(found.get("tools"), dict) or not found["tools"]:
            raise KlingHostError("tools", "可灵工具未加载，请检查网络和插件版本。")
        return found["tools"]

    def _rpc(self, method, params):
        self._seq += 1
        req = dict(jsonrpc="2.0", id=self._seq, method=method, params=params)
        try:
            raw = (json.dumps(req, ensure_ascii=False, allow_nan=False) + "\n").encode()
        except (TypeError, ValueError, RecursionError):
            raise KlingHostError("arguments", "可灵工具参数无法编码为 JSON。") from None
        if method == "thread/start":
            raw = b'{"jsonrpc":"2.0","method":"initialized"}\n' + raw
        responses = queue.Queue()
        worker = threading.Thread(target=_exchange, args=(self._proc, raw, self._seq, responses), daemon=True)
        worker.start()
        try:
            result = responses.get(timeout=self.timeout)
        except queue.Empty:
            self.close()
            raise KlingHostError("timeout", "等待可灵插件响应超时。") from None
        if isinstance(result, KlingHostError):
            self.close()
            raise result
        return result

    def call(self, tool, arguments):
        with self._lock:
            if self._thread is None:
                raise KlingHostError("state", "可灵会话未打开或已结束。")
            if not isinstance(tool, str) or tool not in _ALLOWED or tool not in self.tools:
                raise KlingHostError("tools", "此工具未获工作台允许或未在可灵插件中加载。")
            if not isinstance(arguments, dict):
                raise KlingHostError("arguments", "可灵工具参数须是 JSON 对象。")
            try:
                response = self._rpc("mcpServer/tool/call", dict(threadId=self._thread,
                                     server=_SERVER, tool=tool, arguments=arguments))
                return _payload(response)
            except KlingHostError as err:
                if tool in _GENERATE and err.code != "arguments":
                    raise KlingHostError(err.code, str(err), uncertain=True) from None
                raise

    def close(self):
        with self._lock:
            proc, self._proc = self._proc, None
            self._thread, self.tools = None, {}
            if proc is None:
                return
            try:
                proc.stdin.close()
            except OSError:
                pass
            try:
                proc.wait(timeout=3)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
            proc.stdout.close()

    def __exit__(self, *exc):
        self.close()
