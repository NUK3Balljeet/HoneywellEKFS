const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('desktopApi', {
  isElectron: true,
  downloadCelesTrak: () => ipcRenderer.invoke('celestrak:download'),
  openTleFile: () => ipcRenderer.invoke('tle:open-dialog'),
  loadBundledTle: () => ipcRenderer.invoke('tle:load-bundled'),
  saveCsvFile: (defaultName, content) =>
    ipcRenderer.invoke('csv:save-dialog', { defaultName, content }),
});
