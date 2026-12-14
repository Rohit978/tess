// TESS Browser Portal Renderer Process

const webview = document.getElementById('browser-view');
const addressInput = document.getElementById('address-input');
const backBtn = document.getElementById('back-btn');
const forwardBtn = document.getElementById('forward-btn');
const reloadBtn = document.getElementById('reload-btn');
const connectionStatus = document.getElementById('connection-status');
const statusText = connectionStatus.querySelector('.status-text');
const chatInput = document.getElementById('chat-input');
const sendBtn = document.getElementById('send-btn');
const chatMessages = document.getElementById('chat-messages');
const terminalOutput = document.getElementById('terminal-output');
const clearTermBtn = document.getElementById('clear-term-btn');
const currentPersona = document.getElementById('current-persona');

let socket = null;
let reconnectTimer = null;

// --- Browser Navigation ---
function navigateTo(url) {
  let targetUrl = url.trim();
  if (!targetUrl) return;

  if (!/^https?:\/\//i.test(targetUrl)) {
    targetUrl = 'https://' + targetUrl;
  }
  addressInput.value = targetUrl;
  webview.src = targetUrl;
  logTerminal(`Navigating to: ${targetUrl}`, 'info');
}

addressInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter') {
    navigateTo(addressInput.value);
    addressInput.blur();
  }
});

backBtn.addEventListener('click', () => {
  if (webview.canGoBack()) {
    webview.goBack();
  }
});

forwardBtn.addEventListener('click', () => {
  if (webview.canGoForward()) {
    webview.goForward();
  }
});

reloadBtn.addEventListener('click', () => {
  webview.reload();
  logTerminal('Reloading page...', 'info');
});

// Update Address Bar on Navigation
webview.addEventListener('did-navigate', (event) => {
  addressInput.value = event.url;
});

webview.addEventListener('did-navigate-in-page', (event) => {
  addressInput.value = event.url;
});

webview.addEventListener('did-start-loading', () => {
  reloadBtn.classList.add('spinning');
});

webview.addEventListener('did-stop-loading', () => {
  reloadBtn.classList.remove('spinning');
});

webview.addEventListener('dom-ready', () => {
  logTerminal(`Page loaded: ${webview.getURL()}`, 'success');
});

// --- Terminal Logs ---
function logTerminal(message, type = 'normal') {
  const line = document.createElement('div');
  line.className = `terminal-line ${type}`;
  const timestamp = new Date().toLocaleTimeString();
  line.textContent = `[${timestamp}] ${message}`;
  terminalOutput.appendChild(line);
  terminalOutput.scrollTop = terminalOutput.scrollHeight;
}

clearTermBtn.addEventListener('click', () => {
  terminalOutput.innerHTML = '';
});

// --- Chat Messages UI ---
function appendMessage(sender, text) {
  const msgDiv = document.createElement('div');
  msgDiv.className = `message ${sender}`;
  
  const contentDiv = document.createElement('div');
  contentDiv.className = 'message-content';
  contentDiv.textContent = text;
  
  const metaDiv = document.createElement('div');
  metaDiv.className = 'message-meta';
  metaDiv.textContent = sender === 'user' ? 'You' : 'TESS';
  
  msgDiv.appendChild(contentDiv);
  msgDiv.appendChild(metaDiv);
  chatMessages.appendChild(msgDiv);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}

// --- WebSocket Connection to TESS FastAPI Backend ---
function connectWebSocket() {
  logTerminal('Connecting to TESS API WebSocket...', 'info');
  connectionStatus.className = 'status-badge connecting';
  statusText.textContent = 'Connecting...';

  socket = new WebSocket('ws://localhost:8000/api/ws');

  socket.onopen = () => {
    logTerminal('Connected to TESS API successfully.', 'success');
    connectionStatus.className = 'status-badge connected';
    statusText.textContent = 'TESS API Active';
    if (reconnectTimer) {
      clearInterval(reconnectTimer);
      reconnectTimer = null;
    }
  };

  socket.onmessage = async (event) => {
    try {
      const data = JSON.parse(event.data);
      logTerminal(`Received command: ${data.action}`, 'system');
      const reqId = data.req_id;
      
      if (data.action === 'execute_js') {
        const jsCode = data.code;
        logTerminal(`Running script on page...`, 'info');
        
        try {
          // Execute script inside the webview
          const result = await webview.executeJavaScript(jsCode);
          logTerminal(`Execution success. Result: ${JSON.stringify(result)}`, 'success');
          
          // Send result back to TESS Python server
          socket.send(JSON.stringify({
            status: 'success',
            action: 'execute_js_result',
            req_id: reqId,
            result: result
          }));
        } catch (jsError) {
          logTerminal(`Script failed: ${jsError.message}`, 'error');
          socket.send(JSON.stringify({
            status: 'error',
            action: 'execute_js_result',
            req_id: reqId,
            error: jsError.message
          }));
        }
      } else if (data.action === 'scrape_page') {
        try {
          const htmlContent = await webview.executeJavaScript('document.body.innerText');
          logTerminal('Extracted page contents.', 'success');
          socket.send(JSON.stringify({
            status: 'success',
            action: 'scrape_result',
            req_id: reqId,
            content: htmlContent
          }));
        } catch (err) {
          socket.send(JSON.stringify({
            status: 'error',
            action: 'scrape_result',
            req_id: reqId,
            error: err.message
          }));
        }
      } else if (data.action === 'navigate') {
        navigateTo(data.url);
        socket.send(JSON.stringify({
          status: 'success',
          action: 'navigate_result',
          req_id: reqId,
          url: data.url
        }));
      }
    } catch (err) {
      logTerminal(`Error handling WebSocket message: ${err.message}`, 'error');
    }
  };

  socket.onclose = () => {
    logTerminal('Disconnected from TESS API.', 'error');
    connectionStatus.className = 'status-badge disconnected';
    statusText.textContent = 'TESS Offline';
    
    // Set up reconnect loop
    if (!reconnectTimer) {
      reconnectTimer = setInterval(connectWebSocket, 4000);
    }
  };

  socket.onerror = (error) => {
    logTerminal(`WebSocket Error: ${error.message || 'Connection failed'}`, 'error');
  };
}

// --- Send User Command via HTTP / WebSocket ---
async function sendCommand() {
  const text = chatInput.value.trim();
  if (!text) return;

  appendMessage('user', text);
  chatInput.value = '';
  logTerminal(`Sending prompt to backend: "${text}"`, 'info');

  try {
    const response = await fetch('http://localhost:8000/api/chat', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        message: text,
        user_id: 'browser_user'
      })
    });
    
    const data = await response.json();
    if (data.status === 'success') {
      appendMessage('agent', data.response);
      logTerminal(`TESS replied. Action: ${data.action_log}`, 'success');
    } else {
      appendMessage('system', `Error: ${data.response}`);
      logTerminal(`TESS execution error: ${data.response}`, 'error');
    }
  } catch (error) {
    appendMessage('system', 'Cannot communicate with TESS backend. Make sure TESS is running.');
    logTerminal(`HTTP Error: ${error.message}`, 'error');
  }
}

sendBtn.addEventListener('click', sendCommand);

chatInput.addEventListener('keydown', (e) => {
  if (e.key === 'Enter' && !e.shiftKey) {
    e.preventDefault();
    sendCommand();
  }
});

// Initialize WebSocket connection on boot
window.addEventListener('DOMContentLoaded', () => {
  connectWebSocket();
});
