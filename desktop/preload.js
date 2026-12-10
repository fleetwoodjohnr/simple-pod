// Lets the page recolour the window buttons when its theme changes. Nothing else crosses over.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('simplePodDesktop', {
  theme: (dark) => ipcRenderer.send('theme', Boolean(dark)),
});
