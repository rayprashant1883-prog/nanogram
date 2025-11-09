# server.py
import os
import time
import uuid
from flask import Flask, request, jsonify, send_from_directory, current_app
from flask_cors import CORS
from flask_sqlalchemy import SQLAlchemy
from werkzeug.utils import secure_filename
import boto3
from botocore.exceptions import BotoCoreError, ClientError

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, "uploads")
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def create_app():
    app = Flask(__name__)
    CORS(app)
    # configure DB (SQLite file in repo root)
    app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + os.path.join(BASE_DIR, "app.db")
    app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
    app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
    # Optional S3 config via env vars
    app.config["S3_BUCKET"] = os.environ.get("S3_BUCKET")
    app.config["S3_REGION"] = os.environ.get("S3_REGION")
    app.config["AWS_ACCESS_KEY_ID"] = os.environ.get("AWS_ACCESS_KEY_ID")
    app.config["AWS_SECRET_ACCESS_KEY"] = os.environ.get("AWS_SECRET_ACCESS_KEY")
    return app

app = create_app()
db = SQLAlchemy(app)

# Models
class User(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(80), unique=True, nullable=False)
    password = db.Column(db.String(120), nullable=False)

class Post(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    author = db.Column(db.String(80), nullable=False)
    caption = db.Column(db.Text, default="")
    image_path = db.Column(db.String(300), nullable=False)  # local path or S3 URL
    created_at = db.Column(db.Float, default=time.time)
    likes = db.Column(db.Integer, default=0)

class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    post_id = db.Column(db.Integer, db.ForeignKey("post.id"), nullable=False)
    author = db.Column(db.String(80))
    text = db.Column(db.Text)
    created_at = db.Column(db.Float, default=time.time)

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    author = db.Column(db.String(80))
    text = db.Column(db.Text)
    ts = db.Column(db.Float, default=time.time)

# Helpers: S3 upload if configured
def upload_to_s3(file_path, filename):
    bucket = app.config.get("S3_BUCKET")
    region = app.config.get("S3_REGION")
    if not bucket:
        return None
    s3 = boto3.client(
        "s3",
        region_name=region,
        aws_access_key_id=app.config.get("AWS_ACCESS_KEY_ID"),
        aws_secret_access_key=app.config.get("AWS_SECRET_ACCESS_KEY"),
    )
    key = f"uploads/{filename}"
    try:
        s3.upload_file(file_path, bucket, key, ExtraArgs={"ACL": "public-read"})
        url = f"https://{bucket}.s3.{region}.amazonaws.com/{key}" if region else f"https://{bucket}.s3.amazonaws.com/{key}"
        return url
    except (BotoCoreError, ClientError) as e:
        current_app.logger.error("S3 upload failed: %s", e)
        return None

# Routes

@app.route("/health")
def health():
    return jsonify({"status": "ok", "time": time.time()})

# --- auth (simple) ---
@app.route("/login", methods=["POST"])
def login():
    data = request.get_json(force=True) or {}
    username = (data.get("username") or "").strip()
    password = (data.get("password") or "").strip()
    if not username:
        return jsonify({"status":"error", "reason":"missing username"}), 400
    user = User.query.filter_by(username=username).first()
    if user:
        if user.password == password:
            return jsonify({"status":"ok"})
        return jsonify({"status":"error", "reason":"wrong password"}), 401
    # auto-create
    user = User(username=username, password=password)
    db.session.add(user); db.session.commit()
    return jsonify({"status":"ok","message":"registered"})

# --- chat messaging endpoints ---
@app.route("/send", methods=["POST"])
def send_message():
    data = request.get_json(force=True) or {}
    username = data.get("username") or "Anonymous"
    msg = data.get("msg") or data.get("message") or ""
    if not msg:
        return jsonify({"status":"error","reason":"empty message"}), 400
    entry = Message(author=username, text=msg, ts=time.time())
    db.session.add(entry); db.session.commit()
    return jsonify({"status":"ok", "message": f"{username}: {msg}"})

@app.route("/messages", methods=["GET"])
def messages():
    limit = int(request.args.get("limit", 200))
    msgs = Message.query.order_by(Message.ts.asc()).all()[-limit:]
    out = [{"author":m.author,"text":m.text,"ts":m.ts} for m in msgs]
    return jsonify({"status":"ok","messages":out})

# --- feed endpoints ---
@app.route("/upload_post", methods=["POST"])
def upload_post():
    # multipart form: 'image' file and 'author', 'caption'
    if 'image' not in request.files:
        return jsonify({"status":"error","reason":"missing image"}), 400
    file = request.files['image']
    author = (request.form.get("author") or "Anonymous")
    caption = request.form.get("caption") or ""
    filename = secure_filename(file.filename)
    if not filename:
        filename = f"{uuid.uuid4().hex}.jpg"
    local_path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    file.save(local_path)
    # Optionally upload to S3
    s3_url = upload_to_s3(local_path, filename)
    image_url = s3_url or ("/uploads/" + filename)
    post = Post(author=author, caption=caption, image_path=image_url, created_at=time.time())
    db.session.add(post); db.session.commit()
    return jsonify({"status":"ok","post_id": post.id, "image":image_url})

@app.route("/feed", methods=["GET"])
def feed():
    limit = int(request.args.get("limit", 50))
    # sort by created_at desc
    posts = Post.query.order_by(Post.created_at.desc()).limit(limit).all()
    out = []
    for p in posts:
        out.append({
            "id": p.id,
            "author": p.author,
            "caption": p.caption,
            "image": p.image_path,
            "likes": p.likes,
            "created_at": p.created_at
        })
    return jsonify({"status":"ok","posts": out})

@app.route("/like", methods=["POST"])
def like():
    data = request.get_json(force=True) or {}
    post_id = data.get("post_id")
    if not post_id:
        return jsonify({"status":"error","reason":"missing post_id"}), 400
    post = Post.query.get(post_id)
    if not post:
        return jsonify({"status":"error","reason":"not found"}), 404
    post.likes = (post.likes or 0) + 1
    db.session.commit()
    return jsonify({"status":"ok","likes":post.likes})

@app.route("/comment", methods=["POST"])
def comment():
    data = request.get_json(force=True) or {}
    post_id = data.get("post_id")
    author = data.get("author") or "Anonymous"
    text = data.get("text") or ""
    if not post_id or not text:
        return jsonify({"status":"error","reason":"missing"}), 400
    comment = Comment(post_id=post_id, author=author, text=text, created_at=time.time())
    db.session.add(comment); db.session.commit()
    return jsonify({"status":"ok","comment_id": comment.id})

@app.route("/uploads/<path:filename>", methods=["GET"])
def uploaded_file(filename):
    # serve local uploads (when not using S3). On Render this serves while instance is up.
    return send_from_directory(app.config['UPLOAD_FOLDER'], filename)

if __name__ == "__main__":
    # ensure DB ready
    with app.app_context():
        db.create_all()
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=True)
