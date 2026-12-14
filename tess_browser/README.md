# TESS Browser Portal (POC)

A custom, AI-native desktop browser wrapper for TESS. Built using Electron, this shell allows you to run websites like WhatsApp Web in an isolated browser window with a glassmorphic TESS Sidebar.

## How it Works

1. **Integrated Webview:** The left side is a standard Chromium-based browser tab. Since it is run inside Electron's webview, it lacks automation flags (like `navigator.webdriver`), bypassing anti-bot blocks on sites like WhatsApp Web.
2. **Dynamic TESS Sidebar:** The right side is a premium glassmorphic chat client. When you ask TESS to automate something (e.g., fill a form, click a button, type on WhatsApp), TESS communicates with the browser shell over a local WebSocket (`ws://localhost:8000/api/ws`).
3. **DOM Action Interceptor:** When the browser is connected, TESS's FastAPI server dynamically swaps its Playwright DOM controller with a `BrowserDOMController` that sends JavaScript operations directly into the active browser webview.

## Quick Start

### 1. Start the TESS Python Backend
Run the backend server if it is not already running:
```bash
python supervisor.py
```
*(or run `tess` if globally installed)*

### 2. Launch the TESS Portal Browser
Ensure dependencies are installed first:
```bash
cd tess_browser
npm install
npm start
```

## Available Actions in the POC
- **Navigate:** Type any URL in the browser address bar, or ask TESS to navigate (e.g. `open google.com`).
- **Scrape:** TESS can read and extract text from the active page in real-time.
- **Automate:** Type a prompt like "Search Google for news" or "click button" and watch TESS type and search inside the webview.
- **Terminal Log:** The bottom terminal panel in the sidebar displays real-time execution steps and logs.
