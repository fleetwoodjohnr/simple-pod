// Simple Pod's desktop window. The simple-pod launcher starts the Python server first; this window
// shows its page, the way Simple Cell and Simple Docs look: the page's own title bar is the window's.
const { app, BrowserWindow, Menu, ipcMain, nativeTheme, session, shell } = require('electron');
const { execFile } = require('node:child_process');
const fs = require('node:fs');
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

// Installing an update. The server downloads the new package and checks it against the signed checksums;
// installing it needs root, so it happens here, in the desktop session, where pkexec can show the
// password dialog (the server runs as a systemd user service, which has none). The same commands Simple
// Docs' updater runs. Programs come from system folders only, never the user's PATH: they run as root.
const MANAGERS = {
  '.rpm': [['dnf', 'install', '--nogpgcheck', '-y'], ['zypper', '--non-interactive', 'install', '--allow-unsigned-rpm', '-f'], ['yum', 'install', '--nogpgcheck', '-y']],
  '.deb': [['apt-get', 'install', '-y']],
  '.pkg.tar.zst': [['pacman', '-U', '--noconfirm']],
};
const system = (name) => ['/usr/bin', '/bin', '/usr/sbin', '/sbin'].map((dir) => path.join(dir, name)).find((p) => fs.existsSync(p));
const real = (p) => {
  try {
    return fs.realpathSync(p);
  } catch {
    return null;
  }
};

ipcMain.handle('install-update', async (e) => {
  if (!win || e.sender !== win.webContents) return { error: 'Not allowed.' };
  // The page names nothing: the file is the one the server checked, and it must be in the update folder.
  const { update } = await (await fetch(`${URL}/api/settings`)).json();
  const file = update?.state === 'ready' ? real(update.file) : null;
  const ext = file && Object.keys(MANAGERS).find((x) => file.endsWith(x));
  const folder = real(path.join(process.env.SIMPLEPOD_DATA || '', 'update'));
  if (!ext || !folder || path.dirname(file) !== folder) return { error: 'Check for updates first.' };
  const pkexec = system('pkexec');
  const manager = MANAGERS[ext].find(([name]) => system(name));
  if (!pkexec || !manager) return { error: `This computer can't ask for your password here. Install ${file} with your package manager.` };
  return new Promise((resolve) => {
    execFile(pkexec, [system(manager[0]), ...manager.slice(1), file], { maxBuffer: 16 << 20 }, (err, _out, stderr) => {
      if (!err) return resolve({ ok: true });
      // pkexec: 126 the password dialog was closed, 127 not authorized.
      if (err.code === 126 || err.code === 127) return resolve({ error: 'The update wasn’t installed: your password wasn’t given.' });
      resolve({ error: `The package manager couldn’t install the update. ${String(stderr).trim().split('\n').pop() || ''}`.trim() });
    });
  });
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
