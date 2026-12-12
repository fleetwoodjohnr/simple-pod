// Lets the page recolour the window buttons when its theme changes, and install a checked update.
const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('simplePodDesktop', {
  theme: (dark) => ipcRenderer.send('theme', Boolean(dark)),
  // Installs the update the server has downloaded and checked; asks for the password.
  installUpdate: () => ipcRenderer.invoke('install-update'),
});
