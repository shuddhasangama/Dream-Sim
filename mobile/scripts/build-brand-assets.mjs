/** Build deployment assets from the approved artwork without redrawing the logo.
 * Run from mobile: node scripts/build-brand-assets.mjs
 * Then run the existing capacitor-assets command for each native platform.
 */
import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import sharp from 'sharp';
const mobile=path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const root=path.dirname(mobile);
const input=await fs.readFile(path.join(mobile,'public/brand/dhashu-wordmark-20261209.png'));
const data=`data:image/png;base64,${input.toString('base64')}`;
// The D is taken directly from the supplied artwork. The full wordmark remains unchanged.
const mark=`<svg xmlns="http://www.w3.org/2000/svg" width="256" height="256" viewBox="0 0 256 256"><rect width="256" height="256" fill="#FAF6F3"/><svg x="64" y="50" width="136" height="160" viewBox="44 34 136 160"><image href="${data}" width="856" height="210"/></svg></svg>`;
const splash=`<svg xmlns="http://www.w3.org/2000/svg" width="2732" height="2732"><rect width="2732" height="2732" fill="#FAF6F3"/><image href="${data}" x="866" y="1243" width="1000" height="245"/></svg>`;
const png=async(svg,size)=>sharp(Buffer.from(svg)).resize(size,size).flatten({background:'#FAF6F3'}).png().toBuffer();
const mark32=await png(mark,32);
const ico=Buffer.alloc(22); ico.writeUInt16LE(1,2); ico.writeUInt16LE(1,4); ico[6]=32; ico[7]=32; ico.writeUInt16LE(1,10); ico.writeUInt16LE(32,12); ico.writeUInt32LE(mark32.length,14); ico.writeUInt32LE(22,18);
for(const dir of ['static','admin_dashboard/static']){
  const base=path.join(root,dir);
  await fs.writeFile(path.join(base,'favicon.svg'),mark);
  await fs.writeFile(path.join(base,'favicon-32.png'),mark32);
  await fs.writeFile(path.join(base,'favicon.ico'),Buffer.concat([ico,mark32]));
  await fs.writeFile(path.join(base,'apple-touch-icon.png'),await png(mark,180));
}
await fs.writeFile(path.join(mobile,'public/brand/dhashu-mark-20261209.svg'),mark);
await fs.writeFile(path.join(mobile,'assets/icon.png'),await png(mark,1024));
await fs.writeFile(path.join(mobile,'assets/splash.png'),await png(splash,2732));
console.log('Built app icon, native splash and web favicons from the approved artwork.');
