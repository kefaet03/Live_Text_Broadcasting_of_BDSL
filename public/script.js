// On page load, check localStorage for user_id
window.addEventListener('DOMContentLoaded', () => {
    const userId = localStorage.getItem('user_id');
    if (userId) {
        document.getElementById('app-content').style.display = 'block';
        document.getElementById('auth-modal').style.display = 'none';
        window.loggedInUserId = userId;
    } else {
        document.getElementById('app-content').style.display = 'none';
        document.getElementById('auth-modal').style.display = 'flex';
    }
});

class SignLanguageDetector {
    constructor() {
        this.video = document.getElementById('video');
        this.canvas = document.getElementById('canvas');
        this.ctx = this.canvas.getContext('2d');
        this.ws = null;
        this.sessionId = Math.random().toString(36).substring(7);
        this.isSessionActive = false;
        this.predictions = [];
        this.lastFrameTime = 0;
        this.fps = 0;
        this.classMapping = {};
        this.stream = null;
        this.lastServerResponse = 0; // Track last server response time
        
        this.loadClassMapping();
        // Don't start camera immediately - only when session starts
        this.connectWebSocket();
        this.setupEventListeners();
    }
    
    async loadClassMapping() {
        try {
            const response = await fetch('/class_mapping.json');
            this.classMapping = await response.json();
        } catch (error) {
            console.error('Failed to load class mapping:', error);
        }
    }
    
    getCharacterFromNumber(number) {
        return this.classMapping[number.toString()] || `Unknown(${number})`;
    }
    
    async initCamera() {
        try {
            this.stream = await navigator.mediaDevices.getUserMedia({
                video: { width: 640, height: 480 }
            });
            this.video.srcObject = this.stream;
            this.video.addEventListener('loadedmetadata', () => {
                this.canvas.width = this.video.videoWidth;
                this.canvas.height = this.video.videoHeight;
            });
            console.log('Camera started');
        } catch (err) {
            console.error('Error accessing camera:', err);
            this.updateStatus('Camera access denied', 'disconnected');
        }
    }
    
    stopCamera() {
        if (this.stream) {
            this.stream.getTracks().forEach(track => track.stop());
            this.stream = null;
            this.video.srcObject = null;
            console.log('Camera stopped');
        }
    }
    
    clearFPS() {
        document.getElementById('fpsDisplay').textContent = 'FPS: --';
        this.fps = 0;
        this.lastFrameTime = 0;
    }
    
    connectWebSocket() {
        const wsUrl = `ws://localhost:8000/ws/${this.sessionId}`;
        this.ws = new WebSocket(wsUrl);
        
        this.ws.onopen = () => {
            this.updateStatus('Connected to server', 'connected');
        };
        
        this.ws.onmessage = (event) => {
            const data = JSON.parse(event.data);
            this.handleServerResponse(data);
        };
        
        this.ws.onclose = () => {
            this.updateStatus('Disconnected from server', 'disconnected');
            this.clearLandmarks(); // Clear landmarks on connection close
            this.clearFPS(); // Clear FPS on connection close
        };
        
        this.ws.onerror = (error) => {
            console.error('WebSocket error:', error);
            this.updateStatus('Connection error', 'disconnected');
            this.clearLandmarks(); // Clear landmarks on error
            this.clearFPS(); // Clear FPS on error
        };
    }
    
    setupEventListeners() {
        document.getElementById('startBtn').addEventListener('click', () => {
            this.startSession();
        });
        
        document.getElementById('stopBtn').addEventListener('click', () => {
            this.stopSession();
        });
        // Login form submit event
        const authForm = document.getElementById('auth-form');
        if (authForm) {
            authForm.addEventListener('submit', async (e) => {
                e.preventDefault();
                const username = document.getElementById('username').value;
                const password = document.getElementById('password').value;
                try {
                    const res = await fetch('/login', {
                        method: 'POST',
                        headers: { 'Content-Type': 'application/json' },
                        body: JSON.stringify({ username, password })
                    });
                    const data = await res.json();
                    if (res.ok && data.user_id) {
                        localStorage.setItem('user_id', data.user_id);
                        window.loggedInUserId = data.user_id;
                        document.getElementById('app-content').style.display = 'block';
                        document.getElementById('auth-modal').style.display = 'none';
                    } else {
                        document.getElementById('auth-message').textContent = data.message || 'Login failed.';
                    }
                } catch (err) {
                    document.getElementById('auth-message').textContent = 'Login error.';
                }
            });
        }
        // Save History button event
        document.getElementById('saveHistoryBtn').addEventListener('click', async () => {
            // Get final text from span
            const finalText = document.getElementById('finalText').textContent;
            // Get user_id from localStorage
            let userId = localStorage.getItem('user_id');
            if (!userId) {
                alert('User not logged in.');
                return;
            }
            if (!finalText) {
                alert('No result to save.');
                return;
            }
            try {
                const res = await fetch('/save_history', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ result: finalText, user_id: userId })
                });
                const data = await res.json();
                if (res.ok) {
                    alert('History saved!');
                } else {
                    alert(data.message || 'Failed to save history.');
                }
            } catch (err) {
                alert('Error saving history.');
            }
        });
            // Logout button event
            document.getElementById('logoutBtn').addEventListener('click', async () => {
                try {
                    const res = await fetch('/logout', { method: 'POST' });
                    const data = await res.json();
                    // Remove user_id from localStorage
                    localStorage.removeItem('user_id');
                    window.loggedInUserId = null;
                    // Hide app content and show login modal again
                    document.getElementById('app-content').style.display = 'none';
                    const modal = document.getElementById('auth-modal');
                    modal.style.display = 'flex';
                    const message = document.getElementById('auth-message');
                    message.style.color = 'green';
                    message.textContent = data.message || 'Logged out';
                } catch (err) {
                    alert('Logout failed');
                }
            });
    }
    
    startSession() {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            // Start camera when session starts
            this.initCamera();
            this.ws.send(JSON.stringify({ type: 'start_session' }));
            this.predictions = [];
            this.updateLivePredictions();
            document.getElementById('finalResults').style.display = 'none';
        }
    }
    
    stopSession() {
        if (this.ws && this.ws.readyState === WebSocket.OPEN) {
            this.ws.send(JSON.stringify({ type: 'stop_session' }));
            // Stop camera when session stops
            this.stopCamera();
            // Clear landmarks when session stops
            this.clearLandmarks();
            // Clear FPS when session stops
            this.clearFPS();
        }
    }
    
    handleServerResponse(data) {
        // Update last response time
        this.lastServerResponse = performance.now();
        
        switch(data.type) {
            case 'session_started':
                this.isSessionActive = true;
                this.updateStatus('Session Active - Detecting...', 'detecting');
                this.updateButtons(false, true);
                this.startFrameCapture();
                break;
                
            case 'session_stopped':
                this.isSessionActive = false;
                this.updateStatus('Session stopped', 'connected');
                this.updateButtons(true, false);
                this.showFinalResults(data.final_predictions);
                this.clearLandmarks(); // Clear landmarks when session stops
                this.clearFPS(); // Clear FPS when session stops
                break;
                
            case 'detection':
                this.predictions = data.all_predictions;
                this.updateLivePredictions();
                this.showDetectionFlash();
                const character = this.getCharacterFromNumber(data.prediction);
                this.showPredictionOverlay(data.prediction, character);
                this.drawLandmarks(data.landmarks);
                // Clear landmarks after 3 seconds
                setTimeout(() => {
                    this.clearLandmarks();
                }, 3000);
                break;
                
            case 'frame_processed':
                // Draw landmarks for non-detection frames too, or clear them if no hands detected
                if (data.landmarks && data.landmarks.length > 0) {
                    this.drawLandmarks(data.landmarks);
                } else {
                    // Clear landmarks when no hands are detected
                    this.clearLandmarks();
                }
                break;
        }
    }
    
    startFrameCapture() {
        const captureFrame = () => {
            if (!this.isSessionActive) return;
            
            // Calculate FPS
            const now = performance.now();
            if (this.lastFrameTime) {
                this.fps = Math.round(1000 / (now - this.lastFrameTime));
                document.getElementById('fpsDisplay').textContent = `FPS: ${this.fps}`;
            }
            this.lastFrameTime = now;
            
            // Check if we haven't received a server response for more than 500ms
            if (this.lastServerResponse && (now - this.lastServerResponse) > 500) {
                this.clearLandmarks(); // Clear landmarks if no recent server response
            }
            
            // Capture frame
            this.ctx.drawImage(this.video, 0, 0);
            const dataURL = this.canvas.toDataURL('image/jpeg', 0.8);
            
            if (this.ws && this.ws.readyState === WebSocket.OPEN) {
                this.ws.send(JSON.stringify({
                    type: 'frame',
                    data: dataURL
                }));
            }
            
            // Continue capturing at ~10 FPS (every 100ms)
            setTimeout(captureFrame, 100);
        };
        
        captureFrame();
    }
    
    updateStatus(message, type) {
        const status = document.getElementById('status');
        status.textContent = message;
        status.className = `status ${type}`;
    }
    
    updateButtons(startEnabled, stopEnabled) {
        document.getElementById('startBtn').disabled = !startEnabled;
        document.getElementById('stopBtn').disabled = !stopEnabled;
    }
    
    updateLivePredictions() {
        const display = document.getElementById('livePredictions');
        if (this.predictions.length === 0) {
            display.textContent = "Waiting for detections...";
        } else {
            // Convert numbers to characters and display both
            const displayItems = this.predictions.map(num => {
                const char = this.getCharacterFromNumber(num);
                return char === 'space' ? '[SPACE]' : `${num}(${char})`;
            });
            display.textContent = displayItems.join(', ');
        }
    }
    
    convertBdslToBangla(inputText) {
        const banglaVowels = "অআইঈউঊঋএঐওঔ";
        const diacriticVowel = {
            "আ": "া",
            "ই": "ি",
            "ঈ": "ী",
            "উ": "ু",
            "ঊ": "ূ",
            "এ": "ে",
            "ঐ": "ৈ",
            "ও": "ো",
            "ঔ": "ৌ", 
        };

        let converted = "";
        let i = 1;

        while (i < inputText.length) {
            if (inputText[i] === " ") {
                i += 1;
            } else if (inputText[i] === "s") {
                converted += " ";
                i += 6;
            } else if (!banglaVowels.includes(inputText[i])) {
                converted += inputText[i];
                i += 1;
            } else {
                if (banglaVowels.includes(inputText[i]) && 
                    (banglaVowels.includes(inputText[i - 1]) || 
                     inputText[i - 1] === "a" || 
                     (i >= 2 && inputText[i - 2] === "e"))) {
                    converted += inputText[i];
                    i += 1;
                } else if (banglaVowels.includes(inputText[i]) && 
                          !banglaVowels.includes(inputText[i - 1])) {
                    converted += diacriticVowel[inputText[i]] || inputText[i];
                    i += 1;
                }
            }
        }
        return converted;
    }

    showFinalResults(finalPredictions) {
        const finalResults = document.getElementById('finalResults');
        const finalText = document.getElementById('finalText');
        // Convert numbers to characters for final display
        const finalChars = finalPredictions.map(num => {
            const char = this.getCharacterFromNumber(num);
            return char;
        });
        
        let finalString = 'a' + finalChars.join(' ');
        const convertedBangla = this.convertBdslToBangla(finalString);
        finalText.textContent = convertedBangla;
        finalResults.style.display = 'block';
    }
    
    showDetectionFlash() {
        const flash = document.createElement('div');
        flash.className = 'detection-flash';
        document.getElementById('videoContainer').appendChild(flash);
        setTimeout(() => flash.remove(), 500);
    }
    
    showPredictionOverlay(number, character) {
        const overlay = document.getElementById('predictionOverlay');
        const displayChar = character === 'space' ? '[SPACE]' : character;
        overlay.textContent = `Detected: ${number}(${displayChar})`;
        overlay.style.display = 'block';
        setTimeout(() => {
            overlay.style.display = 'none';
        }, 2000);
    }
    
    drawLandmarks(landmarksData) {
        if (!landmarksData || landmarksData.length === 0) return;
        
        // Create a canvas overlay for drawing landmarks
        let overlayCanvas = document.getElementById('landmarkCanvas');
        if (!overlayCanvas) {
            overlayCanvas = document.createElement('canvas');
            overlayCanvas.id = 'landmarkCanvas';
            overlayCanvas.style.position = 'absolute';
            overlayCanvas.style.top = '0';
            overlayCanvas.style.left = '0';
            overlayCanvas.style.pointerEvents = 'none';
            overlayCanvas.style.zIndex = '10';
            document.getElementById('videoContainer').appendChild(overlayCanvas);
        }
        
        overlayCanvas.width = this.video.videoWidth || 640;
        overlayCanvas.height = this.video.videoHeight || 480;
        overlayCanvas.style.width = '640px';
        overlayCanvas.style.height = '480px';
        overlayCanvas.style.transform = 'scaleX(-1)'; // Match video flip
        
        const ctx = overlayCanvas.getContext('2d');
        ctx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
        
        // Draw landmarks for each hand
        landmarksData.forEach(handLandmarks => {
            // Draw landmark points
            handLandmarks.forEach((landmark, index) => {
                // Flip x-coordinate to match the flipped video
                const x = (1 - landmark.x) * overlayCanvas.width;
                const y = landmark.y * overlayCanvas.height;
                
                ctx.beginPath();
                ctx.arc(x, y, 3, 0, 2 * Math.PI);
                ctx.fillStyle = '#00FF00';
                ctx.fill();
                
                // Highlight specific landmarks (thumb, index, middle finger tips)
                if ([4, 8, 12].includes(index)) {
                    ctx.beginPath();
                    ctx.arc(x, y, 6, 0, 2 * Math.PI);
                    ctx.strokeStyle = '#FF0000';
                    ctx.lineWidth = 2;
                    ctx.stroke();
                }
            });
            
            // Draw hand connections (simplified version)
            const connections = [
                [0, 1], [1, 2], [2, 3], [3, 4], // Thumb
                [0, 5], [5, 6], [6, 7], [7, 8], // Index
                [0, 9], [9, 10], [10, 11], [11, 12], // Middle
                [0, 13], [13, 14], [14, 15], [15, 16], // Ring
                [0, 17], [17, 18], [18, 19], [19, 20], // Pinky
                [5, 9], [9, 13], [13, 17] // Palm connections
            ];
            
            ctx.strokeStyle = '#00FFFF';
            ctx.lineWidth = 1;
            connections.forEach(([start, end]) => {
                if (handLandmarks[start] && handLandmarks[end]) {
                    // Flip x-coordinates for connections too
                    const startX = (1 - handLandmarks[start].x) * overlayCanvas.width;
                    const startY = handLandmarks[start].y * overlayCanvas.height;
                    const endX = (1 - handLandmarks[end].x) * overlayCanvas.width;
                    const endY = handLandmarks[end].y * overlayCanvas.height;
                    
                    ctx.beginPath();
                    ctx.moveTo(startX, startY);
                    ctx.lineTo(endX, endY);
                    ctx.stroke();
                }
            });
        });
    }
    
    clearLandmarks() {
        const overlayCanvas = document.getElementById('landmarkCanvas');
        if (overlayCanvas) {
            const ctx = overlayCanvas.getContext('2d');
            ctx.clearRect(0, 0, overlayCanvas.width, overlayCanvas.height);
        }
    }
}

// Initialize the app
window.addEventListener('load', () => {
    new SignLanguageDetector();
});
