# src/nanogram/app.py
import toga
from toga.style import Pack
from toga.style.pack import COLUMN, ROW
import threading, os, tempfile, requests
from . import server_cloud
import time

class PostView(toga.Box):
    def __init__(self, post, app):
        super().__init__(style=Pack(direction=COLUMN, padding=6, border_width=1))
        self.post = post
        self.app = app
        # author + time
        header = toga.Box(style=Pack(direction=ROW))
        header.add(toga.Label(post.get("author",""), style=Pack(font_weight="bold", padding_right=8)))
        header.add(toga.Label(time.strftime("%Y-%m-%d %H:%M", time.localtime(post.get("created_at", time.time())))))
        self.add(header)
        # image (download to temp)
        img_path = self._download_image(post.get("image"))
        if img_path:
            try:
                self.image_widget = toga.ImageView(source=img_path, style=Pack(height=300))
                self.add(self.image_widget)
            except Exception:
                self.add(toga.Label("[Image]"))
        else:
            self.add(toga.Label("[Image not available]"))
        # caption
        self.add(toga.Label(post.get("caption","")))
        # actions
        actions = toga.Box(style=Pack(direction=ROW, padding_top=6))
        like_btn = toga.Button(f"❤ {post.get('likes',0)}", on_press=self.on_like, style=Pack(width=80))
        comment_btn = toga.Button("Comment", on_press=self.on_comment, style=Pack(width=90, padding_left=6))
        actions.add(like_btn)
        actions.add(comment_btn)
        self.add(actions)

    def _download_image(self, url):
        if not url:
            return None
        # If it's a local-relative path like '/uploads/xxx', construct full URL (server_cloud)
        if url.startswith("/"):
            url = server_cloud.SERVER_URL.rstrip("/") + url
        try:
            r = requests.get(url, stream=True, timeout=10)
            if r.status_code == 200:
                fd, path = tempfile.mkstemp(suffix=".jpg")
                with os.fdopen(fd, "wb") as fh:
                    for chunk in r.iter_content(4096):
                        fh.write(chunk)
                return path
        except Exception:
            return None

    def on_like(self, widget):
        threading.Thread(target=self._like_bg, daemon=True).start()

    def _like_bg(self):
        resp = server_cloud.like_post(self.post.get("id"))
        # refresh feed (simple approach)
        self.app.call_later(self.app.load_feed)

    def on_comment(self, widget):
        # open dialog to get comment text
        def on_submit(dialog):
            text = dialog.value.strip()
            if text:
                threading.Thread(target=self._comment_bg, args=(text,), daemon=True).start()
        dlg = toga.TextInputDialog(title="Add comment", message="Write a comment:")
        if dlg.value is not None:
            text = dlg.value.strip()
            if text:
                threading.Thread(target=self._comment_bg, args=(text,), daemon=True).start()

    def _comment_bg(self, text):
        server_cloud.comment_post(self.post.get("id"), self.app.username or "User", text)
        # refresh
        self.app.call_later(self.app.load_feed)

class NanoGramApp(toga.App):
    def startup(self):
        self.username = ""
        self.password = ""
        self.main_box = toga.Box(style=Pack(direction=COLUMN, padding=6, flex=1))
        # top bar
        top = toga.Box(style=Pack(direction=ROW))
        self.user_input = toga.TextInput(placeholder="username", style=Pack(width=140))
        login_btn = toga.Button("Login", on_press=self.login, style=Pack(width=80))
        upload_btn = toga.Button("Upload", on_press=self.on_upload, style=Pack(width=80))
        refresh_btn = toga.Button("Refresh", on_press=lambda w: self.load_feed(), style=Pack(width=80))
        top.add(self.user_input); top.add(login_btn); top.add(upload_btn); top.add(refresh_btn)
        self.main_box.add(top)
        # feed area
        self.feed_container = toga.Box(style=Pack(direction=COLUMN))
        self.scroll = toga.ScrollContainer(horizontal=False, content=self.feed_container, style=Pack(flex=1))
        self.main_box.add(self.scroll)
        # chat quick button (open chat window)
        chat_btn = toga.Button("Chat", on_press=self.open_chat, style=Pack(width=80, padding_top=6))
        self.main_box.add(chat_btn)
        # status
        self.status = toga.Label("", style=Pack(padding_top=6))
        self.main_box.add(self.status)
        self.main_window = toga.MainWindow(self.name)
        self.main_window.content = self.main_box
        self.main_window.show()
        # load feed
        self.load_feed()

    def login(self, widget):
        self.username = (self.user_input.value or "").strip() or "User"
        self._set_status(f"Logged as {self.username}")

    def _set_status(self, text):
        self.status.text = text

    def load_feed(self):
        self._set_status("Loading feed...")
        def bg():
            posts = server_cloud.get_feed(limit=50)
            def ui():
                self.feed_container.children.clear()
                if not posts:
                    self.feed_container.add(toga.Label("(no posts)"))
                for p in posts:
                    self.feed_container.add(PostView(p, self))
                self._set_status("Feed loaded")
            self.call_later(ui)
        threading.Thread(target=bg, daemon=True).start()

    def on_upload(self, widget):
        # On desktop: open file picker
        def on_file(result):
            if not result:
                return
            path = result
            caption = toga.SelectionDialog(title="Caption", items=[], message="Enter caption not supported; will use prompt")
            # quick caption input using a dialog (Toga doesn't have built-in simple prompt; use TextInputDialog pattern)
            caption_dlg = toga.TextInputDialog(title="Caption", message="Caption (optional):")
            # run caption dialog
            if caption_dlg.value is None:
                caption_text = ""
            else:
                caption_text = caption_dlg.value
            self._set_status("Uploading...")
            threading.Thread(target=self._upload_bg, args=(path, caption_text), daemon=True).start()

        # Toga file picker: on desktop, use show_file_save dialog? We'll open a file chooser using native dialog
        try:
            path = self.main_window.show_open_file_dialog(title="Choose image to upload")
        except Exception:
            path = None
        if path:
            # depending on platform this may return list or str
            if isinstance(path, (list,tuple)):
                path = path[0]
            # Now ask for caption
            caption_dlg = toga.TextInputDialog(title="Caption", message="Caption (optional):")
            if caption_dlg.value is None:
                cap = ""
            else:
                cap = caption_dlg.value
            threading.Thread(target=self._upload_bg, args=(path, cap), daemon=True).start()

    def _upload_bg(self, path, caption):
        resp = server_cloud.upload_post(self.username or "User", caption or "", path)
        if resp.get("status") == "ok":
            self._set_status("Uploaded")
            self.call_later(self.load_feed)
        else:
            self._set_status("Upload failed: " + str(resp.get("reason")))

    def open_chat(self, widget):
        # opens a simple chat window using prior chat UI approach
        chat_window = toga.Window(title="Chat")
        box = toga.Box(style=Pack(direction=COLUMN, padding=6, flex=1))
        self.chat_messages = toga.Box(style=Pack(direction=COLUMN))
        scroll = toga.ScrollContainer(horizontal=False, content=self.chat_messages, style=Pack(flex=1))
        box.add(scroll)
        row = toga.Box(style=Pack(direction=ROW, padding_top=6))
        self.chat_input = toga.TextInput(placeholder="Message...", style=Pack(flex=1))
        send = toga.Button("Send", on_press=self.chat_send)
        row.add(self.chat_input); row.add(send)
        box.add(row)
        chat_window.content = box
        self.main_window.app.windows.add(chat_window)
        chat_window.show()
        # load chat messages
        threading.Thread(target=self.load_chat_bg, daemon=True).start()

    def load_chat_bg(self):
        msgs = server_cloud.get_messages(limit=200)
        def ui():
            self.chat_messages.children.clear()
            for m in msgs:
                author = m.get("author","")
                text = m.get("text","")
                self.chat_messages.add(toga.Label(f"{author}: {text}", style=Pack(padding=(4,2))))
        self.call_later(ui)

    def chat_send(self, widget):
        text = (self.chat_input.value or "").strip()
        if not text:
            return
        self.chat_input.value = ""
        threading.Thread(target=self._chat_send_bg, args=(text,), daemon=True).start()

    def _chat_send_bg(self, text):
        server_cloud.send_message(self.username or "User", text)
        self.call_later(self.load_chat_bg)

def main():
    return NanoGramApp("NanoGram", "com.example.nanogram")
