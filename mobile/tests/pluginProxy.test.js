// adithya-merge (found in review): a Capacitor plugin is a Proxy. Returning it from an async function
// (or resolving a promise with it) makes the engine call plugin.then(), which Capacitor rejects with
// "<Plugin>.then() is not implemented": an unhandled rejection, a console error on every Home load.
// Plugins must travel inside a holder object ({plugin}) or a module namespace ({PushNotifications}).
import test from 'node:test';
import assert from 'node:assert/strict';
import {readFileSync, readdirSync, statSync} from 'node:fs';
import {join} from 'node:path';

const files = (dir) => readdirSync(dir).flatMap((name) => {
  const path = join(dir, name);
  return statSync(path).isDirectory() ? files(path) : path.endsWith('.js') ? [path] : [];
});

test('no async function returns a bare Capacitor plugin proxy', () => {
  const offenders = [];
  for (const path of files(new URL('../src', import.meta.url).pathname.replace(/^\/(\w:)/, '$1'))) {
    const source = readFileSync(path, 'utf8');
    // `return (await something).plugin;` or `return m.LocalNotifications;`-style returns of a plugin
    for (const match of source.matchAll(/return\s+\(await [^)]+\)\.plugin\s*;|return\s+\w+\.(LocalNotifications|PushNotifications|Camera|Browser|App|Preferences)\s*;/g))
      offenders.push(`${path}: ${match[0]}`);
  }
  assert.deepEqual(offenders, []);
});

test('local reminders read the plugin from its holder', () => {
  const main = readFileSync(new URL('../src/main.js', import.meta.url), 'utf8');
  assert.match(main, /const \{plugin\} = await localNotifications\(\)/);
  assert.match(main, /if \(!native\) return \{plugin: null\};/);
});
