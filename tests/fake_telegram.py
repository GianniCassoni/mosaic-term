"""A small Telegram on 127.0.0.1: the part of the Bot API that Mosaic uses, and the phone of the user on the other side.

Nothing here knows the real API's address. The phone's side: say(), press() and what the chat shows (`chat`, `texts()`).
What the program did is in `asked`, in order. trouble(...) makes the next answers go wrong.
"""
import copy
import email.parser
import email.policy
import http.server
import itertools
import json
import socket
import threading
import time
import urllib.parse

TOKEN = "123456789:EXAMPLE-not-a-real-token-EXAMPLE-00"        # the form of a real one, clearly invented
OTHER_TOKEN = "987654321:EXAMPLE-of-another-bot-EXAMPLE-0000"
USER = {"id": 5001, "is_bot": False, "first_name": "Example Person", "username": "example_person"}
STRANGER = {"id": 6002, "is_bot": False, "first_name": "Example Stranger"}
BOT = {"id": 123456789, "is_bot": True, "first_name": "Example Bot", "username": "example_mosaic_bot"}


class Refused(Exception):
    def __init__(self, code, text, **parameters):
        super().__init__(text)
        self.code, self.parameters = code, parameters


class Files(dict):
    """field -> bytes; names: field -> the file name that came with it."""

    def __init__(self):
        super().__init__()
        self.names = {}


def utf16(text):
    return len(text.encode("utf-16-le")) // 2


class FakeTelegram:
    def __init__(self, token=TOKEN, tls=None):
        self.token, self.lock = token, threading.Condition(threading.RLock())
        self.asked = []                         # (method, parameters, files, moment)
        self.paths = []                         # what was asked for that is no method of this bot
        self.chat = {}                          # message id -> message, as the phone shows it
        self.callbacks = {}                     # callback id -> answer, None until the bot has answered
        self.waiting, self.troubles = [], []    # updates; (method or None, kind, value)
        self.numbers, self.update_ids = itertools.count(100), itertools.count(700_001)
        self.poller, self.webhook, self.kept = 0, "", None
        self.files, self.downloads = {}, []     # file id -> {"path", "data", "size", "more"}; the paths that were fetched
        self.closed = False
        fake = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):
                fake.serve(self)

            do_GET = do_POST

            def log_message(self, *_args):
                pass

        class Server(http.server.ThreadingHTTPServer):
            daemon_threads, request_queue_size = True, 50

            def handle_error(self, *_args):     # the other side has gone: that is what some tests are about
                pass
        self.server = Server(("127.0.0.1", 0), Handler)
        if tls:
            self.server.socket = tls.wrap_socket(self.server.socket, server_side=True)
        self.host, self.port = self.server.server_address[:2]
        self.address = f"{self.host}:{self.port}"
        threading.Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()

    def close(self):
        with self.lock:
            self.closed = True
            self.lock.notify_all()
        self.server.shutdown()
        self.server.server_close()

    # ------------------------------------------------------------ the server
    def trouble(self, kind, value=None, method=None, times=1):
        """The next answers to this method, or to any: "error" (code, text, parameters), "slow" (seconds), "redirect" (address),
        "huge" (bytes), "nonsense" (bytes), "cut" in the middle, "drop" without an answer."""
        with self.lock:
            self.troubles += [(method, kind, value)] * times

    def serve(self, request):
        length = int(request.headers.get("Content-Length") or 0)
        body = request.rfile.read(length)
        path = urllib.parse.unquote(urllib.parse.urlsplit(request.path).path)
        with self.lock:
            if path.startswith(f"/file/bot{self.token}/") and request.command == "GET":
                return self.download(request, path.split("/", 3)[3])
            if not path.startswith(f"/bot{self.token}/"):
                self.paths.append(request.path)
                return self.reply(request, 401 if path.startswith("/bot") else 404, {"ok": False, "error_code": 401, "description": "Unauthorized"})
            method = path.rsplit("/", 1)[1]
            parameters, files = self.read(request, body)
            self.asked.append((method, parameters, files, time.monotonic()))
            self.lock.notify_all()
            trouble = next((t for t in self.troubles if t[0] in (None, method)), None)
            if trouble:
                self.troubles.remove(trouble)
        if trouble and self.go_wrong(request, *trouble[1:]):
            return None
        try:
            fn = getattr(self, "do_" + method, None)
            if not fn:
                raise Refused(404, "Not Found")
            answer = {"ok": True, "result": fn(parameters, files)}
            code = 200
        except Refused as e:
            code, answer = e.code, {"ok": False, "error_code": e.code, "description": str(e), **({"parameters": e.parameters} if e.parameters else {})}
        return self.reply(request, code, answer)

    def download(self, request, path):
        """The address of a file: no JSON, the bytes themselves."""
        self.downloads.append(path)
        self.lock.notify_all()
        trouble = next((t for t in self.troubles if t[0] == "file"), None)
        if trouble:
            self.troubles.remove(trouble)
        self.lock.release()                     # other requests go on meanwhile
        try:
            if trouble and self.go_wrong(request, *trouble[1:]):
                return
            file = next((f for f in self.files.values() if f["path"] == path), None)
            if not file:
                self.reply(request, 404, {"ok": False, "error_code": 404, "description": "Not Found"})
                return
            request.send_response(200)
            request.send_header("Content-Type", "application/octet-stream")
            if file["more"]:                    # it goes on and on, and the header doesn't say so
                request.send_header("Connection", "close")
                request.close_connection = True
            else:
                request.send_header("Content-Length", str(len(file["data"])))
            request.end_headers()
            request.wfile.write(file["data"])
            for _ in range(file["more"] // 65536):
                request.wfile.write(b"x" * 65536)
        except OSError:                         # the program has heard enough
            pass
        finally:
            self.lock.acquire()

    def go_wrong(self, request, kind, value):
        """True when that was the whole answer."""
        if kind == "slow":
            time.sleep(value)
            return False
        if kind == "error":
            code, text, parameters = (*value, {})[:3]
            self.reply(request, code, {"ok": False, "error_code": code, "description": text, **({"parameters": parameters} if parameters else {})})
        elif kind == "redirect":
            request.send_response(302)
            request.send_header("Location", value)
            request.send_header("Content-Length", "0")
            request.end_headers()
        elif kind == "huge":
            self.raw(request, 200, b'{"ok": true, "result": "' + b"x" * value + b'"}')
        elif kind == "nonsense":
            self.raw(request, 200, value)
        elif kind == "cut":
            request.send_response(200)
            request.send_header("Content-Length", "1000")
            request.end_headers()
            request.wfile.write(b'{"ok": true, "resu')
            self.drop(request)
        elif kind == "drop":
            self.drop(request)
        return True

    @staticmethod
    def drop(request):
        request.close_connection = True
        request.wfile.flush()
        request.connection.shutdown(socket.SHUT_RDWR)

    def reply(self, request, code, answer):
        self.raw(request, code, json.dumps(answer, default=lambda _picture: "(its bytes)").encode())

    @staticmethod
    def raw(request, code, data):
        request.send_response(code)
        request.send_header("Content-Type", "application/json")
        request.send_header("Content-Length", str(len(data)))
        request.end_headers()
        request.wfile.write(data)

    @staticmethod
    def read(request, body):
        kind = request.headers.get("Content-Type") or ""
        if kind.startswith("application/json"):
            return json.loads(body or b"{}"), Files()
        if not kind.startswith("multipart/form-data"):
            return dict(urllib.parse.parse_qsl(body.decode())), Files()
        whole = email.parser.BytesParser(policy=email.policy.HTTP).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + body)
        parameters, files = {}, Files()
        for part in whole.iter_parts():
            name = part.get_param("name", header="content-disposition")
            data = part.get_payload(decode=True)
            if part.get_filename() is not None:
                files[name] = data
                files.names[name] = part.get_filename()
            else:
                try:
                    parameters[name] = json.loads(data)
                except ValueError:
                    parameters[name] = data.decode()
        return parameters, files

    # ------------------------------------------------------------ methods
    def do_getMe(self, _p, _files):
        return BOT

    def do_getWebhookInfo(self, _p, _files):
        return {"url": self.webhook, "has_custom_certificate": False, "pending_update_count": len(self.waiting)}

    def do_getUpdates(self, p, _files):
        with self.lock:
            if self.webhook:
                raise Refused(409, "Conflict: can't use getUpdates method while webhook is active; use deleteWebhook to delete the webhook first")
            self.poller += 1
            mine = self.poller                  # an older request that still waits gets the 409
            self.lock.notify_all()
            if "allowed_updates" in p:
                self.kept = p["allowed_updates"]
            offset, limit = int(p.get("offset") or 0), int(p.get("limit") or 100)
            if offset < 0:
                self.waiting = self.waiting[offset:]
            elif offset:
                self.waiting = [u for u in self.waiting if u["update_id"] >= offset]
            end = time.monotonic() + float(p.get("timeout") or 0)
            while not self.waiting and time.monotonic() < end and not self.closed:
                self.lock.wait(min(1, max(0, end - time.monotonic())))
                if mine != self.poller:
                    raise Refused(409, "Conflict: terminated by other getUpdates request; make sure that only one bot instance is running")
            return copy.deepcopy(self.waiting[:limit])

    def message(self, p, old=None):
        text = p.get("text", p.get("caption"))
        name = "text" if "text" in p else "caption"
        if text is not None:
            if name == "text" and not text.strip():
                raise Refused(400, "Bad Request: message text is empty")
            if utf16(text) > (4096 if name == "text" else 1024):
                raise Refused(400, "Bad Request: message is too long")
        if p.get("parse_mode"):
            raise Refused(400, "Bad Request: the tests want no parse_mode")
        for e in p.get("entities") or p.get("caption_entities") or []:
            if e["offset"] < 0 or e["length"] <= 0 or e["offset"] + e["length"] > utf16(text):
                raise Refused(400, "Bad Request: entity beyond the end of the text")
        rows = (p.get("reply_markup") or {}).get("inline_keyboard") or []
        for button in itertools.chain(*rows):
            if not 1 <= len(button.get("callback_data", "").encode()) <= 64:
                raise Refused(400, "Bad Request: BUTTON_DATA_INVALID")
        out = old or {"message_id": next(self.numbers), "from": BOT, "date": int(time.time()), "chat": self.private(p["chat_id"])}
        if text is not None:
            out[name] = self.stored(text)
            out["entities" if name == "text" else "caption_entities"] = p.get("entities") or p.get("caption_entities") or []
        if "text" in p and p.get("link_preview_options"):
            out["link_preview_options"] = p["link_preview_options"]
        out.pop("reply_markup", None)
        if rows:
            out["reply_markup"] = {"inline_keyboard": rows}
        if not old and p.get("protect_content"):
            out["has_protected_content"] = True
        return out

    @staticmethod
    def stored(text):
        """Telegram keeps a text not quite as it was sent: only the answer says what the message really is."""
        text = "".join(c for c in text.replace("\r", "") if c not in "\u202a\u202b\u202c\u202d\u202e\u030a\u0333\u033f")
        return "".join(c if c >= " " or c == "\n" else " " for c in text).strip()

    @staticmethod
    def private(chat):
        if str(chat) not in (str(USER["id"]), str(STRANGER["id"])):
            raise Refused(400, "Bad Request: chat not found")
        return {"id": int(chat), "type": "private", "first_name": (USER if int(chat) == USER["id"] else STRANGER)["first_name"]}

    def put(self, message):
        with self.lock:
            self.chat[message["message_id"]] = message
            self.lock.notify_all()
        return copy.deepcopy(message)

    def do_sendMessage(self, p, _files):
        return self.put(self.message(p))

    def do_sendPhoto(self, p, files):
        message = self.message(p)
        message["picture"] = self.file(p.get("photo", "attach://photo"), files)         # the bytes: only for the tests
        message["photo"] = [{"file_id": f"p{message['message_id']}", "file_unique_id": "u", "width": 90, "height": 60}]
        return self.put(message)

    def do_sendDocument(self, p, files):
        message = self.message(p)
        data = files.get("document") or next(iter(files.values()), None)
        if not data:
            raise Refused(400, "Bad Request: file must be non-empty")
        if len(data) > 50 * 1024 * 1024:
            raise Refused(413, "Request Entity Too Large")
        message["bytes"] = data                 # only for the tests
        message["document"] = {"file_id": f"d{message['message_id']}", "file_unique_id": "u", "file_name": files.names.get("document"), "file_size": len(data)}
        return self.put(message)

    def do_getFile(self, p, _files):
        file = self.files.get(p["file_id"])
        if not file:
            raise Refused(400, "Bad Request: invalid file_id")
        if len(file["data"]) > 20 * 1024 * 1024:
            raise Refused(400, "Bad Request: file is too big")
        return {"file_id": p["file_id"], "file_unique_id": "u", "file_path": file["path"], **({} if file["size"] is None else {"file_size": file["size"]})}

    @staticmethod
    def file(name, files):
        data = files.get(str(name)[len("attach://"):] if str(name).startswith("attach://") else "photo")
        if not data:
            raise Refused(400, "Bad Request: there is no photo in the request")
        if len(data) > 10 * 1024 * 1024:
            raise Refused(413, "Request Entity Too Large")
        return data

    def old(self, p):
        message = self.chat.get(int(p["message_id"]))
        if not message or message["chat"]["id"] != int(p["chat_id"]) or message["from"] != BOT:
            raise Refused(400, "Bad Request: message to edit not found")
        return dict(message)

    def edited(self, old, new):
        if {k: v for k, v in old.items() if k != "edit_date"} == new:
            raise Refused(400, "Bad Request: message is not modified: specified new message content and reply markup are exactly the same")
        return self.put(dict(new, edit_date=int(time.time())))

    def do_editMessageText(self, p, _files):
        old = self.old(p)
        if "text" not in old:
            raise Refused(400, "Bad Request: there is no text in the message to edit")
        return self.edited(old, self.message(p, dict(old)))

    def do_editMessageCaption(self, p, _files):
        old = self.old(p)
        return self.edited(old, self.message(p, dict(old)))

    def do_editMessageReplyMarkup(self, p, _files):
        old = self.old(p)
        return self.edited(old, self.message({"reply_markup": p.get("reply_markup")}, dict(old)))

    def do_editMessageMedia(self, p, files):
        old, media = self.old(p), p["media"]
        new = self.message({**{k: media[k] for k in ("caption", "caption_entities") if k in media}, "reply_markup": p.get("reply_markup")}, dict(old))
        new["picture"] = self.file(media["media"], files)
        return self.edited(old, new)

    def do_deleteMessage(self, p, _files):
        with self.lock:
            if not self.chat.pop(int(p["message_id"]), None):
                raise Refused(400, "Bad Request: message to delete not found")
            self.lock.notify_all()
        return True

    def do_deleteMessages(self, p, _files):
        with self.lock:
            for number in p["message_ids"]:
                self.chat.pop(int(number), None)
            self.lock.notify_all()
        return True

    def do_answerCallbackQuery(self, p, _files):
        with self.lock:
            if self.callbacks.get(p["callback_query_id"], 0) is not None:
                raise Refused(400, "Bad Request: query is too old and response timeout expired or query ID is invalid")
            self.callbacks[p["callback_query_id"]] = p
            self.lock.notify_all()
        return True

    # what anybody with the token could try: protected messages can't be forwarded, but the bot itself may copy them
    def do_forwardMessage(self, p, files):
        if self.chat[int(p["message_id"])].get("has_protected_content"):
            raise Refused(400, "Bad Request: message can't be forwarded")
        return self.do_copyMessage(p, files)

    def do_copyMessage(self, p, _files):
        return self.put(dict(self.chat[int(p["message_id"])], message_id=next(self.numbers), chat=self.private(p["chat_id"])))

    # ------------------------------------------------------------ the phone
    def push(self, **update):
        with self.lock:
            number = next(self.update_ids)
            if self.kept is None or set(update) & set(self.kept):
                self.waiting.append({"update_id": number, **copy.deepcopy(update)})
            self.lock.notify_all()
        return number

    def say(self, text, sender=USER, reply_to=None, kind="message", **more):
        """The user (or somebody) writes to the bot. Gives back the message; more: other fields, or None for one that is to be missing."""
        message = {"message_id": next(self.numbers), "from": sender, "date": int(time.time()), "text": text,
                   "chat": {"id": sender["id"], "type": "private", "first_name": sender["first_name"]}}
        if text is None:
            del message["text"]
        elif text.startswith("/"):
            message["entities"] = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}]
        if reply_to:
            message["reply_to_message"] = copy.deepcopy(self.chat[reply_to] if isinstance(reply_to, int) else reply_to)
        message = {k: v for k, v in {**message, **more}.items() if v is not None}
        self.push(**{kind: message})
        return message

    def send_file(self, data=b"some bytes", name="notes.txt", kind="document", caption=None, size="true", path=None, more=0, **options):
        """The user sends a document or a photo. size: what the message says about it (None: nothing); more: so many bytes come behind the data."""
        number = f"file-{next(self.numbers)}"
        size = len(data) if size == "true" else size
        self.files[number] = {"data": data, "size": size, "more": more, "path": path or f"{kind}s/{number}.bin"}
        about = {"file_id": number, "file_unique_id": "u" + number, **({} if size is None else {"file_size": size})}
        if kind == "photo":                     # several sizes of the same picture, the largest last
            small = dict(about, file_id=number + "-small", width=90, height=60, file_size=5)
            self.files[number + "-small"] = {"data": b"small", "size": 5, "more": 0, "path": f"photos/{number}-small.jpg"}
            options["photo"] = [small, dict(about, width=1280, height=853)]
        else:
            options[kind] = dict(about, **({"file_name": name, "mime_type": "application/octet-stream"} if name is not None else {}))
        return self.say(None, caption=caption, **options)

    def buttons(self, message):
        """[(label, data)] of a message as the phone shows it."""
        message = self.chat[message] if isinstance(message, int) else message
        return [(b["text"], b.get("callback_data")) for row in (message.get("reply_markup") or {}).get("inline_keyboard", []) for b in row]

    def press(self, message, /, label=None, data=None, sender=USER, **more):
        """Press a button. more: other fields of the callback query. Gives back its id."""
        message = self.chat[message] if isinstance(message, int) else message
        if data is None:
            data, = [d for text, d in self.buttons(message) if label.lower() in text.lower()]
        number = f"cb{next(self.numbers)}"
        self.callbacks[number] = None
        query = {"id": number, "from": sender, "chat_instance": "1", "message": message, "data": data}
        self.push(callback_query={k: v for k, v in {**query, **more}.items() if v is not None})
        return number

    def swap(self, number, **changes):
        """Somebody with the token edits a message of the bot, behind the program's back: text=... or any other field, None takes one
        away; labels={old: new} and styles={label: style} of its buttons."""
        with self.lock:
            message = self.chat[number] = copy.deepcopy(self.chat[number])
            labels, styles = changes.pop("labels", {}), changes.pop("styles", {})
            for row in (message.get("reply_markup") or {}).get("inline_keyboard", []):
                for button in row:
                    if button["text"] in styles:
                        button["style"] = styles[button["text"]]
                    button["text"] = labels.get(button["text"], button["text"])
            message.update(changes)
            for key in [k for k, v in changes.items() if v is None]:
                del message[key]
        return message

    # ------------------------------------------------------------ what the tests look at
    def until(self, test, seconds=5, what="it"):
        """Wait until test() gives something true."""
        end = time.monotonic() + seconds
        with self.lock:
            while True:
                found = test()
                if found:
                    return found
                if time.monotonic() > end:
                    raise AssertionError(f"{what} did not come within {seconds} s; asked: {[a[0] for a in self.asked][-12:]}, texts: {self.texts()[-5:]}")
                self.lock.wait(0.02)

    def calls(self, *methods):
        with self.lock:
            return [a for a in self.asked if a[0] in methods or not methods]

    def shown(self, text=""):
        """The bot's messages in the chat that contain this, oldest first."""
        with self.lock:
            return [m for m in self.chat.values() if text.lower() in (m.get("text") or m.get("caption") or "").lower()]

    def texts(self):
        return [m.get("text") or m.get("caption") or "(picture)" for m in self.shown()]

    def looked(self, seconds=5):
        """Everything that was sent so far has been taken: the program asked again behind it."""
        with self.lock:
            last = max((u["update_id"] for u in self.waiting), default=0)
        self.until(lambda: not [u for u in self.waiting if u["update_id"] <= last], seconds, "the next poll")
