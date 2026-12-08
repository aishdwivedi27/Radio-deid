/** OHIF configuration for the De-identification Station (D-071). Served at /app-config.js by
 * app/api/viewer_app.py in place of the vendored file. One data source only: dicomjson, which the station
 * fills from its own origin (127.0.0.1) with one pending record at a time, and dicomlocal, which reads
 * files the reviewer picks inside the browser (compare with the original, D-072; the /local page is only
 * served with a live link). No remote servers, no service worker, no URL-driven configuration. */
window.config = {
  name: 'deid-station',
  routerBasename: null,
  extensions: [],
  modes: [],
  customizationService: {},
  showStudyList: false,
  investigationalUseDialog: { option: 'never' },
  maxNumberOfWebWorkers: 3,
  showWarningMessageForCrossOrigin: false,
  showCPUFallbackMessage: true,
  showLoadingIndicator: true,
  strictZSpacingForVolumeViewport: true,
  groupEnabledModesFirst: true,
  allowMultiSelectExport: false,
  maxNumRequests: { interaction: 100, thumbnail: 5, prefetch: 25 },
  showErrorDetails: 'production',
  defaultDataSourceName: 'dicomjson',
  dataSources: [
    {
      namespace: '@ohif/extension-default.dataSourcesModule.dicomjson',
      sourceName: 'dicomjson',
      configuration: { friendlyName: 'De-identification Station (this computer)', name: 'json' },
    },
    {
      namespace: '@ohif/extension-default.dataSourcesModule.dicomlocal',
      sourceName: 'dicomlocal',
      configuration: { friendlyName: 'Original files (read in this browser only)' },
    },
  ],
};
