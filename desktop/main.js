// Simple Pod's desktop window. The simple-pod launcher starts the Python server first; this window
// shows its page, the way Simple Cell and Simple Docs look: the page's own title bar is the window's.
const { app, BrowserWindow, Menu, ipcMain, nativeTheme, session, shell } = require('electron');
const path = require('node:path');

const URL = `http://localhost:${process.env.PORT || 8080}`;
const ours = (url) => url === URL || url.startsWith(`${URL}/`);
const colors = (dark) => ({
  background: dark ? '#121214' : '#f7f7f8',
  overlay: { color: '#00000000', symbolColor: dark ? '#d4d4d8' : '#3f3f46', height: 44 },
});

let win;
if (!app.requestSingleInstanceLock()) {
  app.quit(); // Simple Pod is already open: the other window comes to the front instead
  return;
}
app.on('second-instance', () => {
  if (win?.isMinimized()) win.restore();
  win?.focus();
});

app.whenReady().then(() => {
  Menu.setApplicationMenu(null);
  session.defaultSession.setPermissionRequestHandler((_wc, _permission, done) => done(false));
  const c = colors(nativeTheme.shouldUseDarkColors);
  win = new BrowserWindow({
    width: 1280,
    height: 820,
    minWidth: 880,
    minHeight: 560,
    show: false,
    title: 'Simple Pod',
    icon: path.join(__dirname, 'icon.png'),
    backgroundColor: c.background,
    titleBarStyle: 'hidden',
    titleBarOverlay: c.overlay,
    webPreferences: { preload: path.join(__dirname, 'preload.js'), sandbox: true, contextIsolation: true, spellcheck: false },
  });
  win.once('ready-to-show', () => win.show());
  // Links to anything but Simple Pod (GitHub, release downloads) open in the browser.
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https?:/.test(url)) shell.openExternal(url);
    return { action: 'deny' };
  });
  win.webContents.on('will-navigate', (e, url) => {
    if (ours(url)) return;
    e.preventDefault();
    if (/^https?:/.test(url)) shell.openExternal(url);
  });
  win.loadURL(URL);
});

ipcMain.on('theme', (e, dark) => {
  if (!win || e.sender !== win.webContents) return;
  const c = colors(dark);
  win.setTitleBarOverlay(c.overlay);
  win.setBackgroundColor(c.background);
});

// Closing the window stops Simple Pod if opening it started Simple Pod (the launcher says so), so an
// always-on service keeps serving phones. A podcast still being made or sent finishes first.
app.on('window-all-closed', async () => {
  if (process.env.SIMPLEPOD_QUIT_ON_CLOSE) try {
    await fetch(`${URL}/api/quit`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' });
  } catch {
    // already stopped
  }
  app.quit();
});
