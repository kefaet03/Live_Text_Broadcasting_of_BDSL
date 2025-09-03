import glob
import os
import time
from collections import deque

import cv2
import mediapipe as mp
import numpy as np
import tensorflow as tf

model = tf.keras.models.load_model("mXception.h5")
predicted_letters = deque()


def prediction(c):
    image = f"palms_{c}.png"
    img = tf.keras.preprocessing.image.load_img(image, target_size=(128, 128))
    img_array = tf.keras.preprocessing.image.img_to_array(img)
    img_array = tf.expand_dims(img_array, axis=0)
    pred = model.predict(img_array)
    predicted_class = np.argmax(pred, axis=1)[0]
    predicted_letters.append(predicted_class)
    return predicted_class


cap = cv2.VideoCapture(0)
mpHands = mp.solutions.hands
hands = mpHands.Hands()
mpDraw = mp.solutions.drawing_utils

ptime = time.time()
check_interval = 1.5
last_check_time = time.time()
prev_positions = {}
capture_done = False
counter = 0


while True:
    success, img = cap.read()
    img = cv2.flip(img, 1)
    clean_img = img.copy()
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

            mpDraw.draw_landmarks(img, handlms, mpHands.HAND_CONNECTIONS)

        if time.time() - last_check_time > check_interval:
            if prev_positions:
                all_close = True
                for key, curr_pos in all_landmark_positions.items():
                    prev_pos = prev_positions.get(key)
                    if prev_pos:
                        dx = abs(curr_pos[0] - prev_pos[0])
                        dy = abs(curr_pos[1] - prev_pos[1])
                        if dx > 30 or dy > 30:
                            all_close = False
                            break

                if all_close:
                    xmin, xmax = min(x_vals), max(x_vals)
                    ymin, ymax = min(y_vals), max(y_vals)

                    xmin = max(0, xmin - 30)
                    xmax = min(w, xmax + 30)
                    ymin = max(0, ymin - 15)
                    ymax = min(h, ymax + 20)

                    cv2.rectangle(img, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)

                    roi = clean_img[ymin:ymax, xmin:xmax]
                    if roi.size > 0:
                        cv2.imwrite(f"palms_{counter}.png", roi)
                        p = prediction(counter)
                        cv2.putText(
                            img,
                            f"{p}",
                            (xmin, ymin - 10),
                            cv2.FONT_HERSHEY_PLAIN,
                            3,
                            (0, 0, 255),
                            2,
                        )
                        counter = counter + 1
                        print("Image of both palms captured.")
                        cv2.putText(
                            img,
                            "One alphabet taken",
                            (150, 100),
                            cv2.FONT_HERSHEY_SIMPLEX,
                            3,
                            (0, 255, 0),
                            3,
                        )
                        # Add delay before next detection
                        last_check_time = time.time() + 5
                        capture_done = True

            prev_positions = all_landmark_positions.copy()
            last_check_time = time.time()

    ctime = time.time()
    fps = 1 / (ctime - ptime)
    ptime = ctime
    cv2.putText(
        img, str(int(fps)), (10, 70), cv2.FONT_HERSHEY_COMPLEX, 3, (255, 0, 255), 3
    )

    cv2.imshow("image", img)
    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

cap.release()
cv2.destroyAllWindows()

print(predicted_letters)

for file in glob.glob("palms_*"):
    os.remove(file)
