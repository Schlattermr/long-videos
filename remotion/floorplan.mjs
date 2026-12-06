// node floorplan.mjs <bundle dir> <set,set,...> [picture dir]
// Takes every set's floor plan (where its furniture stands) from the FloorPlan composition and keeps it
// in src/lowpoly/floorplan.json, with a hash of the set sources it came from (longform/segments.py
// remakes it when they change). With a picture dir, also keeps each set's plan picture there.
import {openBrowser, renderStill, selectComposition} from '@remotion/renderer';
import {createHash} from 'node:crypto';
import {readFileSync, readdirSync, writeFileSync, mkdirSync} from 'node:fs';
import {join, dirname} from 'node:path';
import {fileURLToPath} from 'node:url';

const here = dirname(fileURLToPath(import.meta.url));
const [bundle, list, pics] = process.argv.slice(2);
if (!bundle || !list) { console.error('usage: node floorplan.mjs <bundle> <sets> [picture dir]'); process.exit(2); }
export const sourceHash = () => {
	const dir = join(here, 'src', 'lowpoly'), h = createHash('sha256');
	for (const f of readdirSync(dir).filter((f) => /\.tsx?$/.test(f)).sort()) h.update(f + '\n' + readFileSync(join(dir, f), 'utf8') + '\n');
	return h.digest('hex');
};
const browserExecutable = process.env.REMOTION_BROWSER || null;
const browser = await openBrowser('chrome', {browserExecutable, chromiumOptions: {gl: 'swangle'}});
const sets = {};
if (pics) mkdirSync(pics, {recursive: true});
for (const set of list.split(',')) {
	let got = null;
	const inputProps = {set};
	const composition = await selectComposition({serveUrl: bundle, id: 'FloorPlan', inputProps, puppeteerInstance: browser, browserExecutable, chromiumOptions: {gl: 'swangle'}});
	await renderStill({serveUrl: bundle, composition, inputProps, puppeteerInstance: browser, browserExecutable, chromiumOptions: {gl: 'swangle'}, scale: .5,
		output: pics ? join(pics, `${set}.png`) : join(here, '.floorplan.png'), overwrite: true,
		onBrowserLog: (l) => { if (l.text.startsWith('FLOORPLAN ')) got = JSON.parse(l.text.slice(10)); }});
	if (!got || got.set !== set) throw new Error(`no floor plan from ${set}`);
	sets[set] = {bounds: got.bounds, boxes: got.boxes, tops: got.tops, island: got.island};
	console.log(set, got.boxes.length);
}
await browser.close({silent: true});
writeFileSync(join(here, 'src', 'lowpoly', 'floorplan.json'), JSON.stringify({hash: sourceHash(), sets}) + '\n');
