const { app, BrowserWindow, ipcMain, dialog } = require('electron');
const fs = require('fs');
const path = require('path');
const https = require('https');
const http = require('http');

const CELESTRAK_URLS = [
  {
    format: 'tle',
    url: 'https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=tle',
  },
  {
    format: 'csv',
    url: 'https://celestrak.org/NORAD/elements/gp.php?GROUP=iridium-NEXT&FORMAT=csv',
  },
];

function fetchUrlText(urlStr, maxRedirects = 4, timeoutMs = 15000) {
  return new Promise((resolve, reject) => {
    const u = new URL(urlStr);
    const mod = u.protocol === 'http:' ? http : https;
    const req = mod.get(
      urlStr,
      {
        headers: {
          'User-Agent': 'IridiumPassPlanner/1.0 (+HoneywellEKFS)',
          Accept: 'text/plain, text/csv, */*',
        },
        timeout: timeoutMs,
      },
      (res) => {
        if (
          res.statusCode >= 300 &&
          res.statusCode < 400 &&
          res.headers.location &&
          maxRedirects > 0
        ) {
          const nextUrl = new URL(res.headers.location, urlStr).toString();
          res.resume();
          fetchUrlText(nextUrl, maxRedirects - 1, timeoutMs).then(resolve, reject);
          return;
        }
        const chunks = [];
        res.on('data', (c) => chunks.push(c));
        res.on('end', () => {
          const body = Buffer.concat(chunks).toString('utf8');
          if (res.statusCode < 200 || res.statusCode >= 300) {
            reject(new Error(`HTTP ${res.statusCode} ${res.statusMessage || ''} from ${urlStr}`));
            return;
          }
          const head = body.trim().slice(0, 200).toLowerCase();
          if (!head || head.includes('<!doctype') || head.includes('<html')) {
            reject(new Error(`Non-TLE HTML response from ${urlStr}`));
            return;
          }
          resolve(body);
        });
      }
    );
    req.on('timeout', () => {
      req.destroy(new Error(`Timeout after ${timeoutMs / 1000}s fetching ${urlStr}`));
    });
    req.on('error', reject);
  });
}

function findBundledTle() {
  const candidates = [
    path.join(__dirname, 'assets', 'tle11_29_26'),
    path.join(__dirname, '..', 'tle_data', 'tle11_29_26'),
  ];
  for (const p of candidates) {
    if (fs.existsSync(p)) {
      return { filePath: p, name: path.basename(p), text: fs.readFileSync(p, 'utf8') };
    }
  }
  return null;
}

function createWindow() {
  const win = new BrowserWindow({
    width: 1400,
    height: 920,
    minWidth: 940,
    minHeight: 640,
    title: 'Iridium Pass Planner',
    backgroundColor: '#f5f7fa',
    autoHideMenuBar: true,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: false,
    },
  });

  win.loadFile(path.join(__dirname, 'src', 'index.html'));
}

ipcMain.handle('celestrak:download', async () => {
  const errors = [];
  for (const entry of CELESTRAK_URLS) {
    try {
      const text = await fetchUrlText(entry.url);
      return {
        ok: true,
        text,
        source: `CelesTrak iridium-NEXT (${entry.format.toUpperCase()})`,
        url: entry.url,
        downloadedAtUtc: new Date().toISOString(),
      };
    } catch (err) {
      errors.push(`${entry.format.toUpperCase()}: ${err.message}`);
    }
  }
  return {
    ok: false,
    error: `CelesTrak download failed — ${errors.join(' | ')}`,
  };
});

ipcMain.handle('tle:open-dialog', async (event) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const res = await dialog.showOpenDialog(win, {
    title: 'Select Iridium TLE or CelesTrak GP CSV File',
    properties: ['openFile'],
    filters: [
      { name: 'Orbital Elements (TLE / CSV / TXT / JSON)', extensions: ['tle', 'txt', 'csv', 'json'] },
      { name: 'All Files', extensions: ['*'] },
    ],
  });
  if (res.canceled || !res.filePaths.length) {
    return { canceled: true };
  }
  const filePath = res.filePaths[0];
  const text = fs.readFileSync(filePath, 'utf8');
  return {
    canceled: false,
    filePath,
    source: path.basename(filePath),
    text,
  };
});

ipcMain.handle('tle:load-bundled', async () => {
  const found = findBundledTle();
  if (!found) {
    return { ok: false, error: 'Bundled snapshot not found' };
  }
  return {
    ok: true,
    source: `Bundled snapshot (${found.name})`,
    filePath: found.filePath,
    text: found.text,
  };
});

ipcMain.handle('csv:save-dialog', async (event, { defaultName, content }) => {
  const win = BrowserWindow.fromWebContents(event.sender);
  const res = await dialog.showSaveDialog(win, {
    title: 'Export CSV',
    defaultPath: defaultName || 'iridium_passes.csv',
    filters: [{ name: 'CSV Files', extensions: ['csv'] }],
  });
  if (res.canceled || !res.filePath) {
    return { canceled: true };
  }
  fs.writeFileSync(res.filePath, content, 'utf8');
  return { canceled: false, filePath: res.filePath };
});

app.whenReady().then(() => {
  createWindow();
  app.on('activate', () => {
    if (BrowserWindow.getAllWindows().length === 0) createWindow();
  });
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') app.quit();
});
