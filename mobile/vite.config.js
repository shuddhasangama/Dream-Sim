import {defineConfig, loadEnv} from 'vite';
import {buildApiOrigin, LOCAL_BACKEND, LOCAL_BACKEND_MODE, LOCAL_PROXY_PATHS} from './src/apiConfig.js';
import {fileURLToPath} from 'node:url';
import {applyAndroid, pinningPlan} from './certPinning.js';
import {readFileSync} from 'node:fs';

const appVersion = JSON.parse(readFileSync(new URL('./package.json', import.meta.url), 'utf8')).version;

// sec-logs: only VITE_* variables reach client code. The two legacy DHASHU_* build
// settings are passed through BY NAME below, so no other DHASHU_* value from the build
// environment (e.g. a backend secret on a CI runner) can ever be inlined into the app.
const ENV_PREFIXES = ['VITE_'];
const PASSTHROUGH = ['DHASHU_SIMULATED_CLOCK', 'DHASHU_CALENDAR_VIDEO_SRC', 'DHASHU_CALENDAR_VIDEO_POSTER'];
// index.html carries this placeholder where the API origin belongs in the CSP.
const CSP_PLACEHOLDER = '__DHASHU_API_ORIGIN__';

export default defineConfig(({command, mode}) => {
  // Throws (failing the build or dev server loudly) when the server address is
  // missing or unsafe for this mode — see apiConfig.js. Release builds need
  // VITE_API_BASE_URL (codemagic.yaml); nothing is guessed.
  const apiOrigin = buildApiOrigin({command, mode, baseUrl: loadEnv(mode, process.cwd(), ENV_PREFIXES).VITE_API_BASE_URL});
  // cq-applock: certificate pinning, OFF unless VITE_PINNED_SPKI is set (certPinning.js).
  const pinning = pinningPlan({env: loadEnv(mode, process.cwd(), ENV_PREFIXES), release: mode === 'production', apiOrigin});
  const legacy = loadEnv(mode, process.cwd(), 'DHASHU_');
  const passthrough = Object.fromEntries(PASSTHROUGH.map(name => ['import.meta.env.' + name, JSON.stringify(legacy[name] ?? '')]));
  return {
    // road-fixes-clock-spec.md §7.8: DHASHU_SIMULATED_CLOCK is a build-time
    // convenience switch, not a security boundary — the server's own
    // journey/status simulated_clock flag is what actually gates the
    // controls (main.js never trusts this alone). Vite only exposes
    // VITE_-prefixed vars to client code by default; this lets the build
    // keep the same env var name the backend uses rather than a renamed one.
    envPrefix: ENV_PREFIXES,
    // The bundle gets exactly the validated origin ('' for preview/local proxy).
    // e2e-flow 15: version (package.json, matches Android versionName) and build number
    // (Codemagic's built-in PROJECT_BUILD_NUMBER, the same value it passes as versionCode) for Settings › About.
    define: {'import.meta.env.VITE_API_BASE_URL': JSON.stringify(apiOrigin), ...passthrough,
      'import.meta.env.VITE_APP_VERSION': JSON.stringify(appVersion),
      'import.meta.env.VITE_BUILD_NUMBER': JSON.stringify(process.env.PROJECT_BUILD_NUMBER || process.env.BUILD_NUMBER || process.env.VITE_BUILD_NUMBER || 'dev')},
    // sec-logs: release builds drop console.* and debugger statements entirely.
    build: mode === 'production'
      ? {rolldownOptions: {output: {minify: {compress: {dropConsole: true, dropDebugger: true}}}}}
      : undefined,
    // `npm run dev:local`: same-origin proxy to the local Flask backend so its
    // session cookie works without any CORS change on the backend.
    // The dev server never watches native or build output: after an APK build, android/ holds
    // ~140 MB the watcher scanned on every start (first screen 4 s instead of 0.4 s).
    server: {
      watch: {ignored: ['**/android/**', '**/ios/**', '**/dist/**', '**/test-results/**', '**/playwright-report/**']},
      ...(mode === LOCAL_BACKEND_MODE
        ? {proxy: Object.fromEntries(LOCAL_PROXY_PATHS.map(path => [path, {target: LOCAL_BACKEND, changeOrigin: false}]))}
        : {}),
    },
    plugins: [{
      name: 'cert-pinning',
      apply: 'build',
      buildStart() { applyAndroid(pinning, fileURLToPath(new URL('./android', import.meta.url))); },
    }, {
      name: 'api-origin-csp',
      transformIndexHtml: {
        order: 'pre',
        handler(html) {
          if (!html.includes(CSP_PLACEHOLDER)) throw new Error('index.html is missing the CSP API origin placeholder.');
          return html.replaceAll(' ' + CSP_PLACEHOLDER, apiOrigin ? ' ' + apiOrigin : '');
        },
      },
    }, {
      name: 'local-preview-csp',
      apply: 'serve',
      transformIndexHtml(html) {
        return html.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'")
          .replace("connect-src 'self'", "connect-src 'self' ws://127.0.0.1:5173");
      },
    }],
  };
});
