import base64
import io
import json
import os
import time
from collections import deque
from typing import Dict

import cv2
import mediapipe as mp
import numpy as np
import tensorflow as tf
from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Request, Depends, status
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi import APIRouter
from PIL import Image
from models import Base, User, History


SQLALCHEMY_DATABASE_URL = 'postgresql://postgres:2103011@localhost/signlanguage'

# SQLAlchemy setup
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session
from models import Base, User, History

engine = create_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


app = FastAPI()
router = APIRouter()

# Serve history.html for history button
from fastapi.responses import FileResponse
@app.get("/history_page")
def get_history_page():
    return FileResponse("public/history.html")

# Example route: Get all history records

from fastapi import Depends, HTTPException
from sqlalchemy.orm import Session
from pydantic import BaseModel
class UserCreate(BaseModel):
    username: str
    password: str

@app.post("/register")
def register_user(user: UserCreate, db: Session = Depends(get_db)):
    # Check if user already exists
    existing_user = db.query(User).filter(User.username == user.username).first()
    if existing_user:
        raise HTTPException(status_code=400, detail="Username already registered")
    new_user = User(username=user.username)
    new_user.set_password(user.password)
    db.add(new_user)
    db.commit()
    db.refresh(new_user)
    return {"id": new_user.id, "username": new_user.username}

# @app.get("/history")
# def get_all_history(db: Session = Depends(get_db)):
#     histories = db.query(History).all()
#     return [
#         {
#             "id": h.id,
#             "result": h.result,
#             "timestamp": h.timestamp,
#             "user_id": h.user_id
#         }
#         for h in histories
#     ]


SQLALCHEMY_DATABASE_URL = 'postgresql://postgres:2103011@localhost/signlanguage'

# SQLAlchemy setup
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker, Session

engine = create_engine(SQLALCHEMY_DATABASE_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

# Create tables if not exist
Base.metadata.create_all(bind=engine)

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
# Load the model once at startup
print("Loading model...")
model = tf.keras.models.load_model("mXception.h5")
print("Model loaded successfully!")

#NOTE: Uncomment below for actual model loading
#MediaPipe setup
mpHands = mp.solutions.hands
hands = mpHands.Hands()
mpDraw = mp.solutions.drawing_utils



class SignLanguageSession:
    def __init__(self):
        self.predicted_letters = deque()
        self.check_interval = 1.5
        self.last_check_time = time.time()
        self.prev_positions = {}
        self.counter = 0
        self.is_active = False

    def reset(self):
        self.predicted_letters.clear()
        self.last_check_time = time.time()
        self.prev_positions = {}
        self.counter = 0
        self.is_active = True

    def stop(self):
        self.is_active = False
        # Return final results as list of integers
        return [int(x) for x in self.predicted_letters]


# Store sessions per connection
sessions: Dict[str, SignLanguageSession] = {}


def prediction(roi_image, counter):
    # Create temp directory if it doesn't exist
    os.makedirs("temp", exist_ok=True)

    # Save temporarily to match original preprocessing
    temp_file = f"temp/palms_{counter}.png"
    cv2.imwrite(temp_file, roi_image)

    # Use the exact same preprocessing as original
    img = tf.keras.preprocessing.image.load_img(temp_file, target_size=(128, 128))
    img_array = tf.keras.preprocessing.image.img_to_array(img)
    img_array = tf.expand_dims(img_array, axis=0)
    pred = model.predict(img_array)
    predicted_class = np.argmax(pred, axis=1)[0]

    # Clean up immediately
    os.remove(temp_file)
    return int(predicted_class)  # Return as regular int, not np.int64


def process_frame(session: SignLanguageSession, frame_data: str):
    if not session.is_active:
        return None

    try:
        # Decode base64 image
        image_data = base64.b64decode(frame_data.split(",")[1])
        image = Image.open(io.BytesIO(image_data))
        img = cv2.cvtColor(np.array(image), cv2.COLOR_RGB2BGR)

        # Flip image (same as check.py)
        img = cv2.flip(img, 1)
        clean_img = img.copy()

        # Convert to RGB for MediaPipe
        imgRGB = cv2.cvtColor(img, cv2.COLOR_BGR2RGB)
        results = hands.process(imgRGB)

        all_landmark_positions = {}
        x_vals = []
        y_vals = []

        if results.multi_hand_landmarks:
            for hand_idx, handlms in enumerate(results.multi_hand_landmarks):
                h, w, c = img.shape
                for id, lm in enumerate(handlms.landmark):
                    cx, cy = int(lm.x * w), int(lm.y * h)
                    if id in [4, 8, 12]:
                        all_landmark_positions[(hand_idx, id)] = (cx, cy)
                    x_vals.append(cx)
                    y_vals.append(cy)

            # Check for hand stability
            if time.time() - session.last_check_time > session.check_interval:
                if session.prev_positions:
                    all_close = True
                    for key, curr_pos in all_landmark_positions.items():
                        prev_pos = session.prev_positions.get(key)
                        if prev_pos:
                            dx = abs(curr_pos[0] - prev_pos[0])
                            dy = abs(curr_pos[1] - prev_pos[1])
                            if dx > 30 or dy > 30:
                                all_close = False
                                break

                    if all_close and x_vals and y_vals:
                        # Extract ROI
                        xmin, xmax = min(x_vals), max(x_vals)
                        ymin, ymax = min(y_vals), max(y_vals)

                        xmin = max(0, xmin - 30)
                        xmax = min(w, xmax + 30)
                        ymin = max(0, ymin - 15)
                        ymax = min(h, ymax + 20)

                        roi = clean_img[ymin:ymax, xmin:xmax]
                        if roi.size > 0:
                            p = prediction(roi, session.counter)
                            session.predicted_letters.append(p)
                            session.counter += 1

                            print(f"🔥 DETECTED: {p}")

                            # Add delay before next detection
                            session.last_check_time = time.time() + 5

                            # Prepare landmark data for frontend
                            landmarks_data = []
                            if results.multi_hand_landmarks:
                                for handlms in results.multi_hand_landmarks:
                                    hand_landmarks = []
                                    for lm in handlms.landmark:
                                        hand_landmarks.append(
                                            {"x": lm.x, "y": lm.y, "z": lm.z}
                                        )
                                    landmarks_data.append(hand_landmarks)

                            return {
                                "type": "detection",
                                "prediction": p,
                                "message": "One alphabet taken",
                                "landmarks": landmarks_data,
                                "all_predictions": [
                                    int(x) for x in session.predicted_letters
                                ],
                            }

                session.prev_positions = all_landmark_positions.copy()
                session.last_check_time = time.time()

        # Prepare landmark data for frontend (same format as MediaPipe)
        landmarks_data = []
        if results.multi_hand_landmarks:
            for handlms in results.multi_hand_landmarks:
                hand_landmarks = []
                for lm in handlms.landmark:
                    hand_landmarks.append({"x": lm.x, "y": lm.y, "z": lm.z})
                landmarks_data.append(hand_landmarks)

        return {
            "type": "frame_processed",
            "status": "no_detection",
            "landmarks": landmarks_data,
        }

    except Exception as e:
        print(f"Error processing frame: {e}")
        return {"type": "error", "message": str(e)}


@app.websocket("/ws/{session_id}")
async def websocket_endpoint(websocket: WebSocket, session_id: str):
    await websocket.accept()

    # Create new session
    sessions[session_id] = SignLanguageSession()


    # Import Session and History for DB access
    from sqlalchemy.orm import Session as OrmSession
    from models import History

    # Try to get user_id from message (if sent from frontend)
    user_id = None

    try:
        while True:
            data = await websocket.receive_text()
            message = json.loads(data)

            if "user_id" in message:
                user_id = message["user_id"]

            if message["type"] == "start_session":
                sessions[session_id].reset()
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "session_started",
                            "message": "Session started successfully",
                        }
                    )
                )
                print(f"Session {session_id} started")

            elif message["type"] == "stop_session":
                final_predictions = sessions[session_id].stop()
                # Store history in DB
                if user_id is not None:
                    db = SessionLocal()
                    try:
                        history = History(result=json.dumps(final_predictions), user_id=user_id)
                        db.add(history)
                        db.commit()
                        db.refresh(history)
                        print(f"History saved for user {user_id}: {final_predictions}")
                    except Exception as e:
                        print(f"Error saving history: {e}")
                    finally:
                        db.close()
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "session_stopped",
                            "final_predictions": final_predictions,
                            "message": f"Session stopped. Final predictions: {final_predictions}",
                        }
                    )
                )
                print(f"Session {session_id} stopped. Final: {final_predictions}")

            elif message["type"] == "frame":
                if sessions[session_id].is_active:
                    result = process_frame(sessions[session_id], message["data"])
                    if result:
                        await websocket.send_text(json.dumps(result))

    except WebSocketDisconnect:
        print(f"Session {session_id} disconnected")
        if session_id in sessions:
            del sessions[session_id]


@app.get("/")
async def get_flask():
    print("Flask root accessed")
    return HTMLResponse(
        content=open("public/index.html", "r", encoding="utf-8").read(),
        media_type="text/html",
    )


@app.get("/styles.css")
async def get_styles():
    with open("public/styles.css", "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(content=content, media_type="text/css")


@app.get("/script.js")
async def get_script():
    with open("public/script.js", "r", encoding="utf-8") as f:
        content = f.read()
    return HTMLResponse(content=content, media_type="application/javascript")


@app.get("/class_mapping.json")
async def get_class_mapping():
    with open("class_mapping.json", "r", encoding="utf-8") as f:
        return json.load(f)


# FastAPI routes
@app.post("/register")
async def register(request: Request):
    data = await request.json()
    # TODO: Replace with FastAPI DB logic
    # Example: Check if user exists, create user, etc.
    return JSONResponse(content={'message': 'Registered successfully'})


from fastapi import HTTPException, Depends
from sqlalchemy.orm import Session
from pydantic import BaseModel

class UserLogin(BaseModel):
    username: str
    password: str

@app.post("/login")
def login(user: UserLogin, db: Session = Depends(get_db)):
    db_user = db.query(User).filter(User.username == user.username).first()
    if not db_user or not db_user.check_password(user.password):
        raise HTTPException(status_code=401, detail="Invalid username or password")
    return {"message": "Login successful", "user_id": db_user.id, "username": db_user.username}

@app.post("/logout")
async def logout(request: Request):
    # TODO: Replace with FastAPI session logic
    return JSONResponse(content={'message': 'Logged out'})

@app.post("/save_history")
async def save_history(request: Request):
    data = await request.json()
    result = data.get('result')
    user_id = data.get('user_id')
    if not result or not user_id:
        return JSONResponse(content={'message': 'Missing result or user_id'}, status_code=400)
    from sqlalchemy.orm import Session
    db = next(get_db())
    history = History(result=result, user_id=user_id)
    db.add(history)
    db.commit()
    db.refresh(history)
    return JSONResponse(content={'message': 'History saved', 'history_id': history.id})


from fastapi import Query

@app.get("/history")
def get_history(user_id: int = Query(...), db: Session = Depends(get_db)):
    histories = db.query(History).filter(History.user_id == user_id).order_by(History.timestamp.desc()).all()
    return [
        {
            "id": h.id,
            "result": h.result,
            "timestamp": h.timestamp.isoformat() if h.timestamp else None,
            "user_id": h.user_id
        }
        for h in histories
    ]


# Flask routes
# flask_app.secret_key = 'your_secret_key'  # Change this!
# flask_app.config['SQLALCHEMY_DATABASE_URI'] = 'postgresql://postgres:2103011@localhost/signlanguage'
# flask_app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
# db.init_app(flask_app)

# Registration endpoint
# @flask_app.route('/register', methods=['POST'])
# def register():
#     data = request.json
#     if User.query.filter_by(username=data['username']).first():
#         return jsonify({'message': 'Username already exists'}), 400
#     user = User(username=data['username'])
#     user.set_password(data['password'])
#     db.session.add(user)
#     db.session.commit()
#     return jsonify({'message': 'Registered successfully'})


# Login endpoint
# @flask_app.route('/login', methods=['POST'])
# def login():
#     data = request.json
#     user = User.query.filter_by(username=data['username']).first()
#     if user and user.check_password(data['password']):
#         session['user_id'] = user.id
#         return jsonify({'message': 'Login successful'})
#     return jsonify({'message': 'Invalid credentials'}), 401

# Logout endpoint
# @flask_app.route('/logout', methods=['POST'])
# def logout():
#     session.pop('user_id', None)
#     return jsonify({'message': 'Logged out'})

# Save history after prediction
# @flask_app.route('/save_history', methods=['POST'])
# def save_history():
#     if 'user_id' not in session:
#         return jsonify({'message': 'Unauthorized'}), 401
#     data = request.json
#     history = History(result=data['result'], user_id=session['user_id'])
#     db.session.add(history)
#     db.session.commit()
#     return jsonify({'message': 'History saved'})

# Get user history
# @flask_app.route('/history', methods=['GET'])
# def get_history():
#     if 'user_id' not in session:
#         return jsonify({'message': 'Unauthorized'}), 401
#     histories = History.query.filter_by(user_id=session['user_id']).order_by(History.timestamp.desc()).all()
#     return jsonify([{'result': h.result, 'timestamp': h.timestamp} for h in histories])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8000)
#   flask_app.run(host="0.0.0.0", port=5000)
