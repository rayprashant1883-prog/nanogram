# src/nanogram/server_cloud.py
import requests
import traceback

# put your render url here, e.g. "https://chattapp-b139.onrender.com"
SERVER_URL = "https://chattapp-b139.onrender.com"
TIMEOUT = 10

def login(username, password):
    try:
        r = requests.post(f"{SERVER_URL}/login", json={"username":username,"password":password}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"status":"error","reason": str(e), "trace": traceback.format_exc()}

def send_message(username, msg):
    try:
        r = requests.post(f"{SERVER_URL}/send", json={"username":username,"msg":msg}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception as e:
        return {"status":"error","reason": str(e), "trace": traceback.format_exc()}

def get_messages(limit=200):
    try:
        r = requests.get(f"{SERVER_URL}/messages", params={"limit":limit}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json().get("messages", [])
    except Exception:
        return []

# FEED API
def upload_post(author, caption, image_file_path):
    # image_file_path = local file path on client
    try:
        with open(image_file_path, "rb") as fh:
            files = {"image": (image_file_path.split("/")[-1], fh, "image/jpeg")}
            data = {"author": author, "caption": caption}
            r = requests.post(f"{SERVER_URL}/upload_post", files=files, data=data, timeout=30)
            r.raise_for_status()
            return r.json()
    except Exception as e:
        return {"status":"error","reason": str(e)}

def get_feed(limit=50):
    try:
        r = requests.get(f"{SERVER_URL}/feed", params={"limit":limit}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json().get("posts", [])
    except Exception:
        return []

def like_post(post_id):
    try:
        r = requests.post(f"{SERVER_URL}/like", json={"post_id":post_id}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception:
        return {"status":"error"}

def comment_post(post_id, author, text):
    try:
        r = requests.post(f"{SERVER_URL}/comment", json={"post_id":post_id, "author":author, "text":text}, timeout=TIMEOUT)
        r.raise_for_status()
        return r.json()
    except Exception:
        return {"status":"error"}
