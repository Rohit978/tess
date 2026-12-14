const { contextBridge, ipcRenderer } = require('electron');

// Expose safe, selected Electron APIs to the frontend renderer process
contextBridge.exposeInMainWorld('electronAPI', {
  sendNotification: (title, body) => ipcRenderer.send('notify', { title, body }),
  platform: process.platform,
  env: process.env.NODE_ENV
});
