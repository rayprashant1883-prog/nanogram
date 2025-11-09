# init_db.py
from server import db, create_app
from server import User, Post, Comment, Message
app = create_app()
with app.app_context():
    db.create_all()
    print("Database tables created.")
