import * as THREE from 'three';

// Painted surface textures for floors and walls (wood planks, tile, carpet, concrete, brick,
// plaster, marble, panelling, corrugated metal, paving), drawn once on a canvas in the
// surface's own colour and cached, so a room reads as a real place instead of flat colour.
// One texture tile covers `tile` metres; `surface` repeats it to fit the area it covers.

export type Surf = 'wood' | 'tile' | 'checker' | 'carpet' | 'concrete' | 'brick' | 'plaster' | 'marble' | 'panel' | 'metal' | 'asphalt' | 'paving';
const TILE: Record<Surf, number> = {wood: 2.4, tile: 2.4, checker: 2.4, carpet: 2, concrete: 6, brick: 2, plaster: 3, marble: 3.2, panel: 2.4, metal: 2.4, asphalt: 6, paving: 3};

const shade = (c: string, l: number) => { const k = new THREE.Color(c); k.offsetHSL(0, 0, l); return `#${k.getHexString()}`; };
const rng = (s: number) => () => ((s = (s * 16807) % 2147483647) / 2147483647);

const draw = (kind: Surf, c: string): HTMLCanvasElement => {
	const N = 512, cv = document.createElement('canvas'); cv.width = cv.height = N;
	const g = cv.getContext('2d')!, r = rng(kind.length * 977 + c.charCodeAt(1) * 31 + 7);
	const noise = (n: number, a: number, size = 2) => { for (let i = 0; i < n; i++) { g.fillStyle = shade(c, (r() - .5) * a); g.fillRect(r() * N, r() * N, size, size); } };
	g.fillStyle = c; g.fillRect(0, 0, N, N);
	if (kind === 'wood' || kind === 'panel') {
		const rows = kind === 'wood' ? 8 : 6, hgt = N / rows;
		for (let row = 0; row < rows; row++) {
			let x = -r() * N * .5;
			while (x < N) {
				const len = kind === 'wood' ? N * (.35 + r() * .45) : N;
				g.fillStyle = shade(c, (r() - .5) * .09);
				if (kind === 'wood') g.fillRect(x, row * hgt, len, hgt); else g.fillRect(row * hgt, 0, hgt, N);
				for (let k = 0; k < 7; k++) {
					g.strokeStyle = shade(c, -.03 - r() * .05); g.lineWidth = 1 + r() * 1.5; g.beginPath();
					const y0 = row * hgt + 4 + r() * (hgt - 8);
					if (kind === 'wood') { g.moveTo(x, y0); g.bezierCurveTo(x + len * .3, y0 + (r() - .5) * 8, x + len * .7, y0 + (r() - .5) * 8, x + len, y0); }
					else { g.moveTo(y0, 0); g.bezierCurveTo(y0 + (r() - .5) * 8, N * .3, y0 + (r() - .5) * 8, N * .7, y0, N); }
					g.stroke();
				}
				g.fillStyle = shade(c, -.16);
				if (kind === 'wood') { g.fillRect(x, row * hgt, 2, hgt); g.fillRect(x, row * hgt, len, 2); } else g.fillRect(row * hgt, 0, 3, N);
				x += len;
			}
		}
		if (kind === 'panel') { g.fillStyle = shade(c, -.12); g.fillRect(0, N * .62, N, 6); g.fillStyle = shade(c, .08); g.fillRect(0, N * .62 + 6, N, 3); }
	} else if (kind === 'tile' || kind === 'checker' || kind === 'paving') {
		const n = kind === 'paving' ? 4 : 6, s = N / n;
		for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) {
			g.fillStyle = kind === 'checker' && (i + j) % 2 ? '#ece6da' : shade(c, (r() - .5) * .06);
			g.fillRect(i * s, j * s, s, s);
			g.fillStyle = 'rgba(255,255,255,.08)'; g.fillRect(i * s + 6, j * s + 6, s * .5, 4);
		}
		noise(1500, .08);
		g.fillStyle = shade(c, kind === 'paving' ? -.15 : .12);
		for (let i = 0; i <= n; i++) { g.fillRect(i * s - 2, 0, 4, N); g.fillRect(0, i * s - 2, N, 4); }
	} else if (kind === 'carpet') {
		noise(26000, .12, 2);
		g.globalAlpha = .18; g.strokeStyle = shade(c, -.1); g.lineWidth = 3;
		for (let i = 0; i < N; i += 32) { g.beginPath(); g.moveTo(i, 0); g.lineTo(i + N * .5, N); g.stroke(); g.beginPath(); g.moveTo(i, 0); g.lineTo(i - N * .5, N); g.stroke(); }
		g.globalAlpha = 1;
	} else if (kind === 'concrete' || kind === 'asphalt') {
		for (let i = 0; i < 60; i++) { g.fillStyle = shade(c, (r() - .5) * .07); g.globalAlpha = .35; g.beginPath(); g.arc(r() * N, r() * N, 20 + r() * 80, 0, 7); g.fill(); }
		g.globalAlpha = 1; noise(kind === 'asphalt' ? 30000 : 9000, .14, kind === 'asphalt' ? 2 : 1.5);
		if (kind === 'concrete') { g.fillStyle = shade(c, -.14); g.fillRect(0, 0, N, 3); g.fillRect(0, 0, 3, N); }
	} else if (kind === 'brick') {
		const rows = 16, bh = N / rows, bw = N / 4;
		g.fillStyle = '#b8ab98'; g.fillRect(0, 0, N, N);
		for (let row = 0; row < rows; row++) for (let k = -1; k < 5; k++) {
			g.fillStyle = shade(c, (r() - .5) * .12);
			g.fillRect(k * bw + (row % 2) * bw / 2 + 3, row * bh + 3, bw - 6, bh - 6);
		}
		noise(5000, .12, 2);
	} else if (kind === 'plaster') {
		for (let i = 0; i < 50; i++) { g.fillStyle = shade(c, (r() - .5) * .04); g.globalAlpha = .4; g.beginPath(); g.arc(r() * N, r() * N, 30 + r() * 90, 0, 7); g.fill(); }
		g.globalAlpha = 1; noise(5000, .04, 1.5);
	} else if (kind === 'marble') {
		for (let i = 0; i < 14; i++) {
			g.strokeStyle = shade(c, r() < .5 ? -.06 : .08); g.globalAlpha = .22; g.lineWidth = .6 + r() * 1.2; g.beginPath();
			let x = r() * N, y = 0; g.moveTo(x, y);
			while (y < N) { x += (r() - .5) * 30; y += 30 + r() * 50; g.lineTo(x, y); }
			g.stroke();
		}
		g.globalAlpha = 1; g.fillStyle = shade(c, -.1);
		for (let i = 0; i <= 2; i++) { g.fillRect(i * N / 2 - 1, 0, 2, N); g.fillRect(0, i * N / 2 - 1, N, 2); }
	} else if (kind === 'metal') {
		const n = 24, s = N / n;
		for (let i = 0; i < n; i++) { const gr = g.createLinearGradient(i * s, 0, (i + 1) * s, 0); gr.addColorStop(0, shade(c, -.08)); gr.addColorStop(.5, shade(c, .07)); gr.addColorStop(1, shade(c, -.08)); g.fillStyle = gr; g.fillRect(i * s, 0, s, N); }
		noise(3000, .06, 2);
	}
	return cv;
};

const canvases = new Map<string, HTMLCanvasElement>();
const mats = new Map<string, THREE.MeshStandardMaterial>();
const ROUGH: Partial<Record<Surf, number>> = {tile: .35, checker: .35, marble: .22, wood: .55, panel: .5, metal: .45, carpet: 1};
// a material for an area of `w` x `h` metres covered in `kind` in colour `c`
export const surface = (kind: Surf, c: string, w: number, h: number): THREE.MeshStandardMaterial => {
	const rx = Math.max(1, Math.round(w / TILE[kind] * 4) / 4), ry = Math.max(1, Math.round(h / TILE[kind] * 4) / 4);
	const k = `${kind}|${c}|${rx}|${ry}`;
	if (!mats.has(k)) {
		const ck = `${kind}|${c}`;
		if (!canvases.has(ck)) canvases.set(ck, draw(kind, c));
		const t = new THREE.CanvasTexture(canvases.get(ck)!);
		t.colorSpace = THREE.SRGBColorSpace; t.wrapS = t.wrapT = THREE.RepeatWrapping; t.repeat.set(rx, ry); t.anisotropy = 8;
		mats.set(k, new THREE.MeshStandardMaterial({map: t, roughness: ROUGH[kind] ?? .85, metalness: kind === 'metal' ? .25 : 0}));
	}
	return mats.get(k)!;
};

// a chart drawn on a screen: a line that falls (or climbs) with a grid and a red/green fill
const charts = new Map<string, THREE.CanvasTexture>();
export const chartTex = (seed: number, down = true, ink = down ? '#ff5a5a' : '#3ddc84') => {
	const k = `${seed}|${down}|${ink}`;
	if (charts.has(k)) return charts.get(k)!;
	const W = 512, H = 320, cv = document.createElement('canvas'); cv.width = W; cv.height = H;
	const g = cv.getContext('2d')!, r = rng(seed * 131 + 3);
	g.fillStyle = '#07090f'; g.fillRect(0, 0, W, H);
	g.strokeStyle = '#1c2438'; g.lineWidth = 1;
	for (let x = 0; x < W; x += 48) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); }
	for (let y = 0; y < H; y += 40) { g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
	const pts: [number, number][] = []; let y = down ? H * .25 : H * .8;
	for (let x = 0; x <= W; x += 8) { y += (r() - .5) * 26 + (down ? 2.2 : -2.2); y = Math.min(H - 20, Math.max(20, y)); pts.push([x, y]); }
	const gr = g.createLinearGradient(0, 0, 0, H); gr.addColorStop(0, ink + '66'); gr.addColorStop(1, ink + '00');
	g.fillStyle = gr; g.beginPath(); g.moveTo(0, H); pts.forEach(([a, b]) => g.lineTo(a, b)); g.lineTo(W, H); g.fill();
	g.strokeStyle = ink; g.lineWidth = 4; g.beginPath(); pts.forEach(([a, b], i) => i ? g.lineTo(a, b) : g.moveTo(a, b)); g.stroke();
	for (let i = 0; i < 40; i++) { const x = 8 + i * 12.5, o = H - 30 - r() * 40; g.fillStyle = r() < .5 ? '#ff5a5a88' : '#3ddc8488'; g.fillRect(x, o, 8, H - o); }
	const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; charts.set(k, t); return t;
};

// rows of text on a dark board (departures, menus): one line per entry, columns split by '|'
const boards = new Map<string, THREE.CanvasTexture>();
export const boardTex = (lines: string[], ink = '#ffd23f', bg = '#0b0e16', font = 'Inter') => {
	const k = [lines.join('\n'), ink, bg, font].join('|');
	if (boards.has(k)) return boards.get(k)!;
	const W = 1024, H = Math.max(256, lines.length * 72 + 40), cv = document.createElement('canvas'); cv.width = W; cv.height = H;
	const g = cv.getContext('2d')!; g.fillStyle = bg; g.fillRect(0, 0, W, H);
	g.font = `bold 44px ${font}, sans-serif`; g.textBaseline = 'middle';
	lines.forEach((l, i) => {
		const cols = l.split('|'), y = 40 + i * 72;
		if (i % 2) { g.fillStyle = 'rgba(255,255,255,.04)'; g.fillRect(0, y - 34, W, 68); }
		cols.forEach((col, j) => { g.fillStyle = j === cols.length - 1 && /DELAY|CANCEL/.test(col) ? '#ff5a5a' : ink; g.fillText(col.trim(), 30 + j * (W - 60) / cols.length, y); });
	});
	const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; boards.set(k, t); return t;
};
