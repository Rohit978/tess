const { app, BrowserWindow, session } = require('electron');
const path = require('path');

// Disable hardware acceleration and sandbox to prevent GPU crashes in sandboxed environments
app.disableHardwareAcceleration();
app.commandLine.appendSwitch('disable-gpu');
app.commandLine.appendSwitch('no-sandbox');

function createWindow() {
  // Set security policies for session headers
  session.defaultSession.webRequest.onBeforeSendHeaders((details, callback) => {
    // We can inject custom headers or bypass automation flags here if needed
    details.requestHeaders['User-Agent'] = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36';
    callback({ cancel: false, requestHeaders: details.requestHeaders });
  });

  const mainWindow = new BrowserWindow({
    width: 1400,
    height: 900,
    webPreferences: {
      nodeIntegration: false,
      contextIsolation: true,
      webviewTag: true, // Crucial: Enable <webview> tag
      preload: path.join(__dirname, 'preload.js')
    },
    title: "TESS Browser Portal",
    autoHideMenuBar: true,
    backgroundColor: '#0f1115'
  });

  mainWindow.loadFile('index.html');

  // Open DevTools if running in debug mode
  if (process.env.DEBUG === 'true') {
    mainWindow.webContents.openDevTools();
  }
}

app.whenReady().then(() => {
  createWindow();

  app.on('activate', function () {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', function () {
  if (process.platform !== 'darwin') app.quit();
});
