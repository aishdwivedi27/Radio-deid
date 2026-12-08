/** OHIF configuration for the De-identification Station (D-071). Served at /app-config.js by
 * app/api/viewer_app.py in place of the vendored file. One data source only: dicomjson, which the station
 * fills from its own origin (127.0.0.1) with one pending record at a time. No remote servers, no service
 * worker, no URL-driven configuration or customizations. */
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
  ],
};
