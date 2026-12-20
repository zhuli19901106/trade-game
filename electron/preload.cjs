const { contextBridge } = require('electron');

const apiArg = process.argv.find((arg) => arg.startsWith('--tradegame-api='));
const apiBaseUrl = apiArg ? apiArg.slice('--tradegame-api='.length) : '';

contextBridge.exposeInMainWorld('tradegame', {
  apiBaseUrl,
  desktop: true,
  platform: process.platform,
});
