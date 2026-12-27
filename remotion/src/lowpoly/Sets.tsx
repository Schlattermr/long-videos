import React, {useMemo} from 'react';
import {useThree} from '@react-three/fiber';
import * as THREE from 'three';
import {finish, rounded, glass} from './Finish';
import * as D from './Detail';
import {surface, chartTex, boardTex, Surf} from './Surfaces';
import {Decor, Prop} from './Variety';
import {MORE_SETS} from './MoreSets';

// The low-poly set library. Every set is centred on the origin with the floor at y = 0 and
// people standing roughly in x -3..3, z -1.5..1.5. Each declares named marks (where people
// stand) and a wide camera; the shot code builds the other camera angles from the marks.
//
// Options every set understands (all optional): time (day | dusk | night), accent (brand
// colour), sign (text on the main sign), screen (text on a wall screen), wall (wall colour).
// Some take more: lit (map_room: share of stores lit, keyframed), stacks (vault: share of
// the cash stacked), ticker (trading_floor), products (store/aisle colours).

export type SetOpts = {
	time?: 'day' | 'dusk' | 'night' | 'evening'; accent?: string; sign?: string; screen?: string; wall?: string; ticker?: string;
	lit?: number | [number, number][]; stacks?: number | [number, number][]; products?: string[]; signColor?: string;
	floor?: string; variant?: number; road?: boolean; skyline?: boolean; upper?: string;
	goods?: string;  // what a store sells: general | clothing | grocery
	area?: number[] | null;  // the part of the set's main sign in the picture all shot long [left, right, top, bottom], 0-1 (Segment works it out); null: none
	motif?: string;  // the concept set's idea: lock | chip | network | money | data  // per-episode floor colour and dressing seed (set by longform/looks.py)
};
export type V3 = [number, number, number];
export type Cam = {pos: V3; look: V3; fov: number; near?: boolean};
// bounds: the room's inside [xmin, xmax, zmin, zmax, ceiling] (the camera stays inside it);
// (walks go round the furniture by the set's floor plan, floorplan.json: see Floor.ts)
export type SetDef = {C: React.FC<{o: SetOpts; t: number}>; marks: Record<string, [number, number, number]>; wide: Cam; high?: Cam; establish?: Cam;
	bounds?: [number, number, number, number, number];
	// the set's main sign or screen (what opts.sign or opts.screen is written on), facing +z: the shot's camera keeps its
	// words in the picture. opt: the option it needs before there is one at all
	sign?: {p: V3; w: number; h: number; opt?: 'screen'};
	// marks that are seats (a chair, a sofa): someone there sits on it. The value is where they stand
	// instead when their pose isn't a sitting one (null: the seat is all there is, so they sit anyway)
	seats?: Record<string, [number, number] | null>;
	// the height of the floor people and props stand on, where it is not 0 (a stage)
	ground?: (x: number, z: number) => number};
export const groundAt = (set: SetDef, x: number, z: number) => set.ground?.(x, z) ?? 0;

export const kf = (v: number | [number, number][] | undefined, t: number, dflt = 1): number => {
	if (v === undefined) return dflt;
	if (typeof v === 'number') return v;
	if (!v.length) return dflt;
	if (t <= v[0][0]) return v[0][1];
	for (let i = 1; i < v.length; i++) if (t < v[i][0]) {
		const u = (t - v[i - 1][0]) / (v[i][0] - v[i - 1][0]); const e = u * u * (3 - 2 * u);
		return v[i - 1][1] + (v[i][1] - v[i - 1][1]) * e;
	}
	return v[v.length - 1][1];
};

// The sky colour and the haze. They belong to the scene, not to the set's group (a
// <color attach="background"> inside a group sets group.background, which three.js ignores,
// so every set used to show the dark page behind the canvas and no haze at all).
export const Bg: React.FC<{c: string}> = ({c}) => {
	const scene = useThree((s) => s.scene);
	React.useLayoutEffect(() => { scene.background = new THREE.Color(c); return () => { scene.background = null; }; }, [scene, c]);
	return null;
};
export const Fog: React.FC<{c: string; near: number; far: number}> = ({c, near, far}) => {
	const scene = useThree((s) => s.scene);
	React.useLayoutEffect(() => { scene.fog = new THREE.Fog(c, near, far); return () => { scene.fog = null; }; }, [scene, c, near, far]);
	return null;
};
export const flat = (color: string, emissive = '#000000') => finish(color, emissive);
export const glow = (color: string) => flat('#000000', color);
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

export const Box: React.FC<{s: V3; p: V3; c: string; e?: string; r?: number}> = ({s, p, c, e, r = 0}) => (
	<mesh position={p} rotation={[0, r, 0]} material={flat(c, e)} castShadow receiveShadow geometry={rounded(s)} />
);
export const Cyl: React.FC<{r: number; h: number; p: V3; c: string; n?: number; rot?: V3}> = ({r, h, p, c, n = 18, rot = [0, 0, 0]}) => (
	<mesh position={p} rotation={rot} material={flat(c)} castShadow><cylinderGeometry args={[r, r, h, n]} /></mesh>
);
export const Tree: React.FC<{p: V3; s?: number; c?: string}> = ({p, s = 1, c = '#2f6b4f'}) => (
	<group position={p} scale={s}>
		<Cyl r={.07} h={.7} p={[0, .35, 0]} c="#5b4030" n={10} />
		<mesh position={[0, 1.05, 0]} material={flat(c)} castShadow><icosahedronGeometry args={[.45, 2]} /></mesh>
		<mesh position={[.2, 1.3, .05]} material={flat(c)} castShadow><icosahedronGeometry args={[.28, 2]} /></mesh>
		<mesh position={[-.18, 1.25, -.08]} material={flat(c)} castShadow><icosahedronGeometry args={[.3, 2]} /></mesh>
	</group>
);
// Words in a colour that all but vanishes on their background (a yellow brand colour behind white or yellow words)
// are written in white or near black instead.
const light = (c: string) => { const k = new THREE.Color(c); return .2126 * k.r + .7152 * k.g + .0722 * k.b + .05; };
export const readable = (bg: string, ink: string) => {
	const ratio = (a: string) => Math.max(light(a), light(bg)) / Math.min(light(a), light(bg));
	return ratio(ink) >= 2.5 ? ink : ratio('#ffffff') > ratio('#14161c') ? '#ffffff' : '#14161c';
};
const texCache = new Map<string, THREE.Texture>();
export const textTex = (text: string, bg: string, ink: string, w = 1024, h = 200, font = 'Anton', area?: number[] | null) => {
	ink = readable(bg, ink);
	const k = [text, bg, ink, w, h, font, area === null ? 'blank' : area ?? ''].join('|');
	if (texCache.has(k)) return texCache.get(k)!;
	const c = document.createElement('canvas'); c.width = w; c.height = h;
	const g = c.getContext('2d')!;
	g.fillStyle = bg; g.fillRect(0, 0, w, h);
	// (only part of the sign is ever in the picture: the words go in that part, or it stays blank)
	if (area === null) text = '';
	const [x0, x1, y0, y1] = area ?? [0, 1, 0, 1], mx = w * (x0 + x1) / 2, my = h * (y0 + y1) / 2;
	w *= x1 - x0; h *= y1 - y0;
	g.fillStyle = ink; g.textAlign = 'center'; g.textBaseline = 'middle';
	// a long single line breaks in two between words; then the size is measured to fit, with a margin
	const words = text.split(' ');
	const lines = text.includes('\n') ? text.split('\n') : text.length > 14 && words.length > 1 && h / w > .35
		? (() => { let best = 1, gap = 1e9; for (let i = 1; i < words.length; i++) { const d = Math.abs(words.slice(0, i).join(' ').length - words.slice(i).join(' ').length); if (d < gap) { gap = d; best = i; } } return [words.slice(0, best).join(' '), words.slice(best).join(' ')]; })()
		: [text];
	let size = Math.min(h * .62 / lines.length, (w * 1.6) / Math.max(...lines.map((l) => l.length), 1));
	g.font = `bold ${Math.round(size)}px ${font}, Impact, sans-serif`;
	const widest = Math.max(...lines.map((l) => g.measureText(l).width), 1);
	if (widest > w * .88) { size *= w * .88 / widest; g.font = `bold ${Math.round(size)}px ${font}, Impact, sans-serif`; }
	lines.forEach((l, i) => g.fillText(l, mx, my + (i - (lines.length - 1) / 2) * size * 1.1 + 4));
	const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; texCache.set(k, t); return t;
};
// A scrolling strip (a ticker): its own copy of the cached text texture, so the scroll position belongs to this
// set alone. Set on the shared texture, it was moved by any other copy of the set on screen at the same moment
// (the next camera angle, mounted a little early): one story's ticker jumped back every third frame.
export const scrollTex = (base: THREE.Texture, at: number) => {
	const t = useMemo(() => { const c = base.clone(); c.wrapS = THREE.RepeatWrapping; c.needsUpdate = true; return c; }, [base]);
	t.offset.x = ((at % 1) + 1) % 1;
	return t;
};
export const Sign: React.FC<{text: string; p: V3; w: number; h: number; bg: string; ink: string; on?: number; area?: number[] | null}> = ({text, p, w, h, bg, ink, on = 1, area}) => (
	<mesh position={p}><planeGeometry args={[w, h]} />
		<meshBasicMaterial map={textTex(text, bg, ink, 1024, Math.round(1024 * h / w), 'Anton', area)} color={new THREE.Color(on, on, on)} /></mesh>
);
export const SKY: Record<string, string> = {day: '#a9d3f0', dusk: '#f2a65a', night: '#141a33', evening: '#3a2a4a'};
// warm: a room indoors. At night a room is lit by its own lamps, not the moon: it keeps nearly its day
// light, warmer (night is what the windows show). Lit like outdoors, one episode's office at
// night was a dark purple room with a black figure against the window.
// Outdoors at night the cast stand under a lamp on the camera's side of the street (people: false where there are
// none): by the moon alone every face was near black.
export const Light: React.FC<{time?: string; k?: number; warm?: boolean; people?: boolean}> = ({time = 'day', k = 1, warm, people = true}) => {
	const moon = time === 'night' && !warm, lamps = !!warm && (time === 'night' || time === 'evening');
	return (
		<>
			<hemisphereLight args={[moon ? '#6f80c9' : lamps ? '#ffe2bd' : warm ? '#fff1dc' : '#eef3ff', moon ? '#1b1530' : '#3b3450', (moon ? 1.1 : lamps ? .9 : .95) * k]} />
			<directionalLight position={[3, 7, 5]} intensity={(moon ? .8 : lamps ? 1.1 : 1.3) * k} color={moon ? '#aab8ff' : lamps ? '#ffd9a8' : time === 'dusk' ? '#ffcc99' : '#fff4e0'}
				castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-.0004} shadow-normalBias={.02} shadow-camera-left={-8} shadow-camera-right={8} shadow-camera-top={8} shadow-camera-bottom={-8} />
			{moon && people ? <pointLight position={[0, 3, 3.6]} intensity={14} distance={9} color="#ffdcb4" /> : null}
		</>
	);
};
export const Floor: React.FC<{c: string; s?: number; kind?: Surf}> = ({c, s = 40, kind}) => (
	<mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow material={kind ? surface(kind, c, s, s) : flat(c)}><planeGeometry args={[s, s]} /></mesh>
);
export const Wall: React.FC<{s: V3; p: V3; c: string; kind?: Surf; shadow?: boolean}> = ({s, p, c, kind, shadow = true}) => (
	<mesh position={p} receiveShadow castShadow={shadow} geometry={rounded(s)}
		material={kind ? surface(kind, c, s[0] > s[2] ? s[0] : s[2], s[1]) : flat(c)} />
);
// fk / wk: the floor's and the walls' surface (wood, tile, carpet, brick, ...)
// front: where the room ends behind the cameras (just past the set's bounds): filming someone who faces into the
// room (the near side of the boardroom table, a counsel table) looked out past the end of the walls into nothing.
// These walls throw no shadow, so the light in the room is what it was.
// stands: where the set's own plants and lamps stand along the back wall (no second one is put inside them)
export const Room: React.FC<{wall: string; floor: string; w?: number; d?: number; h?: number; o?: SetOpts; decor?: number[] | false; stands?: number[]; fk?: Surf; wk?: Surf; front?: number}> = ({wall, floor, w = 12, d = 7, h = 4.2, o, decor = false, stands, fk, wk = 'plaster', front = 6.8}) => (
	<group>
		{decor && o?.variant !== undefined ? <Decor variant={o.variant} back={-d / 2} width={w} avoid={decor} stands={stands} /> : null}
		{[-1, 1].map((s) => <group key={s}>
			<Wall s={[.2, h, front - d / 2]} p={[s * w / 2, h / 2, (front + d / 2) / 2]} c={wall} kind={wk} shadow={false} />
			<D.B s={[.03, .12, front - d / 2]} p={[s * (w / 2 - .115), .06, (front + d / 2) / 2]} c="#efe9df" />
		</group>)}
		<Wall s={[w, h, .2]} p={[0, h / 2, front]} c={wall} kind={wk} shadow={false} />
		<D.B s={[w - .2, .12, .03]} p={[0, .06, front - .115]} c="#efe9df" />
		<Floor c={o?.floor ?? floor} kind={fk} />
		<Wall s={[w, h, .2]} p={[0, h / 2, -d / 2]} c={wall} kind={wk} />
		<Wall s={[.2, h, d]} p={[-w / 2, h / 2, 0]} c={wall} kind={wk} />
		<Wall s={[.2, h, d]} p={[w / 2, h / 2, 0]} c={wall} kind={wk} />
		<D.Trim w={w} d={d} h={h} c="#efe9df" />
	</group>
);
export const Chair: React.FC<{p: V3; r?: number; c?: string}> = ({p, r = 0, c = '#1b1b22'}) => <D.OfficeChair p={p} r={r} c={c} />;
const Monitor: React.FC<{p: V3; r?: number; glowColor?: string}> = ({p, r = 0, glowColor = '#7fc8f8'}) => <D.Monitor p={p} r={r} glowColor={glowColor} />;

export const Skyline: React.FC<{z?: number; n?: number; tower?: boolean; lit?: boolean}> = ({z = -14, n = 26, tower = true, lit = true}) => {
	const blds = useMemo(() => { seed = 11; return Array.from({length: n}, (_, i) => ({x: -13 + i * (27 / n) + rnd() * .3, h: 1.5 + rnd() * 5.5, w: .7 + rnd() * .5, c: ['#27324f', '#2e3b5c', '#222a42'][i % 3], win: Array.from({length: 14}, () => [rnd() - .5, rnd() < .45] as [number, boolean])})); }, [n]);
	return (
		<group position={[0, 0, z]}>
			{blds.map((b, i) => (
				<group key={i} position={[b.x, 0, (i % 3) * .6]}>
					<Box s={[b.w, b.h, b.w]} p={[0, b.h / 2, 0]} c={b.c} />
						<Box s={[b.w + .08, .1, b.w + .08]} p={[0, b.h + .05, 0]} c="#1a2036" />
						{b.h > 4 ? <Box s={[b.w * .6, b.h * .12, b.w * .6]} p={[0, b.h * 1.06 + .1, 0]} c={b.c} /> : null}
						{b.h > 5.5 ? <Box s={[.03, .8, .03]} p={[0, b.h * 1.12 + .5, 0]} c="#888" /> : null}
					{b.win.slice(0, Math.floor(b.h * 2)).map(([x, on], k) => on && lit ? (
						<mesh key={k} position={[x * b.w * .6, .4 + k * .45, b.w / 2 + .01]} material={glow('#ffcf7a')}><planeGeometry args={[.12, .16]} /></mesh>) : null)}
				</group>
			))}
			{tower ? <>
				<Cyl r={.25} h={8.4} p={[3.2, 4.2, .8]} c="#384466" />
				<mesh position={[3.2, 8.7, .8]} material={glow('#7cc4ff')}><icosahedronGeometry args={[.7, 1]} /></mesh>
			</> : null}
		</group>
	);
};

// The view through a window: a city painted flat on the glass (a far skyline in the haze, a
// near one with lit windows, their bases below the sill), so it fills the window exactly and
// nothing of it can stand in the room or show past the frame.
const VIEW: Record<string, [string, string, string, string, number]> = {  // sky top, horizon, far, near, share of windows lit
	day: ['#6fa8dc', '#d6eaf6', '#9fb4c8', '#5d6f86', .08], dusk: ['#c9603a', '#fbc27e', '#c98a70', '#3b3350', .45],
	evening: ['#2a1f40', '#8a5266', '#5a3e5c', '#221a33', .6], night: ['#0a0e22', '#26305a', '#1f2746', '#10142a', .55]};
const views = new Map<string, THREE.CanvasTexture>();
const viewTex = (time: string, w: number, h: number, sd: number) => {
	const k = [time, w, h, sd].join('|');
	if (views.has(k)) return views.get(k)!;
	const [top, hor, far, near, lit] = VIEW[time] ?? VIEW.dusk;
	const W = 1024, H = Math.round(W * h / w), px = W / w;  // px: canvas pixels per metre of window
	const cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d')!;
	let r = sd * 7919 + 13; const rn = () => ((r = (r * 16807) % 2147483647) / 2147483647);
	const sky = g.createLinearGradient(0, 0, 0, H); sky.addColorStop(0, top); sky.addColorStop(1, hor);
	g.fillStyle = sky; g.fillRect(0, 0, W, H);
	if (time === 'dusk' || time === 'day') {  // a low sun behind the towers
		const sx = W * (.2 + rn() * .6), sy = H * .62, sr = .32 * px;
		const halo = g.createRadialGradient(sx, sy, 0, sx, sy, sr * 4); halo.addColorStop(0, time === 'dusk' ? 'rgba(255,236,190,.9)' : 'rgba(255,255,240,.7)'); halo.addColorStop(1, 'rgba(255,236,190,0)');
		g.fillStyle = halo; g.fillRect(0, 0, W, H);
		g.fillStyle = time === 'dusk' ? '#fff1c9' : '#fffbea'; g.beginPath(); g.arc(sx, sy, sr, 0, Math.PI * 2); g.fill();
	}
	if (time === 'night') for (let i = 0; i < 40; i++) { g.fillStyle = `rgba(255,255,255,${.3 + rn() * .5})`; g.fillRect(rn() * W, rn() * H * .45, 2, 2); }
	const layer = (col: string, bw: number, hmin: number, hmax: number, wins: boolean) => {
		for (let x = -rn() * bw * px; x < W;) {
			const bwid = (bw * (.6 + rn() * .8)) * px, top = H * (1 - hmin - rn() * (hmax - hmin));
			g.fillStyle = col; g.fillRect(x, top, bwid, H - top + 2);
			if (rn() < .35) { const iw = bwid * (.4 + rn() * .3); g.fillRect(x + (bwid - iw) / 2, top - .12 * px, iw, .12 * px + 1); }  // a stepped top
			if (rn() < .2) g.fillRect(x + bwid / 2 - 1, top - .35 * px, 2, .35 * px);  // a mast
			if (wins) {
				const ww = .05 * px, wh = .065 * px, gx = .11 * px, gy = .13 * px;
				for (let y = top + gy * .7; y < H; y += gy) for (let wx = x + gx * .6; wx < x + bwid - ww - gx * .3; wx += gx) {
					const on = rn() < lit;
					g.fillStyle = on ? '#ffd88a' : time === 'day' ? 'rgba(220,235,250,.35)' : 'rgba(255,255,255,.05)';
					g.fillRect(wx, y, ww, wh);
				}
			}
			x += bwid + (rn() < .3 ? rn() * .15 * px : 0);
		}
	};
	layer(far, .45, .35, .8, false);
	layer(near, .55, .15, .6, true);
	const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; views.set(k, t); return t;
};
export const WindowView: React.FC<{w: number; h: number; p: V3; time?: string; seed?: number}> = ({w, h, p, time = 'dusk', seed: sd = 1}) => (
	<mesh position={p}><planeGeometry args={[w, h]} /><meshBasicMaterial map={viewTex(time, w, h, sd)} /></mesh>
);

// ---------------------------------------------------------------- the sets

const Office: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={'#1d2236'} />
		<Light warm time={o.time} />
		<Room wall={o.wall ?? '#d9cdb8'} floor="#6b5a4a" o={o} decor={[-2.5, -1.5, -.5, .5, 1.5, 2.5, 3.2, 4.6, -4.6]} fk="wood" />
		<WindowView w={6} h={2.6} p={[0, 2.4, -3.38]} time={o.time ?? 'dusk'} seed={o.variant ?? 1} />
		<D.WindowFrame w={6} h={2.6} p={[0, 2.4, -3.3]} c="#3b3346" panes={4} />
		<group position={[1.6, 0, -1.4]} rotation={[0, Math.PI, 0]}><D.Desk w={2.6} d={1.1} h={.8} c="#4a2f22" /></group>
		<D.B s={[.25, .3, .02]} p={[2.5, .95, -1.55]} c="#2a2420" r={.3} /><mesh position={[2.5, .95, -1.539]} rotation={[0, .3, 0]} material={flat('#c9b48a')}><planeGeometry args={[.2, .25]} /></mesh>
		<D.Cy r={.04} h={.1} p={[.6, .85, -1.3]} c="#f4f4f4" />
		<Chair p={[1.6, 0, -2.35]} /><Monitor p={[1.2, .83, -1.6]} r={Math.PI} />
		{/* on the plain wall right of the window, clear of it and a little off the wall (it overlapped the
		    window at the window's own depth and flickered across a window bar) */}
		{o.screen ? <Sign text={o.screen} p={[4.45, 2.25, -3.3]} w={1.5} h={.95} bg="#ffffff" ink="#2d5fb8" area={o.area} /> : null}
		<D.Plant p={[-4.6, 0, -2.8]} s={1.6} />
		<D.DeskLamp p={[.55, .8, -1.8]} r={Math.PI * .8} />
		<D.PaperStack p={[2.2, .8, -1.15]} r={.2} n={7} /><D.Binders p={[2.75, .8, -1.0]} r={Math.PI / 2} n={4} seed={o.variant ?? 2} />
		<D.DeskPhone p={[1.0, .8, -1.05]} r={Math.PI + .3} />
		<D.FilingCabinet p={[4.3, 0, -3.08]} /><D.FilingCabinet p={[4.8, 0, -3.08]} drawers={3} c="#6b7380" />
		<D.Printer p={[5.4, 0, -2.9]} r={-Math.PI / 2} />
		<D.WallClock p={[4.55, 3.2, -3.4]} t={t} />
		<D.Vent p={[-4.4, 3.7, -3.4]} />
		<D.Radiator p={[-1.6, 0, -3.32]} w={1.2} />
		<D.Bookshelf p={[5.75, 0, -.6]} r={-Math.PI / 2} w={1.4} h={2.1} seed={(o.variant ?? 0) + 1} />
		<D.Whiteboard p={[-5.9, 1.55, -.4]} r={Math.PI / 2} seed={(o.variant ?? 0) + 3} />
		<D.WaterCooler p={[-5.45, 0, 1.6]} r={Math.PI / 2} />
		<D.CoatRack p={[5.3, 0, 1.6]} coat={['#3a3346', '#6b4a30', '#2a3a5a'][(o.variant ?? 0) % 3]} />
		{[-2.6, 0, 2.6].map((x) => <D.CeilingLight key={x} p={[x, 4.12, .2]} />)}
	</group>
);

// (a screen or sign the script gives no words stays blank or generic, never a claim: a repair that took a screen's
// words out left 'Q3 RESULTS' behind one episode's spring 2020 meeting)
const Boardroom: SetDef['C'] = ({o}) => (
	<group>
		<Bg c={'#161a28'} />
		<Light warm time={o.time} />
		<Room wall={o.wall ?? '#4a5070'} floor="#2b2f3d" o={o} decor={[-1.6, -1.2, 0, 1.2, 1.6]} stands={[-4, 4]} fk="carpet" />
		<pointLight position={[0, 3.4, -.4]} intensity={9} distance={9} color="#fff0dc" />
		<group position={[0, 0, -.9]}><D.Table w={4.4} d={1.4} h={.78} c="#5a3a26" /></group>
		{[-1.5, -.5, .5, 1.5].map((x) => <group key={`g${x}`}><D.Cy r={.035} r2={.03} h={.14} p={[x + .3, .85, -1.25]} c="#cfe3ef" /><D.B s={[.21, .005, .29]} p={[x, .785, -1.3]} c="#f4f1ea" /></group>)}
		{[-1.5, -.5, .5, 1.5].map((x) => <Chair key={x} p={[x, 0, -1.9]} />)}
		{[-1.5, -.5, .5, 1.5].map((x) => <Chair key={-x} p={[x, 0, .1]} r={Math.PI} />)}
		<Box s={[3.2, 1.7, .08]} p={[0, 2.3, -3.35]} c="#0d1020" />
		<Sign text={o.screen ?? ''} p={[0, 2.3, -3.3]} w={3} h={1.55} bg="#0f1830" ink={o.accent ?? '#ffd23f'} area={o.area} />
		{[-4, 4].map((x) => <D.Plant key={x} p={[x, 0, -2.8]} s={1.5} />)}
		<group position={[0, 0, -3.15]}><D.Counter w={3.4} h={.75} d={.45} c="#3a2618" top="#2a1a10" /></group>
		<D.Cy r={.07} r2={.06} h={.24} p={[-1.2, .87, -3.15]} c="#cfe3ef" />
		{[-.95, -.8].map((x) => <D.Cy key={x} r={.035} r2={.03} h={.12} p={[x, .81, -3.12]} c="#cfe3ef" />)}
		{[-1.4, 0, 1.4].map((x) => <D.Pendant key={x} p={[x, 4.2, -.9]} drop={.55} kind="bowl" c="#22252f" light={x === 0 ? 0 : 2} />)}
		{[-1.5, .5].map((x) => <D.Laptop key={x} p={[x, .78, -.45]} glow="#9fc6f0" />)}
		<D.Cy r={.13} r2={.15} h={.035} p={[0, .8, -.9]} c="#22252f" />
		<D.Frame p={[-5.9, 2.0, -1.2]} r={Math.PI / 2} w={1.3} h={.9} art="#c49a3a" seed={(o.variant ?? 0) + 5} />
		<D.Whiteboard p={[5.9, 1.55, .6]} r={-Math.PI / 2} seed={(o.variant ?? 0) + 7} />
		<D.WallClock p={[5.9, 3.1, -1.8]} r={-Math.PI / 2} />
	</group>
);

const Store: SetDef['C'] = ({o}) => {
	const pal = o.products ?? ['#e63946', '#f4a261', '#2a9d8f', '#e9c46a', '#8d99ae', '#457b9d'];
	// what it sells: groceries only when the story says so (a department store had fridges marked DAIRY)
	const wear = o.goods === 'clothing', food = o.goods === 'grocery';
	const [over, left, right] = wear ? [['WOMEN', 'MEN'], 'SHOES', 'HOME'] : food ? [['AISLE 1', 'AISLE 2'], 'FRESH', 'DAIRY'] : [['AISLE 1', 'AISLE 2'], 'NEW IN', 'CLEARANCE'];
	return (
		<group>
			<Bg c={'#1a1d2a'} />
			<Light warm />
			<Room wall={o.wall ?? '#e9e4da'} floor="#cfc7b8" w={14} d={9} o={o} fk="tile" front={7.3} />
			{[-3.6, -1.2, 3.6].map((x, k) => (
				<group key={x} position={[x, 0, -1.6]}>
					{wear ? [-.92, .92].map((z, n) => <group key={z} position={[0, 0, z]} rotation={[0, Math.PI / 2, 0]}><D.ClothesRack w={1.6} colors={pal} seed={k * 2 + n + 1} /></group>)
						: <D.ShelfUnit len={3.6} rows={4} colors={pal} seed={k + 1} />}
				</group>
			))}
			<group position={[1.6, 0, 1.2]}><D.Counter w={1.6} h={.95} c={o.accent ?? '#1b3f99'} /><group position={[.3, .95, 0]} rotation={[0, Math.PI, 0]}><D.Register /></group></group>
			<Sign text={o.sign ?? 'STORE'} p={[0, 3.3, -4.38]} w={6} h={1} bg={o.accent ?? '#1b3f99'} ink={o.signColor ?? '#ffd23f'} area={o.area} />
			{[-5.3, 5.3].map((x, k) => food ? <D.Fridge key={x} p={[x, 0, -4.05]} doors={3} seed={k + 1} />
				: <group key={x} position={[x, 0, -4.1]}><D.WallBay w={2.18} colors={pal} seed={k + 5} hang={wear && k === 1} shoes={wear && k === 0} /></group>)}
			{/* (none over the middle shelf: it hung in front of the store's own name) */}
			{[-3.6, 3.6].map((x, k) => <group key={`a${x}`}>
				<D.Seg a={[x - .4, 4.2, -1.6]} b={[x - .4, 3.4, -1.6]} /><D.Seg a={[x + .4, 4.2, -1.6]} b={[x + .4, 3.4, -1.6]} />
				<Sign text={over[k]} p={[x, 3.25, -1.6]} w={1.2} h={.32} bg={o.accent ?? '#1b3f99'} ink="#ffffff" />
			</group>)}
			{wear ? [[1.0, 0], [1.65, 3]].map(([x, k]) => <group key={x} position={[x, 0, -3.95]}><D.Mannequin c={pal[k % pal.length]} c2={pal[(k + 5) % pal.length]} /></group>) : [0, 1, 2, 3].map((k) => <group key={`b${k}`}><D.B s={[.46, .07, .32]} p={[.5, .035 + k * .09, 2.0]} c="#c1272d" rough={.4} /><D.B s={[.47, .02, .33]} p={[.5, .08 + k * .09, 2.0]} c="#a01f25" rough={.4} /></group>)}
			{wear ? null : <><D.B s={[.42, .01, .28]} p={[.5, .36, 2.0]} c="#3a0f12" />
				<D.Cy r={.012} h={.3} p={[.5, .55, 1.86]} rot={[0, 0, Math.PI / 2]} c="#22252f" n={6} /></>}
			<D.SecurityCam p={[-6.9, 3.5, -3.2]} r={Math.PI / 2} />
			<D.ExitSign p={[6.9, 3.2, 1]} r={-Math.PI / 2} />
			<D.Plant p={[-.2, 0, -4.0]} s={1.4} />
			{[-3, 0, 3].map((x) => <mesh key={x} position={[x, 4.1, -1]} material={glow('#fff6dc')}><primitive object={rounded([1.4, .05, .4])} attach="geometry" /></mesh>)}
			{[-3, 0, 3].map((x) => <mesh key={`f${x}`} position={[x, 4.1, 2.2]} material={glow('#fff6dc')}><primitive object={rounded([1.4, .05, .4])} attach="geometry" /></mesh>)}
			{/* a store that's been dressed (episode 7's was three shelves and a counter): endcaps of
			    stacked deals on the outer aisles, department signs over the fridges, posters on the side
			    walls, a display table by the door, carts waiting in a corral, a mat at the till */}
			{[-3.6, 3.6].map((x, k) => <group key={`e${x}`} position={[x, 0, .5]}>
				<D.B s={[1.0, .12, .5]} p={[0, .06, 0]} c="#3a3d45" />
				{wear ? [-.3, 0, .3].map((dx, n) => <group key={n} position={[dx, .12, 0]}><D.Folded n={7} colors={pal} seed={n + k * 3 + 1} /></group>) : [0, 1, 2].map((r) => [-.3, 0, .3].map((dx, n) => <D.B key={`${r}${n}`} s={[.27, .28, .4]} p={[dx, .27 + r * .29, 0]} c={pal[(r * 3 + n + k * 2) % pal.length]} rough={.5} />))}
				<D.B s={[.04, .9, .04]} p={[0, 1.3, -.15]} c="#8a8f99" />
				<Sign text={k ? 'DEALS' : 'SAVE'} p={[0, 1.6, -.12]} w={.9} h={.32} bg="#e63946" ink="#ffffff" />
			</group>)}
			<Sign text={left} p={[-5.3, 2.75, -4.38]} w={2} h={.4} bg="#2a9d8f" ink="#ffffff" />
			<Sign text={right} p={[5.3, 2.75, -4.38]} w={2} h={.4} bg="#457b9d" ink="#ffffff" />
			{[[-6.88, -1, Math.PI / 2, 3], [-6.88, 1.6, Math.PI / 2, 4], [6.88, -1.4, -Math.PI / 2, 5]].map(([x, z, r, sd]) => <D.Frame key={`p${z}`} p={[x, 2.1, z]} r={r} w={1.1} h={1.4} c="#1b1b22" art={o.accent ?? '#e9c46a'} seed={sd} />)}
			<group position={[-5.3, 0, 1.8]}>
				<D.Table w={1.3} d={.8} h={.8} c="#d8cfc0" leg="#8a8f99" />
				{wear ? [-.4, 0, .4].map((x, n) => <group key={n} position={[x, .8, .05]}><D.Folded n={4 - n % 2} colors={pal} seed={n + 11} /></group>) : [[-.35, -.15], [0, .1], [.35, -.1], [-.15, .2], [.25, .22]].map(([x, z], n) => <D.B key={n} s={[.24, .18 + (n % 2) * .08, .18]} p={[x, .89 + (n % 2) * .04, z]} c={pal[(n + 3) % pal.length]} rough={.5} />)}
				<Sign text="NEW" p={[0, 1.45, -.3]} w={.7} h={.28} bg={o.accent ?? '#1b3f99'} ink={o.signColor ?? '#ffd23f'} />
				<D.B s={[.03, .4, .03]} p={[0, 1.15, -.3]} c="#8a8f99" />
			</group>
			{wear ? null : [0, 1, 2].map((k) => <group key={`k${k}`} position={[6.1, 0, 2.2 + k * .28]} rotation={[0, Math.PI / 2, 0]}><Prop p={{type: 'cart', pos: [0, 0]}} t={0} /></group>)}
			<D.B s={[2, .012, 1]} p={[1.6, .006, 2.05]} c="#2a2c33" />
		</group>
	);
};

const AisleSet: SetDef['C'] = ({o, t}) => {
	const lights = kf(o.lit, t, 1);
	const tapes = useMemo(() => { seed = 21; const pal = o.products ?? ['#e63946', '#f4a261', '#2a9d8f', '#e9c46a', '#8d99ae', '#f1faee', '#457b9d', '#d62828', '#6a4c93']; return Array.from({length: 480}, () => pal[Math.floor(rnd() * pal.length)]); }, [o.products]);
	const ref = React.useRef<THREE.InstancedMesh>(null);
	React.useLayoutEffect(() => {
		const mesh = ref.current!; const m = new THREE.Matrix4(); let k = 0;
		for (const side of [-1, 1]) for (let row = 0; row < 4; row++) for (let n = 0; n < 60; n++) {
			m.makeTranslation(side * 1.45, .45 + row * .42, 2 - n * .2); mesh.setMatrixAt(k, m); mesh.setColorAt(k, new THREE.Color(tapes[k])); k++;
		}
		mesh.instanceMatrix.needsUpdate = true; if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
	}, [tapes]);
	return (
		<group>
			<Bg c={'#0b0d16'} />
			<hemisphereLight args={['#fff6e0', '#1b2340', .25 + .75 * lights]} />
			<mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, -3]} receiveShadow material={flat(o.wall ?? '#24356b')}><planeGeometry args={[6, 16]} /></mesh>
			{[-1, 1].map((s) => <Box key={s} s={[.3, 1.9, 12.4]} p={[s * 1.7, .95, -4]} c={o.accent ?? '#1b3f99'} />)}
			<instancedMesh ref={ref} args={[undefined, undefined, 480]}><primitive object={rounded([.12, .3, .16])} attach="geometry" /><meshStandardMaterial roughness={.72} /></instancedMesh>
			{[0, 1, 2, 3, 4].map((n) => {
				const on = Math.min(1, Math.max(0, lights * 5 - (4 - n)));
				return (
					<group key={n} position={[0, 2.6, 1 - n * 2.4]}>
						<mesh material={flat('#ffffff', on > .5 ? '#fff4d6' : '#222222')}><primitive object={rounded([1, .05, .5])} attach="geometry" /></mesh>
						<pointLight position={[0, -.2, 0]} intensity={4 * on} distance={4} color="#fff0c8" />
					</group>
				);
			})}
		</group>
	);
};

const Street: SetDef['C'] = ({o}) => {
	const night = (o.time ?? 'night') === 'night', road = o.road !== false;
	return (
		<group>
			<Bg c={SKY[o.time ?? 'night']} />
			<Fog c={SKY[o.time ?? 'night']} near={10} far={30} />
			<Light time={o.time ?? 'night'} />
			<Floor c={night ? '#2a3047' : '#8a8f99'} s={60} />
			{/* pavement where the cast stands (with its kerb), the road behind it, pavement beyond */}
			<Box s={[60, .02, 6.4]} p={[0, .011, .6]} c={night ? '#3a4058' : '#a3a6ad'} />
			<Box s={[60, .1, .14]} p={[0, .05, -2.66]} c={night ? '#4a5068' : '#c4c6cb'} />
			{road ? <>
				<Box s={[60, .02, 2.6]} p={[0, .01, -3.9]} c={night ? '#1d2235' : '#4a4f5a'} />
				{[-6, -3.5, -1, 1.5, 4, 6.5].map((x) => <Box key={x} s={[.9, .021, .12]} p={[x, .02, -3.9]} c="#c9b46a" />)}
			</> : null}
			{o.skyline === false ? null : [-5, 5].map((x) => (
				<group key={x} position={[x, 0, -2.5]} rotation={[0, Math.PI, 0]}>
					<D.StreetLamp on={night} />
					{night ? <pointLight position={[0, 2.8, .66]} intensity={7} distance={7} color="#ffbf6b" /> : null}
				</group>
			))}
			{road ? <>
				<D.ShopRow z={-7.9} night={night} seed={(o.variant ?? 0) + 4} />
				{Array.from({length: 7}, (_, i) => <Box key={`z${i}`} s={[.35, .022, 2.2]} p={[-8.6 + i * .6, .021, -3.9]} c="#d9d9d9" />)}
				<D.Hydrant p={[-1.5, .12, -5.6]} />
				<D.Mailbox p={[3.2, .12, -5.65]} />
				<D.BusShelter p={[-5.6, .12, -6.1]} ad={o.accent ?? '#e9c46a'} />
				<D.BikeRack p={[5.6, .12, -5.8]} bike="#c1272d" />
				{[-.4, 1.4].map((x) => <D.ParkingMeter key={x} p={[x, .12, -5.45]} r={Math.PI} />)}
				{[7.6, 8.4].map((x) => <D.Bollard key={x} p={[x, .12, -5.45]} />)}
			</> : null}
			{o.skyline === false ? null : <><Tree p={[-3, 0, -2.55]} /><Tree p={[2.4, 0, -2.55]} s={1.2} /><Tree p={[6.5, 0, -2.55]} s={.9} /></>}
			{o.skyline === false ? null : <Skyline tower={o.sign === undefined && road} lit={(o.time ?? 'night') !== 'day'} />}
		</group>
	);
};

const Storefront: SetDef['C'] = ({o, t}) => {
	const on = kf(o.lit, t, 1);
	return (
		<group>
			{/* the store is one shop in a street of them (the neighbours either side, flats above it),
			    not a box alone in front of a far skyline (episode 7) */}
			<Street o={{time: o.time ?? 'night', road: false, skyline: false}} t={t} />
			<D.ShopRow z={-2.45} night={(o.time ?? 'night') !== 'day'} seed={(o.variant ?? 0) + 7} gap={3.5} pavement={false} />
			<Box s={[7, 2.8, 2.5]} p={[0, 1.4, -3.2]} c={o.wall ?? '#2b3350'} />
			<Box s={[7, 3.6, 2.5]} p={[0, 4.6, -3.2]} c={o.upper ?? '#6b5a52'} />
			<Box s={[7.1, .2, 2.6]} p={[0, 6.45, -3.2]} c="#2a2c33" />
			{[3.7, 5.2].map((y) => [-2.4, -.8, .8, 2.4].map((x, k) => <mesh key={`${y}${x}`} position={[x, y, -1.94]} material={glow((o.time ?? 'night') !== 'day' && (k + y) % 3 < 2 ? '#ffd9a0' : '#1c2433')}><planeGeometry args={[.8, .95]} /></mesh>))}
			<mesh position={[-.6, 1.1, -1.94]} material={flat('#000000', '#33467a')}><planeGeometry args={[4.2, 1.5]} /></mesh>
			<D.WindowFrame w={4.2} h={1.5} p={[-.6, 1.1, -1.91]} c="#d8d2c4" panes={3} />
			<D.B s={[1.0, 1.9, .06]} p={[2.3, .95, -1.94]} c="#1c2230" /><D.B s={[.06, .2, .04]} p={[1.95, 1.0, -1.89]} c="#c9ccd2" />
			<D.B s={[1.2, 2.05, .1]} p={[2.3, 1.0, -1.97]} c="#d8d2c4" />
			<D.B s={[6.2, .05, .7]} p={[0, 1.98, -1.62]} c={o.accent ?? '#123a9c'} rx={.32} />
			{[-.6, .6, -1.8, 1.8].map((x) => <D.Cy key={x} r={.06} h={.2} p={[x - .6, .45, -2.05]} c={['#e63946', '#e9c46a', '#2a9d8f', '#f4a261'][Math.abs(Math.round(x * 2)) % 4]} />)}
			<D.Plant p={[-3.2, 0, -1.75]} s={1.2} /><D.Plant p={[3.2, 0, -1.75]} s={1.2} />
			{[-6.9, 6.9].map((x) => <group key={x} position={[x, 0, -1.7]}>
				<D.StreetLamp on={(o.time ?? 'night') === 'night'} />
				{(o.time ?? 'night') === 'night' ? <pointLight position={[0, 2.8, .66]} intensity={7} distance={7} color="#ffbf6b" /> : null}
			</group>)}
			<Sign text={o.sign ?? 'STORE'} p={[0, 2.35, -1.93]} w={5} h={1} bg={o.accent ?? '#123a9c'} ink={o.signColor ?? '#ffd23f'} on={on} area={o.area} />
		</group>
	);
};

const Warehouse: SetDef['C'] = ({t}) => (
	<group>
		<Bg c={'#1c1f26'} />
		<Light k={.9} />
		<Room wall="#6d6a63" floor="#8a8781" w={16} d={10} h={6} front={8.3} fk="concrete" wk="metal" />
		{[-4.5, -1.5, 1.5, 4.5].map((x) => (
			<group key={x} position={[x, 0, -3]}>
				<D.RackBay w={2.4} levels={3} fill={.9} />
			</group>
		))}
		<group position={[2.6, 0, .8]} rotation={[0, -.6, 0]}>
			<D.Forklift />
		</group>
		<D.FloorStripe p={[0, 0, -1.55]} len={13} w={.12} />
		{[-6.4, 6.4].map((x) => <D.FloorStripe key={x} p={[x, 0, .8]} len={5} r={Math.PI / 2} hazard w={.18} />)}
		<D.Pallet p={[-6.3, 0, -.2]} load="#c49a64" h={1.0} r={.1} /><D.Pallet p={[-6.3, 0, 1.4]} load="#cdb48a" h={.7} r={-.05} />
		<D.Pallet p={[-4.9, 0, 1.3]} r={.3} />
		{[[6.2, .2, '#1d4e89'], [6.8, .6, '#1d4e89'], [6.4, 1.0, '#c1272d']].map(([x, z, c], i) => <D.Barrel key={i} p={[x as number, 0, z as number]} c={c as string} />)}
		{[[5, 2.2], [5.6, 2.6]].map(([x, z]) => <D.Cone key={x} p={[x, 0, z]} />)}
		{[-4.5, 0, 4.5].map((x) => <D.Pendant key={x} p={[x, 6, -1]} drop={.8} kind="bowl" c="#3a3d45" glow="#fff1d0" light={3} />)}
		<D.Pipe p={[0, 5.1, -4.75]} len={15} c="#8a4a2a" />
		<D.Duct p={[0, 5.3, 1.5]} len={14} />
		{/* a roll-up dock door on the right wall */}
		<group position={[7.88, 0, 1]} rotation={[0, -Math.PI / 2, 0]}>
			<D.B s={[3.2, 3.6, .05]} p={[0, 1.8, 0]} c="#9aa0aa" rough={.45} />
			{Array.from({length: 14}, (_, i) => <D.B key={i} s={[3.2, .02, .07]} p={[0, .2 + i * .25, .01]} c="#7a8088" />)}
			<D.B s={[3.5, .2, .2]} p={[0, 3.75, .05]} c="#e9c46a" />
		</group>
		<D.Extinguisher p={[-7.88, 0, -1.5]} r={Math.PI / 2} />
		<D.ExitSign p={[-7.88, 3, 1.5]} r={Math.PI / 2} />
		<D.SecurityCam p={[7.88, 4.6, -4]} r={-Math.PI / 2} />
		<D.WallClock p={[0, 4.6, -4.9]} t={t} s={1.6} />
	</group>
);

// the factory belt: 12 boxes a metre apart riding +x at .8 m/s through a 12 m loop. The tunnels' mouths
// are at x = ±BELT_MOUTH; a box (half a metre long) is drawn only while |x| < BELT_HIDE, which is past the
// mouth by more than half a box, so it appears and vanishes only inside a tunnel.
const BELT_MOUTH = 4.75, BELT_HIDE = 5.35;
export const BELT_BOXES = (t: number) => Array.from({length: 12}, (_, i) => ((i * 1.0 + t * .8) % 12) - 6);
// the curtain strips' tilt at a mouth: a strip is pushed up by the front of a box going through, rides on
// its top, and drops back once its back edge has passed the strip's tip
export const curtain = (xs: number[], mouth: number) => {
	const L = .45, top = 1.33;
	let a = 0;
	for (const x of xs) {
		const d = x - mouth;
		let k = 0;
		if (d > -.25 && d <= .19) k = Math.asin(Math.min(1, (d + .25) / L));
		else if (d > .19 && d - .25 < L * Math.sin(top)) k = top;
		else if (d - .25 >= L * Math.sin(top)) k = top * Math.max(0, 1 - (d - .25 - L * Math.sin(top)) / .2);
		a = Math.max(a, Math.min(top, k));
	}
	return Array.from({length: 6}, () => a);
};

const Factory: SetDef['C'] = ({t}) => (
	<group>
		<Bg c={'#1a1c22'} />
		<Light k={.85} />
		<Room wall="#4b5058" floor="#5a5d63" w={16} d={10} h={6} front={8.3} fk="concrete" wk="metal" />
		<group position={[0, 0, -1.6]}><D.Conveyor len={11.6} /></group>
		{/* boxes ride out of the left tunnel and into the right one: each is only drawn while it is wholly
		    inside the belt's span, and it is out of sight behind a tunnel's walls and curtain at both ends */}
		{BELT_BOXES(t).map((x, i) => Math.abs(x) < BELT_HIDE ? <Box key={i} s={[.5, .36, .5]} p={[x, .96, -1.6]} c="#c49a64" /> : null)}
		{[-1, 1].map((side) => (
			<group key={side} position={[0, 0, -1.6]}>
				<D.ConveyorTunnel mouth={side * BELT_MOUTH} side={side} swing={curtain(BELT_BOXES(t), side * BELT_MOUTH)} />
			</group>
		))}
		{[-3, 2].map((x) => (
			<group key={x} position={[x, 0, -3.2]}>
				<D.Machine />
			</group>
		))}
		<D.RobotArm p={[-.6, 0, -2.75]} t={t} /><D.RobotArm p={[3.5, 0, -2.75]} t={t + 1.7} c="#e9c46a" />
		{[-1.05, -2.15].map((z) => <D.FloorStripe key={z} p={[0, 0, z]} len={9.6} hazard w={.16} />)}
		<D.ControlPanel p={[6.4, 0, -.9]} r={-Math.PI / 2} t={t} />
		{[-6.5, 6.5].map((x) => [-4.6, 1.5].map((z) => <D.IBeam key={`${x}${z}`} p={[x, 0, z]} h={6} />))}
		<D.Duct p={[0, 5.2, .5]} len={14} />
		<D.Pipe p={[0, 4.6, -4.75]} len={15} c="#2a6b4f" /><D.Pipe p={[0, 4.25, -4.75]} len={15} c="#8a4a2a" />
		<D.Pallet p={[-6.6, 0, -.2]} load="#c49a64" h={.8} /><D.Pallet p={[-6.6, 0, 1.2]} load="#c49a64" h={.5} r={.08} />
		{[[6.2, 1.4, '#e9c46a'], [6.7, 1.0, '#e9c46a']].map(([x, z, c], i) => <D.Barrel key={i} p={[x as number, 0, z as number]} c={c as string} />)}
		<D.Extinguisher p={[-7.88, 0, -2]} r={Math.PI / 2} />
		<D.ExitSign p={[0, 4.2, -4.9]} />
		{[-4, 0, 4].map((x) => <mesh key={x} position={[x, 5.2, -1]} material={glow('#fff6dc')}><primitive object={rounded([1.4, .05, .4])} attach="geometry" /></mesh>)}
	</group>
);

const TradingFloor: SetDef['C'] = ({o, t}) => {
	const tick = scrollTex(textTex(o.ticker ?? 'LIVE MARKET DATA   TRADING FLOOR   STOCKS   BONDS   ', '#05070d', '#ff5a5a', 2048, 120, 'Inter'), t * .05);
	return (
		<group>
			<Bg c={'#0d1018'} />
			<Light k={.8} />
			<Room wall="#1f2433" floor="#2a2e38" w={16} d={10} h={5} front={8.3} fk="carpet" />
			{[-2.6, 0, 2.6].map((z, row) => [-4, -2, 0, 2, 4].map((x, k) => (
				<group key={`${row}${k}`} position={[x, 0, z - 1.2]}>
					<D.Desk w={1.7} d={.8} h={.8} c="#3a3f4f" side={k % 2 ? 1 : -1} />
					<Monitor p={[-.35, .8, -.2]} glowColor={(row + k) % 3 ? '#ff5a5a' : '#3ddc84'} />
					<Monitor p={[.35, .8, -.2]} glowColor={(row * 2 + k) % 3 ? '#3ddc84' : '#ff5a5a'} />
					{(row + k) % 2 ? <D.DeskPhone p={[.6, .8, .15]} r={-.3} /> : <D.PaperStack p={[.55, .8, .15]} r={.3} n={4} />}
					{(row * 3 + k) % 4 === 1 ? <D.Mug p={[-.65, .8, .2]} c={['#c1272d', '#f4f4f4', '#1d4e89'][k % 3]} /> : null}
				</group>
			)))}
			<mesh position={[0, 3.6, -4.88]}><planeGeometry args={[14, .7]} /><meshBasicMaterial map={tick} /></mesh>
			{[-1, 1].map((sx) => [-1.6, 1.6].map((z, j) => <D.Screen key={`${sx}${z}`} p={[sx * 7.9, 2.6, z]} r={-sx * Math.PI / 2} w={2.6} h={1.5} map={chartTex(j * 2 + (sx > 0 ? 1 : 0), j === 0 || sx < 0)} />))}
			{['NEW YORK', 'LONDON', 'TOKYO'].map((c, i) => <group key={c}>
				<D.WallClock p={[-3 + i * 3, 4.45, -4.9]} t={t + i * 3600} s={.9} />
				<Sign text={c} p={[-3 + i * 3, 4.05, -4.88]} w={.9} h={.16} bg="#1f2433" ink="#cfd6e6" />
			</group>)}
			{[-4, 0, 4].map((x) => <D.CeilingLight key={x} p={[x, 4.92, 0]} w={2} d={.5} />)}
			{o.screen ? <Sign text={o.screen} p={[0, 2.4, -4.88]} w={4} h={1.4} bg="#0f1830" ink={o.accent ?? '#ff5a5a'} area={o.area} /> : null}
		</group>
	);
};

const Home: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={'#1d1a24'} />
		<Light warm time={o.time ?? 'night'} k={1.15} />
		<pointLight position={[-.4, 2.9, .9]} intensity={6} distance={7} color="#ffe2b8" />   {/* (up by the ceiling: at head height it burnt out the face of whoever stood at the centre mark) */}
		<Room wall={o.wall ?? '#b89f87'} floor="#7a5c44" o={o} decor={[1.6, 2.3, -.4, -1.2, .4, -4.5]} fk="wood" />
		<group position={[-.4, 0, -1.4]}><D.Sofa c="#5a6b8c" w={2.5} /></group>
		<D.B s={[3.2, .01, 2.2]} p={[-.4, .006, -.2]} c="#8a5a4a" rough={1} />
		<group position={[-.4, 0, 1.1]}><D.Table w={1.4} d={.55} h={.42} c="#3a2a1e" leg="#2a1e14" /></group>
		<D.Cy r={.05} h={.1} p={[-.7, .47, 1.1]} c="#f4f4f4" /><D.B s={[.3, .02, .22]} p={[-.1, .43, 1.12]} c="#c1272d" r={.3} />
		<D.B s={[1.8, .45, .4]} p={[-.4, .23, 2.06]} c="#2a1e14" />
		<Box s={[1.8, 1.0, .06]} p={[-.4, 1.0, 2.0]} c="#111" r={Math.PI} />
		<mesh position={[-.4, 1.0, 1.96]} rotation={[0, Math.PI, 0]} material={glow(o.accent ?? '#5b8cff')}><planeGeometry args={[1.7, .92]} /></mesh>
		<pointLight position={[-.4, 1.1, 1.6]} intensity={3 * (.75 + .25 * Math.sin(t * 6.1) * Math.sin(t * 2.3))} distance={4} color={o.accent ?? '#5b8cff'} />
		<group position={[2.6, 0, -2.4]}><Cyl r={.03} h={1.6} p={[0, .8, 0]} c="#333" /><mesh position={[0, 1.7, 0]} material={glow('#ffcf8a')}><coneGeometry args={[.3, .35, 6]} /></mesh><pointLight position={[0, 1.5, .3]} intensity={3} distance={5} color="#ffcf8a" /></group>
		<WindowView w={1.6} h={1.3} p={[1.6, 2.2, -3.38]} time={o.time ?? 'night'} seed={(o.variant ?? 0) + 5} />
		<D.WindowFrame w={1.6} h={1.3} p={[1.6, 2.2, -3.33]} c="#e8e2d6" panes={2} />
		{[-1, 1].map((sx) => <D.Curtain key={sx} p={[1.6 + sx * 1.05, 1.0, -3.42]} w={.45} h={2.0} c="#8c5a4a" />)}
		{[[-1.2, 2.1, .5, .62, '#5a8cb8'], [-.4, 2.25, .7, .5, '#c49a3a'], [.4, 2.05, .45, .55, '#2a6b4f']].map(([x, y, w, h, c], i) => <D.Frame key={i} p={[x as number, y as number, -3.4]} w={w as number} h={h as number} art={c as string} seed={i + (o.variant ?? 0)} />)}
		<D.Bookshelf p={[-4.5, 0, -3.25]} w={1.5} h={2.2} seed={(o.variant ?? 0) + 9} />
		<group position={[-2.1, 0, -1.4]}><D.Table w={.5} d={.5} h={.55} c="#3a2a1e" leg="#2a1e14" /></group>
		<D.Cy r={.09} r2={.12} h={.25} p={[-2.1, .67, -1.45]} c="#e9e4da" />
		<mesh position={[-2.1, .9, -1.45]} material={flat('#f4e7c0', '#5a4520')}><cylinderGeometry args={[.12, .18, .2, 16, 1, true]} /></mesh>
		<pointLight position={[-2.1, .85, -1.3]} intensity={1.2} distance={2.5} color="#ffd9a0" />
		{/* (leaning on the back cushions, whose faces are at z -1.59: half inside them, they came through the couch) */}
		{[-1.3, .5].map((x, i) => <D.B key={x} s={[.36, .34, .12]} p={[x, .725, -1.47]} c={['#c49a3a', '#8c2f39'][i]} rough={1} rx={-.16} rz={i ? .08 : -.08} />)}
		{/* a throw over the right arm (a flat board went through it) */}
		<D.B s={[.31, .035, .42]} p={[.73, .787, -1.2]} c="#d9cdb8" rough={1} /><D.B s={[.03, .36, .42]} p={[.875, .62, -1.2]} c="#d9cdb8" rough={1} /><D.B s={[.03, .22, .42]} p={[.585, .69, -1.2]} c="#d9cdb8" rough={1} />
		<D.Binders p={[-.25, .45, 1.05]} r={Math.PI / 2} n={2} seed={4} />
		<D.Plant p={[-5.1, 0, 2.4]} s={1.5} c="#2f6b4f" />
		<group position={[-4.2, 0, .9]}><D.Table w={1.1} d={.8} h={.75} /></group>
		{[-1, 1].map((s) => <D.SideChair key={s} p={[-4.2, 0, .9 + s * .6]} r={s > 0 ? Math.PI : 0} c="#4a2f22" />)}
		<D.Cy r={.1} r2={.07} h={.12} p={[-4.2, .81, .9]} c="#e9e4da" />
		<D.WallClock p={[-5.9, 2.7, -1.2]} r={Math.PI / 2} t={t} />
		<D.Radiator p={[1.6, 0, -3.32]} w={1.2} />
	</group>
);

// A downtown from the air, model-sized: a grid of blocks on streets, each block built up with a few
// buildings of their own kind (glass towers with crowns, brick mid-rises with water tanks, low shops,
// a park), windows on every face that light up at night, street lights and traffic. (Episode 7's
// city was a field of plain rounded blocks, and black at night.)
const CITY_BAY = .3, CITY_FLOOR = .35, CITY_TILE: [number, number] = [8, 8];
const cityTex = new Map<string, [THREE.CanvasTexture, THREE.CanvasTexture]>();
// one wall's worth of windows (8 bays by 8 floors), painted in the building's own colour; and its
// glow: the windows lit at night (a share of them, at random)
const facade = (wall: string, glassC: string, kind: string, lit: number) => {
	const k = [wall, glassC, kind, lit].join('|');
	if (cityTex.has(k)) return cityTex.get(k)!;
	const [nx, ny] = CITY_TILE, cw = 32, ch = 36, W = nx * cw, H = ny * ch;
	const a = document.createElement('canvas'), b = document.createElement('canvas'); a.width = b.width = W; a.height = b.height = H;
	const g = a.getContext('2d')!, e = b.getContext('2d')!;
	g.fillStyle = wall; g.fillRect(0, 0, W, H); e.fillStyle = '#000'; e.fillRect(0, 0, W, H);
	let r = 97 + kind.length * 13 + Math.round(lit * 100); const rn = () => ((r = (r * 16807) % 2147483647) / 2147483647);
	for (let y = 0; y < ny; y++) for (let x = 0; x < nx; x++) {
		const [wx, wy, ww, wh] = kind === 'glass' ? [x * cw + 2, y * ch + 3, cw - 4, ch - 8] : kind === 'brick' ? [x * cw + 8, y * ch + 8, cw - 16, ch - 15] : [x * cw + 5, y * ch + 6, cw - 10, ch - 12];
		g.fillStyle = glassC; g.fillRect(wx, wy, ww, wh);
		g.fillStyle = 'rgba(255,255,255,.12)'; g.fillRect(wx, wy, ww, wh * .35);
		if (rn() < lit) { e.fillStyle = ['#ffd58a', '#ffe9b8', '#cfe6ff'][Math.floor(rn() * 3)]; e.fillRect(wx, wy, ww, wh); }
	}
	if (kind === 'glass') { g.fillStyle = 'rgba(0,0,0,.25)'; for (let y = 0; y < ny; y++) g.fillRect(0, y * ch + ch - 5, W, 3); }
	const t1 = new THREE.CanvasTexture(a), t2 = new THREE.CanvasTexture(b);
	for (const t of [t1, t2]) { t.wrapS = t.wrapT = THREE.RepeatWrapping; t.colorSpace = THREE.SRGBColorSpace; t.anisotropy = 8; }
	cityTex.set(k, [t1, t2]); return [t1, t2];
};
// a box whose sides carry the facade at true scale (a window every 30 cm, a floor every 35), starting
// at a different place in the pattern on each building
const towerGeo = (w: number, h: number, d: number, off: number) => {
	const geo = new THREE.BoxGeometry(w, h, d), uv = geo.attributes.uv as THREE.BufferAttribute;
	const tw = CITY_TILE[0] * CITY_BAY, th = CITY_TILE[1] * CITY_FLOOR;
	for (let f = 0; f < 6; f++) {
		if (f === 2 || f === 3) continue;  // roof and underside: plain
		const across = f < 2 ? d : w;
		for (let v = 0; v < 4; v++) { const i = f * 4 + v; uv.setXY(i, uv.getX(i) * across / tw + off, uv.getY(i) * h / th + off * 2.3); }
	}
	uv.needsUpdate = true; return geo;
};
type Bld = {x: number; z: number; w: number; d: number; h: number; kind: 'glass' | 'brick' | 'stone' | 'shop'; c: number; crown: boolean; tank: boolean; mast: boolean; off: number};
const CITY_WALLS: Record<string, string[]> = {glass: ['#3d5a80', '#2f4b6e', '#4a6f8f', '#355070'], brick: ['#8a4b3a', '#7a4a3a', '#9a5a44'], stone: ['#b8ad98', '#a89f8e', '#c9bfa8', '#9c9a94'], shop: ['#d8cfc0', '#c4b7a0', '#9fb0a0']};
const CITY_GLASS: Record<string, string> = {glass: '#9fc3e0', brick: '#2c3442', stone: '#3a4656', shop: '#4a5a6a'};
const City: SetDef['C'] = ({o, t}) => {
	const time = o.time ?? 'dusk', night = time === 'night' || time === 'evening', lit = time === 'day' ? 0 : time === 'dusk' ? .25 : .55;
	const N = 11, PITCH = 4.2, BLOCK = 3;
	const {blds, parks} = useMemo(() => {
		seed = 31; const blds: Bld[] = [], parks: [number, number][] = [];
		for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
			const cx = (i - (N - 1) / 2) * PITCH, cz = (j - (N - 1) / 2) * PITCH, core = Math.exp(-(cx * cx + cz * cz) / 160);
			if ((i === 3 && j === 6) || (i === 7 && j === 3) || (i === 8 && j === 8)) { parks.push([cx, cz]); continue; }
			const mk = (x: number, z: number, w: number, d: number) => {
				const tall = core * (4 + rnd() * 6) + rnd() * 1.2, h = Math.max(.5, tall + .4);
				const kind: Bld['kind'] = h > 4.5 ? 'glass' : h > 2.2 ? (rnd() < .5 ? 'brick' : 'stone') : rnd() < .5 ? 'shop' : 'brick';
				blds.push({x, z, w, d, h: Math.round(h / CITY_FLOOR) * CITY_FLOOR + .1, kind, c: Math.floor(rnd() * 4), crown: kind === 'glass' && rnd() < .7, tank: kind === 'brick' && h > 1.2 && rnd() < .6, mast: h > 7.5, off: rnd()});
			};
			const split = core > .45 && rnd() < .6 ? 1 : rnd() < .5 ? 2 : 4, q = BLOCK / 2 - .05;
			if (split === 1) mk(cx, cz, BLOCK - .2, BLOCK - .2);
			else if (split === 2) { mk(cx - BLOCK / 4, cz, q, BLOCK - .2); mk(cx + BLOCK / 4, cz, q, BLOCK - .2); }
			else for (const [dx, dz] of [[-1, -1], [1, -1], [-1, 1], [1, 1]]) mk(cx + dx * BLOCK / 4, cz + dz * BLOCK / 4, q - .05, q - .05);
		}
		return {blds, parks};
	}, []);
	const mats = useMemo(() => blds.map((b) => {
		const wall = CITY_WALLS[b.kind][b.c % CITY_WALLS[b.kind].length], [map, em] = facade(wall, CITY_GLASS[b.kind], b.kind, lit);
		const side = new THREE.MeshStandardMaterial({map, emissiveMap: em, emissive: new THREE.Color(night ? '#ffffff' : '#a0a0a0'), emissiveIntensity: night ? 1.3 : .6, roughness: b.kind === 'glass' ? .35 : .8, metalness: b.kind === 'glass' ? .25 : 0});
		const roof = new THREE.MeshStandardMaterial({color: b.kind === 'glass' ? '#5c6470' : '#6e6a66', roughness: .9});
		return [side, side, roof, roof, side, side];
	}), [blds, lit, night]);
	const geos = useMemo(() => blds.map((b) => towerGeo(b.w, b.h, b.d, b.off)), [blds]);
	const span = N * PITCH, half = span / 2;
	// traffic: cars running both ways along a few of the streets, wrapping round at the edge of town
	const cars = Array.from({length: 18}, (_, k) => {
		const along = k % 2 === 0, lane = ((k * 5) % (N - 1)) - (N - 2) / 2, dir = k % 4 < 2 ? 1 : -1;
		const s = ((k * 7.3 + t * (1.6 + (k % 3) * .4) * dir) % span + span) % span - half;
		const line = lane * PITCH, side = dir * .28;
		return {p: (along ? [s, 0, line + side] : [line - side, 0, s]) as V3, r: along ? (dir > 0 ? 0 : Math.PI) : (dir > 0 ? -Math.PI / 2 : Math.PI / 2), c: ['#c1272d', '#e9e4da', '#1d4e89', '#2a2c33', '#e9c46a', '#8a8f99'][k % 6]};
	});
	return (
		<group>
			<Bg c={SKY[time]} />
			<Fog c={SKY[time]} near={22} far={70} />
			<Light time={time} people={false} />
			{night ? <hemisphereLight args={['#8fa2e0', '#3a3050', .9]} /> : null}
			<Floor c={night ? '#2a2f42' : '#55595f'} s={140} />
			{/* the streets' centre lines */}
			{Array.from({length: N - 1}, (_, k) => (k - (N - 2) / 2) * PITCH).map((l) => <React.Fragment key={l}>
				<Box s={[span, .01, .05]} p={[0, .012, l]} c="#c9b46a" /><Box s={[.05, .01, span]} p={[l, .012, 0]} c="#c9b46a" />
			</React.Fragment>)}
			{/* pavements, a block each */}
			{Array.from({length: N * N}, (_, k) => { const i = Math.floor(k / N), j = k % N; return <Box key={`p${k}`} s={[BLOCK + .5, .08, BLOCK + .5]} p={[(i - (N - 1) / 2) * PITCH, .04, (j - (N - 1) / 2) * PITCH]} c={night ? '#4a4f62' : '#a3a6ad'} />; })}
			{blds.map((b, k) => <group key={k} position={[b.x, .08, b.z]}>
				<mesh position={[0, b.h / 2, 0]} geometry={geos[k]} material={mats[k]} castShadow receiveShadow />
				<Box s={[b.w + .06, .08, b.d + .06]} p={[0, b.h + .04, 0]} c="#3a3d45" />
				{b.crown ? <Box s={[b.w * .6, .5, b.d * .6]} p={[0, b.h + .33, 0]} c={CITY_WALLS.glass[(b.c + 1) % 4]} /> : null}
				{b.mast ? <Box s={[.05, 1.6, .05]} p={[0, b.h + 1.3, 0]} c="#c9ccd2" /> : null}
				{b.mast && night ? <mesh position={[0, b.h + 2.15, 0]} material={glow('#ff4040')}><sphereGeometry args={[.06, 8, 6]} /></mesh> : null}
				{b.tank ? <D.Cy r={.14} h={.3} p={[b.w * .2, b.h + .35, -b.d * .2]} c="#7a5230" /> : null}
				{b.kind !== 'shop' && b.w > 1 ? <Box s={[.3, .18, .22]} p={[-b.w * .22, b.h + .17, b.d * .2]} c="#9aa0aa" /> : null}
				{b.kind === 'shop' ? <Box s={[b.w + .02, .12, b.d + .02]} p={[0, .55, 0]} c={['#c1272d', '#1d4e89', '#2a6b4f', '#e9c46a'][b.c]} /> : null}
			</group>)}
			{parks.map(([x, z]) => <group key={`k${x}${z}`} position={[x, .09, z]}>
				<Box s={[BLOCK, .02, BLOCK]} p={[0, 0, 0]} c="#4f8a4a" />
				<Box s={[.18, .021, BLOCK]} p={[0, .002, 0]} c="#c9bfa8" /><Box s={[BLOCK, .021, .18]} p={[0, .002, 0]} c="#c9bfa8" />
				{[[-.8, -.8], [.8, -.9], [-.9, .7], [.7, .8], [-.3, -1.2], [1.1, .1]].map(([a, c], n) => <Tree key={n} p={[a, 0, c]} s={.55} />)}
			</group>)}
			{/* street lights at the corners of every block, lit after dark */}
			{night ? Array.from({length: N * N}, (_, k) => { const i = Math.floor(k / N), j = k % N, x = (i - (N - 1) / 2) * PITCH + BLOCK / 2 + .2, z = (j - (N - 1) / 2) * PITCH + BLOCK / 2 + .2;
				return <mesh key={`l${k}`} position={[x, .45, z]} material={glow('#ffcf7a')}><sphereGeometry args={[.07, 6, 5]} /></mesh>; }) : null}
			{cars.map((c, k) => <group key={`c${k}`} position={c.p} rotation={[0, c.r, 0]} scale={.38}><D.Car c={c.c} night={night} /></group>)}
		</group>
	);
};

const MapRoom: SetDef['C'] = ({o, t}) => {
	const lit = kf(o.lit, t, 1);
	const N = 46 * 28;
	const order = useMemo(() => { seed = 5; return Array.from({length: N}, () => rnd()); }, [N]);
	const ref = React.useRef<THREE.InstancedMesh>(null);
	React.useLayoutEffect(() => {
		const mesh = ref.current!; const m = new THREE.Matrix4(); const on = new THREE.Color(o.accent ?? '#ffc94a'), off = new THREE.Color('#2a2f45');
		let k = 0;
		for (let i = 0; i < 46; i++) for (let j = 0; j < 28; j++) {
			m.makeTranslation(-4.6 + i * .2, .07, -4.6 + j * .2); mesh.setMatrixAt(k, m);
			mesh.setColorAt(k, (k === 6 * 28 + 6 ? lit > 0.0001 || t > 0 : order[k] < lit) ? on : off); k++;
		}
		mesh.instanceMatrix.needsUpdate = true; if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
	}, [lit, order, o.accent, t]);
	return (
		<group>
			<Bg c={'#0c0f1c'} />
			<hemisphereLight args={['#8a9bdc', '#120f1c', .7]} />
			<directionalLight position={[2, 7, 3]} intensity={.9} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-.0004} shadow-normalBias={.02} />
			<pointLight position={[0, 2.6, -1.2]} intensity={(2 + 10 * lit) * 2.5} distance={12} color={o.accent ?? '#ffc94a'} />   {/* (above the map: at 1.2 m it sat inside whoever stood on the centre mark) */}
			<Floor c="#151a2c" kind="tile" />
			{/* the stores stand on a map (land, a river, the roads between them) set into a lit table
			    edge, in an operations room: screens on the back wall, consoles either side. (Episode 7's
			    were dots in the dark.) */}
			<mesh rotation={[-Math.PI / 2, 0, 0]} position={[-.1, .012, -1.9]} material={mapBaseMat()}><planeGeometry args={[9.8, 6.1]} /></mesh>
			{[[0, -5.0, 10.2, .3], [0, 1.2, 10.2, .3]].map(([x, z, w, d]) => <D.B key={`r${z}`} s={[w, .16, d]} p={[x - .1, .08, z]} c="#2a3048" />)}
			{[-5.1, 4.9].map((x) => <D.B key={`s${x}`} s={[.3, .16, 6.5]} p={[x, .08, -1.9]} c="#2a3048" />)}
			<mesh position={[-.1, .165, 1.36]} material={glow(o.accent ?? '#ffc94a')}><boxGeometry args={[10.2, .015, .02]} /></mesh>
			<instancedMesh ref={ref} args={[undefined, undefined, N]} castShadow><primitive object={rounded([.18, .14, .18])} attach="geometry" /><meshStandardMaterial roughness={.72} /></instancedMesh>
			<D.B s={[16, 4, .2]} p={[0, 2, -6.4]} c="#1c2236" />
			{[-4.2, 0, 4.2].map((x, k) => <D.Screen key={`w${x}`} p={[x, 2.3, -6.28]} w={3.4} h={1.9} map={chartTex(k + 11, k === 1, k === 1 ? '#ff5a5a' : '#ffc94a')} />)}
			{[-6.6, 6.6].map((x) => <D.ControlPanel key={`c${x}`} p={[x, 0, -2]} r={x < 0 ? Math.PI / 2 : -Math.PI / 2} t={t} />)}
			{[-1, 1].map((sx) => <D.Pendant key={`l${sx}`} p={[sx * 2.6, 5.5, -1.9]} drop={1.2} kind="bowl" c="#2a2c33" glow="#fff1d0" light={2} />)}
		</group>
	);
};
// the land under the map room's stores: green-grey land, a river, a lake, a grid of roads
let _mapBase: THREE.CanvasTexture | null = null;
const mapBaseTex = () => {
	if (_mapBase) return _mapBase;
	const W = 1024, H = 640, cv = document.createElement('canvas'); cv.width = W; cv.height = H; const g = cv.getContext('2d')!;
	g.fillStyle = '#26324a'; g.fillRect(0, 0, W, H);
	let r = 4711; const rn = () => ((r = (r * 16807) % 2147483647) / 2147483647);
	for (let k = 0; k < 40; k++) { g.fillStyle = ['#2c3a52', '#2a3650', '#30405a'][k % 3]; g.beginPath(); g.ellipse(rn() * W, rn() * H, 60 + rn() * 140, 40 + rn() * 90, rn() * 3, 0, Math.PI * 2); g.fill(); }
	g.strokeStyle = '#163a66'; g.lineWidth = 26; g.lineCap = 'round'; g.beginPath(); g.moveTo(-20, H * .7);
	g.bezierCurveTo(W * .25, H * .5, W * .45, H * .95, W * .7, H * .6); g.bezierCurveTo(W * .82, H * .45, W * .9, H * .2, W + 20, H * .15); g.stroke();
	g.fillStyle = '#163a66'; g.beginPath(); g.ellipse(W * .18, H * .22, 80, 46, .3, 0, Math.PI * 2); g.fill();
	g.strokeStyle = 'rgba(200,210,235,.18)'; g.lineWidth = 3;
	for (let x = 0; x <= W; x += W / 10) { g.beginPath(); g.moveTo(x, 0); g.lineTo(x, H); g.stroke(); }
	for (let y = 0; y <= H; y += H / 6) { g.beginPath(); g.moveTo(0, y); g.lineTo(W, y); g.stroke(); }
	g.strokeStyle = 'rgba(230,200,120,.35)'; g.lineWidth = 6; g.beginPath(); g.moveTo(0, H * .35); g.lineTo(W * .4, H * .42); g.lineTo(W, H * .8); g.stroke();
	g.beginPath(); g.moveTo(W * .55, 0); g.lineTo(W * .5, H); g.stroke();
	_mapBase = new THREE.CanvasTexture(cv); _mapBase.colorSpace = THREE.SRGBColorSpace; _mapBase.anisotropy = 8; return _mapBase;
};
let _mapMat: THREE.MeshStandardMaterial | null = null;
const mapBaseMat = () => (_mapMat ??= new THREE.MeshStandardMaterial({map: mapBaseTex(), roughness: .9}));

const Courtroom: SetDef['C'] = ({o}) => (
	<group>
		<Bg c={'#1a1612'} />
		<Light warm k={.9} />
		<Room wall={o.wall ?? '#7a5a3e'} floor="#5a4330" o={o} decor={[0, -.6, .6, -2, 2]} fk="wood" wk="panel" />
		<Box s={[3.4, 1.3, .9]} p={[0, .65, -2.4]} c="#4a2f1e" /><Box s={[3.6, .12, 1]} p={[0, 1.36, -2.4]} c="#3a2416" />
		<Box s={[3.4, .45, .65]} p={[0, .225, -3.175]} c="#3a2416" /><Chair p={[0, .45, -2.95]} c="#2a1a10" />
		<Box s={[1.1, 1.0, .8]} p={[2.6, .5, -1.6]} c="#4a2f1e" />
		{[-2.4, -.8, .8, 2.4].map((x) => <group key={x} position={[x, 0, 2.0]} rotation={[0, Math.PI, 0]}><D.Pew w={1.4} c="#3a2416" /></group>)}
		{Array.from({length: 13}, (_, i) => <D.Cy key={`r${i}`} r={.025} h={.7} p={[-3 + i * .5, .35, 1.2]} c="#5a3a22" n={10} />)}
		<D.B s={[6.2, .06, .08]} p={[0, .72, 1.2]} c="#4a2f1e" />
		{[-1, 1].map((sx) => <group key={sx} position={[sx * 2.0, 0, -3]}><D.Cy r={.02} h={2.3} p={[0, 1.15, 0]} c="#c9a24a" n={8} /><D.B s={[.02, .7, .55]} p={[0, 1.95, .28]} c={sx < 0 ? '#2a4a8c' : '#a3302a'} rough={1} /></group>)}
		<D.Cy r={.55} h={.06} p={[0, 2.65, -3.37]} rot={[Math.PI / 2, 0, 0]} c="#c9a24a" n={40} mat={finish('#c9a24a', '#000000', .3)} />
		<D.Cy r={.45} h={.07} p={[0, 2.65, -3.36]} rot={[Math.PI / 2, 0, 0]} c="#1d3f6f" n={40} />
		<D.Cy r={.2} h={.08} p={[0, 2.65, -3.35]} rot={[Math.PI / 2, 0, 0]} c="#c9a24a" n={5} />
		{/* the judge's desk: gavel, nameplate, lamp, microphone */}
		<D.Cy r={.025} h={.2} p={[.5, 1.45, -2.3]} rot={[0, 0, Math.PI / 2]} c="#3a2416" n={10} /><D.Cy r={.05} h={.1} p={[.6, 1.45, -2.3]} rot={[0, 0, Math.PI / 2]} c="#3a2416" n={12} />
		<D.B s={[.5, .1, .04]} p={[-.5, 1.47, -2.0]} c="#c9a24a" rx={-.3} />
		<D.DeskLamp p={[-1.3, 1.42, -2.5]} r={.4} c="#2a4a2a" />
		<D.Cy r={.008} h={.3} p={[.15, 1.57, -2.15]} rot={[.5, 0, 0]} c="#111111" n={6} />
		<D.WallClock p={[-5.9, 3.2, -.4]} r={Math.PI / 2} />
		{/* the witness stand's microphone; the counsel tables */}
		<D.Cy r={.008} h={.35} p={[2.6, 1.15, -1.25]} rot={[.4, 0, 0]} c="#111111" n={6} />
		{[-1.35, 1.35].map((x) => <group key={`c${x}`}>
			<group position={[x, 0, -.08]}><D.Table w={1.2} d={.6} h={.76} c="#5a3a22" leg="#3a2416" /></group>
			<D.PaperStack p={[x - .25, .76, -.05]} r={.2} n={5} /><D.Binders p={[x + .3, .76, -.2]} n={3} seed={x > 0 ? 3 : 6} />
			<D.Cy r={.035} r2={.03} h={.12} p={[x + .05, .82, -.25]} c="#cfe3ef" />
		</group>)}
		{/* the jury box along the left wall */}
		<group position={[-4.7, 0, -1.2]} rotation={[0, Math.PI / 2, 0]}>
			<D.B s={[2.6, .95, .08]} p={[0, .475, .7]} c="#4a2f1e" />
			<D.B s={[2.6, .25, 1.2]} p={[0, .125, -.1]} c="#3a2416" />
			{[-.9, -.3, .3, .9].map((x) => <D.SideChair key={x} p={[x, .25, .1]} c="#2a1a10" />)}
		</group>

	</group>
);

const Vault: SetDef['C'] = ({o, t}) => {
	const share = kf(o.stacks, t, 1);
	const bricks = useMemo(() => { const out: V3[] = []; for (let y = 0; y < 6; y++) for (let r = 0; r < 4; r++) for (let c = 0; c < 8; c++) out.push([-1.4 + c * .4, .86 + y * .1, -1.1 + r * .2]); return out; }, []);
	return (
		<group>
			<Bg c={'#14161c'} />
			<Light warm k={.85} />
			<Room wall={o.wall ?? '#4a4e57'} floor="#3a3d45" o={o} decor={[2.8, 2, 3.8, -4.4, -4, -3, -2, -1]} fk="concrete" wk="concrete" />
			<group position={[2.8, 0, -3.3]}><Cyl r={1.3} h={.3} p={[0, 1.5, 0]} c="#9aa0aa" n={40} rot={[Math.PI / 2, 0, 0]} /><Cyl r={.25} h={.4} p={[0, 1.5, .2]} c="#c9cfd8" n={24} rot={[Math.PI / 2, 0, 0]} /></group>
			<group position={[2.8, 1.5, -3.15]}>
				{Array.from({length: 12}, (_, i) => <D.Cy key={i} r={.07} h={.1} p={[Math.cos(i * Math.PI / 6) * 1.05, Math.sin(i * Math.PI / 6) * 1.05, .05]} rot={[Math.PI / 2, 0, 0]} c="#c9cfd8" n={14} />)}
				{[0, 1, 2].map((k) => <D.B key={k} s={[.06, 1.1, .05]} p={[0, 0, .4]} rz={k * Math.PI / 3 + t * .05} c="#c9cfd8" />)}
			</group>
			<D.DepositWall p={[-3.1, 0, -3.25]} cols={8} rows={7} />
			<D.SecurityCam p={[-5.9, 3.5, -2.8]} r={Math.PI / 2} />
			{[[4.6, 1.3, 1], [4.9, .9, .9], [4.3, .6, 1.1]].map(([x, z, sc], i) => <D.MoneyBag key={i} p={[x, 0, z]} s={sc} />)}
			<group position={[5.6, 0, -1.2]} rotation={[0, -Math.PI / 2, 0]}>
				<D.B s={[1.6, 1.8, .45]} p={[0, .9, -.05]} c="#5a606b" rough={.4} />
				{[.45, .95, 1.45].map((y) => <D.B key={y} s={[1.5, .03, .42]} p={[0, y, 0]} c="#7a8088" />)}
				{[.45, .95, 1.45].map((y) => [-.5, 0, .5].map((x) => <group key={`${x}${y}`}>
					{[0, 1, 2].map((k) => <D.B key={k} s={[.36, .08, .16]} p={[x, y + .055 + k * .085, .05]} c="#e0b23a" rough={.25} />)}
				</group>))}
			</group>
			{[-1, 1].map((s) => <D.Pendant key={s} p={[s * 1.2, 4.2, -.9]} drop={.9} kind="cone" c="#3a3d45" />)}
			<Box s={[3.6, .1, 1.4]} p={[0, .76, -.9]} c="#3a241a" />
			<Box s={[3.4, .7, 1.2]} p={[0, .38, -.9]} c="#2b1b12" />
			{/* (a pile at a time: the bricks in the camera's way go by the pile, or the ones above are left in the air) */}
			{Array.from({length: 32}, (_, k) => <group key={k}>{bricks.map((p, i) => i % 32 === k && i < Math.round(bricks.length * share) ? <Box key={i} s={[.36, .09, .18]} p={p} c={i % 2 ? '#7fae6b' : '#8fbf78'} /> : null)}</group>)}
			<pointLight position={[0, 2.6, 0]} intensity={8} distance={6} color="#ffe2a8" />
		</group>
	);
};

const Keynote: SetDef['C'] = ({o}) => (
	<group>
		<Bg c={'#05060b'} />
		<hemisphereLight args={['#6f7bb0', '#05060b', .4]} />
		<spotLight position={[0, 6, 4]} angle={.45} penumbra={.6} intensity={80} distance={14} castShadow />
		<Floor c="#14161f" />
		<Box s={[8, .3, 3.5]} p={[0, .15, -.6]} c="#1d2030" />
		<Box s={[7, 3.6, .1]} p={[0, 2.6, -2.6]} c="#0a0c14" />
		{Array.from({length: 16}, (_, i) => <mesh key={i} position={[-3.75 + i * .5, .2, 1.16]} material={glow('#5b8cff')}><planeGeometry args={[.3, .05]} /></mesh>)}
		<D.B s={[.55, 1.05, .45]} p={[2.6, .82, .3]} c="#1d2030" /><D.B s={[.6, .05, .5]} p={[2.6, 1.37, .28]} c="#2a2e40" rx={-.2} />
		<D.Truss p={[0, 4.9, .3]} len={9} lights={7} aim={.6} />
		{[-1, 1].map((s) => <D.Seg key={s} a={[s * 4.4, 4.9, .3]} b={[s * 4.4, .3, .3]} r={.04} c="#9aa0aa" />)}
		{[-1, 1].map((s) => <group key={`sp${s}`}><D.Speaker p={[s * 4.6, .3, -.9]} h={1.8} r={-s * .25} /><D.Speaker p={[s * 4.6, 2.1, -.9]} h={.9} r={-s * .25} /></group>)}
		{[-1.8, 1.8].map((x) => <D.B key={x} s={[.6, .3, .4]} p={[x, .42, .8]} c="#16181f" rx={-.5} />)}
		<D.Cy r={.008} h={.4} p={[2.6, 1.55, .25]} rot={[.4, 0, 0]} c="#111111" n={6} />
		<D.Cy r={.035} r2={.03} h={.12} p={[2.75, 1.45, .3]} c="#cfe3ef" />
		{[-3.4, 3.4].map((x) => <D.Plant key={x} p={[x, .3, .7]} s={1.3} />)}
		<Sign text={o.screen ?? ''} p={[0, 2.6, -2.54]} w={6.6} h={3.3} bg={o.accent ?? '#101a3a'} ink="#ffffff" area={o.area} />
	</group>
);


const Restaurant: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={'#1c1612'} />
		<Light warm time={o.time ?? 'evening'} k={.9} />
		<Room wall={o.wall ?? '#a8573a'} floor="#4a3a2a" o={o} decor={[0, -1.5, 1.5, -2.2, 2.2]} stands={[-4.8, 4.8]} fk="wood" wk="brick" />
		{[[-2.6, -1.2], [0, -1.2], [2.6, -1.2], [-1.3, .9], [1.3, .9]].map(([x, z], i) => (
			<group key={i} position={[x, 0, z]}>
				<Cyl r={.5} h={.05} p={[0, .745, 0]} c="#e9e4da" /><Cyl r={.05} h={.72} p={[0, .36, 0]} c="#333" /><Cyl r={.25} h={.03} p={[0, .015, 0]} c="#333" />
				{[-1, 1].map((s) => <group key={s}><Cyl r={.12} h={.015} p={[s * .25, .78, 0]} c="#ffffff" /><Cyl r={.035} h={.12} p={[s * .25, .83, .18]} c="#cfe3ef" /></group>)}
				<D.Candle p={[0, .77, -.05]} t={t + i} />
				{[-1, 1].map((s) => <group key={`k${s}`}><D.B s={[.1, .005, .16]} p={[s * .25 + s * .16, .775, 0]} c="#e9e4da" /><D.B s={[.012, .005, .16]} p={[s * .25 - s * .16, .778, 0]} c="#c9ccd2" rough={.3} /></group>)}
				{[-.05, .05].map((x) => <D.Cy key={x} r={.015} h={.06} p={[x, .8, .12]} c={x < 0 ? '#f4f4f4' : '#22252f'} n={8} />)}
				<D.SideChair p={[-.7, 0, 0]} r={Math.PI / 2} c="#5a3a22" /><D.SideChair p={[.7, 0, 0]} r={-Math.PI / 2} c="#5a3a22" />
			</group>
		))}
		<group position={[0, 0, -2.9]}><D.Counter w={4} h={1.05} c="#3a2a1e" top="#2a1e14" /></group>
		{[-1.6, .6, 1.4].map((x) => <group key={x} position={[x, 0, -2.3]}><Cyl r={.18} h={.06} p={[0, .72, 0]} c="#8a2a1a" /><Cyl r={.03} h={.7} p={[0, .36, 0]} c="#333" /><Cyl r={.16} h={.02} p={[0, .01, 0]} c="#333" /></group>)}
		<D.BackBar p={[0, 0, -3.4]} w={3.6} seed={(o.variant ?? 0) + 5} />
		{[-1.2, .9].map((x) => <D.Cy key={x} r={.03} r2={.04} h={.22} p={[x, 1.16, -2.85]} c="#2a6b4f" n={10} />)}
		<D.Chalkboard p={[-5.9, 1.9, -.6]} r={Math.PI / 2} />
		<D.Chalkboard p={[5.9, 1.9, .6]} r={-Math.PI / 2} w={1.4} h={1.1} />
		<D.StringLights a={[-5.8, 3.7, -3.2]} b={[5.8, 3.7, -3.2]} n={22} sag={.35} />
		<D.StringLights a={[-5.8, 3.8, .8]} b={[5.8, 3.8, .8]} n={22} sag={.45} />
		{[-4.8, 4.8].map((x) => <D.Plant key={x} p={[x, 0, -2.6]} s={1.6} />)}
		<D.Frame p={[-5.9, 2.0, 2.0]} r={Math.PI / 2} w={.7} h={.9} art="#c49a3a" seed={2} />
		<Sign text={o.sign ?? 'OPEN'} p={[0, 3.15, -3.37]} w={3} h={.8} bg={o.accent ?? '#c1272d'} ink={o.signColor ?? '#ffffff'} on={.85 + .15 * Math.sin(t * 3)} area={o.area} />
		{/* (no lamp in the middle, only its light: it hung in front of the place's own name) */}
		{[-2, 0, 2].map((x) => <group key={x} position={[x, 3.4, -.5]}>{x ? <><Cyl r={.02} h={.8} p={[0, .3, 0]} c="#333" /><mesh material={glow('#ffcf8a')}><coneGeometry args={[.25, .25, 6]} /></mesh></> : null}<pointLight position={[0, -.3, 0]} intensity={3} distance={4} color="#ffcf8a" /></group>)}
	</group>
);

const Airport: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={SKY[o.time ?? 'day']} />
		<Light time={o.time ?? 'day'} />
		<Floor c={o.floor ?? '#b8bcc4'} s={60} kind="tile" />
		<Box s={[16, .2, .2]} p={[0, 3.6, -3]} c="#5a606b" />
		{Array.from({length: 9}, (_, i) => <Box key={i} s={[.12, 3.6, .12]} p={[-8 + i * 2, 1.8, -3]} c="#5a606b" />)}
		<mesh position={[0, 1.8, -3.05]} material={glass('#9fd0ee', .35, .1, 0)}><planeGeometry args={[16, 3.6]} /></mesh>
		<group position={[(t * 1.5) % 30 - 15, 1.4 + Math.max(0, ((t * 1.5) % 30 - 5)) * .12, -9]} scale={1.4}><Prop p={{type: 'plane', pos: [0, 0], color: o.accent ?? '#1d4e89'}} t={t} /></group>
		<group position={[3, 0, -6]} scale={1.2}><Prop p={{type: 'plane', pos: [0, 0], y: .24, color: o.accent ?? '#c1272d'}} t={t} /></group>
		{[-4, -2.6, -1.2].map((x) => [0, 1].map((r) => <D.SideChair key={`${x}${r}`} p={[x, 0, .5 + r * 1.1]} r={Math.PI} c="#2a3a5a" />))}
		<group position={[3.2, 0, 1]}><D.Counter w={1.8} h={.95} c="#2b3350" /></group>
		<D.Screen p={[-4.4, 2.55, -2.6]} w={2.4} h={1.4} map={boardTex(['FLIGHT | TO | GATE | STATUS', 'UA 204 | DENVER | 12 | DELAYED', 'DL 88 | ATLANTA | 14 | BOARDING', 'AA 1430 | DALLAS | 9 | ON TIME', 'B6 615 | BOSTON | 11 | CANCELLED', 'WN 37 | CHICAGO | 15 | ON TIME'])} />
		{[-1, 1].map((s) => <D.Cy key={s} r={.03} h={1.15} p={[-4.4 + s * .9, 3.8, -2.6]} c="#3a3d45" n={8} />)}
		{[[-4.4, 1.2, '#1d4e89'], [-2.25, .2, '#c1272d'], [-1.7, 2.2, '#2a2c33']].map(([x, z, c], i) => <D.Suitcase key={i} p={[x as number, 0, z as number]} r={i * .6} c={c as string} />)}
		<D.Stanchions a={[2.2, 2.0]} b={[4.4, 2.0]} n={4} rope="#1d3f8f" />
		{[-6.4, 6.4].map((x) => <D.Plant key={x} p={[x, 0, -2.4]} s={1.6} />)}
		<group position={[5.8, 0, -.6]}><D.Bin /></group>
		{[-1, 1].map((s) => <D.Cy key={`gp${s}`} r={.03} h={2.6} p={[3.2 + s * 1.05, 1.3, .16]} c="#3a3d45" n={8} />)}
		<Sign text={o.sign ?? 'DEPARTURES'} p={[3.2, 2.3, .2]} w={2.4} h={.6} bg="#0d1020" ink={o.signColor ?? '#ffd23f'} area={o.area} />
	</group>
);

const Bank: SetDef['C'] = ({o}) => (
	<group>
		<Bg c={'#1a1a1e'} />
		<Light warm k={.95} />
		<Room wall={o.wall ?? '#cbbf9e'} floor="#8a8070" o={o} decor={[-2.4, -.8, .8, 2.4, -4.6, 4.6]} fk="marble" wk="panel" />
		{[-3.6, 3.6].map((x) => <group key={x} position={[x, 0, -2.2]}><D.Column h={4.2} /></group>)}
		<group position={[0, 0, -1.8]}><D.Counter w={6} h={1.1} c="#4a3a2a" top="#d9cdb8" /></group>
		{[-2, 0, 2].map((x) => <group key={x}><mesh position={[x, 1.55, -1.75]} material={glass('#bfe0ee', .35, .1, 0)}><planeGeometry args={[1.6, .9]} /></mesh><Box s={[.05, 1, .05]} p={[x - .82, 1.6, -1.75]} c="#b08a3a" /></group>)}
		{[-2, 0, 2].map((x) => <group key={`t${x}`}><Monitor p={[x + .35, 1.1, -2.0]} r={Math.PI} glowColor="#9fc6f0" /><D.PaperStack p={[x - .35, 1.1, -1.65]} n={3} r={.2} /></group>)}
		<D.Stanchions a={[-3.4, .2]} b={[-3.4, 2.4]} n={4} /><D.Stanchions a={[-1.8, .2]} b={[-1.8, 2.4]} n={4} />
		<group position={[-5.2, 0, .6]}><D.Table w={.8} d={1.4} h={1.05} c="#4a3a2a" leg="#2a1e14" /></group>
		{[.3, .9].map((z) => <D.PaperStack key={z} p={[-5.2, 1.05, z]} n={4} />)}
		{[-1.6, 1.6].map((x) => <D.Pendant key={x} p={[x, 4.2, -.3]} drop={.9} kind="dome" c="#c9a24a" light={2} />)}
		<D.WallClock p={[0, 2.55, -3.4]} />
		<D.Frame p={[5.9, 2.0, .4]} r={-Math.PI / 2} w={1.0} h={1.3} art="#1d3f8f" seed={4} />
		<D.SecurityCam p={[-5.9, 3.5, -2.6]} r={Math.PI / 2} />
		<D.Plant p={[-4.6, 0, -2.8]} s={1.6} />
		<Sign text={o.sign ?? 'BANK'} p={[0, 3.3, -3.38]} w={3.4} h={.7} bg={o.accent ?? '#1d3f8f'} ink={o.signColor ?? '#e0b23a'} area={o.area} />
		<group position={[4.4, 0, -2.6]}><Prop p={{type: 'gold_bars', pos: [0, 0], y: .9}} t={0} /><Box s={[.9, .9, .6]} p={[0, .45, 0]} c="#3a3d45" /></group>
	</group>
);

const CarLot: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={SKY[o.time ?? 'day']} />
		<Light time={o.time ?? 'day'} />
		<Floor c="#6b7080" s={80} kind="asphalt" />
		{[-6, -3, 0, 3, 6].map((x, i) => [-2.6, -5].map((z, k) => <Prop key={`${x}${z}`} p={{type: 'car', pos: [x, z], rot: Math.PI / 2, color: ['#c1272d', '#e9edf5', '#1d4e89', '#2b2b30', '#e9c46a', '#2a9d8f'][(i + k * 2) % 6]}} t={t} />))}
		{[-7, -3.5, 0, 3.5, 7].map((x, i) => <group key={x} position={[x, 0, -7.5]}><Box s={[.06, 3, .06]} p={[0, 1.5, 0]} c="#888" /><Box s={[.03, .7, .5]} p={[0, 2.7, .28]} c={i % 2 ? '#c1272d' : '#1d4e89'} r={Math.sin(t * 3 + i) * .2} /></group>)}
		{[-4.5, -1.5, 1.5, 4.5].map((x) => [-3.85].map((z) => <Box key={`p${x}`} s={[.08, .02, 4.5]} p={[x, .02, -3.85]} c="#e9e4da" />))}
		<D.StringLights a={[-7, 2.9, -7.5]} b={[7, 2.9, -7.5]} n={20} sag={.4} c="#e9c46a" />
		{[-8.5, 8.5].map((x) => <group key={x} position={[x, 0, -6]}><D.Cy r={.08} h={6} p={[0, 3, 0]} c="#5a606b" /><D.B s={[1, .15, .4]} p={[0, 6, 0]} c="#3a3d45" /></group>)}
		{[[-7.5, 0], [7.5, .5]].map(([x, z]) => <D.Cone key={x} p={[x, 0, z]} />)}
		<Box s={[6, 3, 3]} p={[0, 1.5, -10]} c={o.wall ?? '#e9edf5'} />
		<mesh position={[-1, 1.2, -8.49]} material={glass('#2a3a4a', 1, .1, .3)}><planeGeometry args={[3.2, 1.8]} /></mesh>
		<D.WindowFrame w={3.2} h={1.8} p={[-1, 1.2, -8.46]} c="#c9ccd2" panes={4} />
		<D.B s={[1, 2.1, .06]} p={[1.9, 1.05, -8.47]} c="#2a3a4a" />
		<Sign text={o.sign ?? 'AUTO SALES'} p={[0, 3.4, -8.45]} w={5} h={.8} bg={o.accent ?? '#c1272d'} ink={o.signColor ?? '#ffffff'} area={o.area} />
	</group>
);

const DataCenter: SetDef['C'] = ({t}) => (
	<group>
		<Bg c={'#070a10'} />
		{/* (light from below too, as off a pale floor: under the ceiling lights alone every face was black) */}
		<hemisphereLight args={['#8aa6dc', '#8a93b0', 1.3]} />
		<Floor c="#2a3142" kind="tile" />
		{[0, -2.5, -5].map((z) => <mesh key={`l${z}`} position={[0, 3, z]} material={glow('#cfe0ff')}><primitive object={rounded([.6, .04, 1.6])} attach="geometry" /></mesh>)}
		{[-2.4, 2.4].map((x) => Array.from({length: 7}, (_, i) => <Prop key={`${x}${i}`} p={{type: 'servers', pos: [x, 1.5 - i * 1], rot: x < 0 ? Math.PI / 2 : -Math.PI / 2}} t={t + i + x} />))}
		{[-1.6, 1.6].map((x) => <group key={`tray${x}`}>
			<D.B s={[.4, .06, 9]} p={[x, 2.7, -2.5]} c="#9aa0aa" rough={.4} />
			{Array.from({length: 4}, (_, i) => <D.Cy key={i} r={.02} h={9} p={[x - .12 + i * .08, 2.76, -2.5]} rot={[Math.PI / 2, 0, 0]} c={['#2a6bc1', '#e9c46a', '#c1272d', '#3ddc84'][i]} n={6} />)}
		</group>)}
		{[0, -2.5, -5].map((z) => <pointLight key={z} position={[0, 2.6, z]} intensity={9} distance={7} color="#9fc0ff" />)}
	</group>
);

// A container port: a ship at the quay, a ship-to-shore crane over the gap between them, the yard of
// stacks behind. The crane unloads one box and loads it back, in turn: up past everything, across,
// and down into the empty lane under the crane (episode 7's crane swung its box through the stacks).
const K = 2.6;  // a Container (2 m) at 5.2 m long, 2.1 m tall: the size of a real twenty-foot box
const CH = .8 * K, SHIP_DECK = 3, PICK_Z = -14.5, DROP_Z = -8, LIFT = 9.4, HOOK_TOP = 11.6;
const ease = (a: number) => a * a * (3 - 2 * a);
const seg = (u: number, a: number, b: number) => ease(Math.min(1, Math.max(0, (u - a) / (b - a))));
// where the spreader is (z, height of its underside) and where the box is, a time u along one 12 s
// unload; a load is the same played backwards
const craneAt = (u: number) => {
	const slot = SHIP_DECK + CH * 2;  // the box sits third on the ship's stack
	if (u < 1.5) return {z: PICK_Z, y: HOOK_TOP + (slot + CH - HOOK_TOP) * seg(u, 0, 1.5), box: [PICK_Z, slot] as [number, number]};
	if (u < 4) { const b = slot + (LIFT - slot) * seg(u, 1.5, 4); return {z: PICK_Z, y: b + CH, box: [PICK_Z, b] as [number, number]}; }
	if (u < 8) { const z = PICK_Z + (DROP_Z - PICK_Z) * seg(u, 4, 8); return {z, y: LIFT + CH, box: [z, LIFT] as [number, number]}; }
	if (u < 10.5) { const b = LIFT * (1 - seg(u, 8, 10.5)); return {z: DROP_Z, y: b + CH, box: [DROP_Z, b] as [number, number]}; }
	return {z: DROP_Z, y: CH + (HOOK_TOP - CH) * seg(u, 10.5, 12), box: [DROP_Z, 0] as [number, number]};
};
const BOX_C = ['#c1272d', '#1d4e89', '#e9c46a', '#2a9d8f', '#f4a261', '#6a4c93', '#3a6b35', '#8c5a3a'];
const Stack: React.FC<{p: V3; n: number; c: number}> = ({p, n, c}) => (
	<group position={p}>{Array.from({length: n}, (_, k) => <group key={k} position={[0, k * CH, 0]} scale={K}><D.Container c={BOX_C[(c + k * 3) % BOX_C.length]} /></group>)}</group>
);
const Port: SetDef['C'] = ({o, t}) => {
	const night = (o.time ?? 'dusk') === 'night', cyc = t % 24, cr = craneAt(cyc < 12 ? cyc : 24 - cyc);
	const CX = 3;  // the crane's centre line
	return (
		<group>
			<Bg c={SKY[o.time ?? 'dusk']} />
			<Fog c={SKY[o.time ?? 'dusk']} near={25} far={75} />
			<Light time={o.time ?? 'dusk'} />
			<Floor c="#6a6e76" s={90} />
			{/* the quay: concrete to its edge, then water */}
			<mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, .03, -32]} material={flat('#23415e')}><planeGeometry args={[120, 41]} /></mesh>
			<Box s={[120, .12, .35]} p={[0, .06, -11.45]} c="#e9c46a" />
			{[-12, -6, 0, 6, 12].map((x) => <D.Bollard key={`m${x}`} p={[x + 1.5, 0, -11.1]} c="#2a2c33" />)}
			{/* painted lanes on the apron, the drop box marked under the crane */}
			<Box s={[60, .012, .12]} p={[0, .015, -2.6]} c="#d9d9d9" />
			<Box s={[60, .012, .12]} p={[0, .015, -10.4]} c="#d9d9d9" />
			{[[CX - 2.9, DROP_Z], [CX + 2.9, DROP_Z]].map(([x, z]) => <Box key={x} s={[.12, .013, 2.4]} p={[x, .016, z]} c="#e9c46a" />)}
			{/* the ship alongside: a hull, a bridge, its deck stacked with boxes */}
			<group position={[0, 0, -15.5]}>
				<Box s={[30, SHIP_DECK + 1, 5.4]} p={[-2, (SHIP_DECK - 1) / 2, 0]} c="#2b2f3a" />
				<Box s={[30.1, .7, 5.5]} p={[-2, -.4, 0]} c="#8c2f39" />
				<Box s={[30.1, .12, 5.5]} p={[-2, SHIP_DECK + .06, 0]} c="#c9ccd2" />
				<Box s={[4, 5, 5]} p={[-14, SHIP_DECK + 2.5, 0]} c="#e9e4da" />
				<Box s={[4.4, .3, 5.4]} p={[-14, SHIP_DECK + 5.15, 0]} c="#c9ccd2" />
				{Array.from({length: 6}, (_, i) => <mesh key={i} position={[-15.6 + i * .64, SHIP_DECK + 4.2, 2.51]} material={glow('#ffd9a0')}><planeGeometry args={[.45, .35]} /></mesh>)}
				<D.Cy r={.7} h={2.2} p={[-11.4, SHIP_DECK + 1.1, 0]} c="#c1272d" />
				{[-8.4, -2.9, 2.6, 8.4].map((x, i) => [-1, 1].map((r) => {
					// the box the crane takes stands third on the stack at the crane's line
					const n = x === 2.6 && r === 1 ? 2 : [3, 2, 3, 1][(i + (r > 0 ? 1 : 0)) % 4];
					return <Stack key={`${x}${r}`} p={[x + (x === 2.6 ? CX - 2.6 : 0), SHIP_DECK, r * 1.05 + (PICK_Z + 15.5 - 1.05)]} n={n} c={i * 2 + (r > 0 ? 1 : 0)} />;
				}))}
			</group>
			{/* the ship-to-shore crane: four legs, a boom out over the ship, a trolley running along it */}
			<group position={[CX, 0, 0]}>
				{[-3.4, 3.4].map((x) => [-5.6, -11.1].map((z) => <Box key={`${x}${z}`} s={[.45, 13, .45]} p={[x, 6.5, z]} c="#e0b23a" />))}
				{[-3.4, 3.4].map((x) => <Box key={`b${x}`} s={[.4, .4, 5.9]} p={[x, 1.4, -8.35]} c="#e0b23a" />)}
				{[-5.6, -11.1].map((z) => <Box key={`c${z}`} s={[7.2, .5, .5]} p={[0, 12.6, z]} c="#e0b23a" />)}
				{[-.7, .7].map((x) => <Box key={`g${x}`} s={[.35, .6, 22]} p={[x, 13.2, -12.5]} c="#e0b23a" />)}
				<Box s={[1.8, 1.4, 1.8]} p={[0, 14.2, -5.6]} c="#c9a030" />
				<Box s={[.25, 4, .25]} p={[0, 15.4, -7]} c="#e0b23a" />
				{/* trolley and hoist */}
				<Box s={[1.8, .5, 1.2]} p={[0, 12.7, cr.z]} c="#3a3d45" />
				{[-.5, .5].map((x) => <Box key={`h${x}`} s={[.04, 12.5 - cr.y, .04]} p={[x, (12.5 + cr.y) / 2, cr.z]} c="#222" />)}
				<Box s={[5.4, .18, 2.3]} p={[0, cr.y + .09, cr.z]} c="#e9c46a" />
				<group position={[0, cr.box[1], cr.box[0]]} scale={K}><D.Container c="#2a9d8f" /></group>
			</group>
			{/* the yard behind: stacks either side, clear of the crane and of the cast */}
			{[[-13, -4.4, 3], [-13, -6.6, 2], [-18.4, -4.4, 1], [-18.4, -6.6, 3], [-7.7, -6.6, 1], [11.6, -4.4, 2], [11.6, -6.6, 3], [17, -4.4, 3], [17, -6.6, 1]].map(([x, z, n], i) => <Stack key={`y${i}`} p={[x, 0, z]} n={n} c={i * 3} />)}
			{/* a second crane further down the quay, its boom raised */}
			<group position={[-22, 0, 0]}>
				{[-3.4, 3.4].map((x) => [-5.6, -11.1].map((z) => <Box key={`${x}${z}`} s={[.45, 13, .45]} p={[x, 6.5, z]} c="#c9a030" />))}
				{[-5.6, -11.1].map((z) => <Box key={`c${z}`} s={[7.2, .5, .5]} p={[0, 12.6, z]} c="#c9a030" />)}
				<group position={[0, 13, -11.1]} rotation={[1.05, 0, 0]}><Box s={[.6, .6, 16]} p={[0, 0, -8]} c="#c9a030" /></group>
			</group>
			{/* floodlight masts */}
			{[[-10, -9.4], [9, -9.4], [-4, -1.6]].map(([x, z]) => <group key={`f${x}`} position={[x, 0, z]}>
				<D.Cy r={.12} h={14} p={[0, 7, 0]} c="#8a8f99" />
				<Box s={[1.6, .5, .3]} p={[0, 14, 0]} c="#3a3d45" />
				<mesh position={[0, 13.95, .16]} material={glow(night ? '#fff4d6' : '#c9ccd2')}><planeGeometry args={[1.4, .35]} /></mesh>
			</group>)}
			{[-7, -3, 1, 5].map((x) => <D.Bollard key={x} p={[x, 0, -2.2]} c="#e9c46a" />)}
			<D.Pipe p={[0, .15, -2.35]} len={18} c="#3a3d45" r={.05} />
		</group>
	);
};

// marks: name -> [x, z, rotY]; people face +z (the camera) at rotY 0.
const M = (o: Record<string, [number, number, number]>) => ({left: [-1.3, .4, .4], center: [0, .3, 0], right: [1.3, .4, -.4], back_left: [-1.6, -1, .3], back_right: [1.6, -1, -.3], ...o}) as Record<string, [number, number, number]>;
export const SETS: Record<string, SetDef> = {
	office: {sign: {p: [4.45, 2.25, -3.3], w: 1.5, h: .95, opt: 'screen'}, C: Office, marks: M({desk: [1.6, -2.35, 0], window: [-1.2, -2.8, 0], back_right: [1.8, -.5, -.3]}), seats: {desk: [2.2, -2.4]}, wide: {pos: [-1, 1.7, 5.4], look: [.3, 1.2, -.8], fov: 38}, bounds: [-5.7, 5.7, -3.2, 6.5, 4]},
	boardroom: {sign: {p: [0, 2.3, -3.3], w: 3, h: 1.55, opt: 'screen'}, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Boardroom, marks: M({head: [0, -2.6, 0], screen: [1.9, -2.6, -.5], seat_l: [-.5, -1.9, 0], seat_r: [.5, -1.9, 0], near_l: [-1, .2, Math.PI], near_r: [1, .2, Math.PI], left: [-1.3, .75, .4], right: [1.3, .75, -.4], back_left: [-2.6, -1, .3], back_right: [2.6, -1, -.3]}), seats: {seat_l: null, seat_r: null}, wide: {pos: [0, 2.3, 4.8], look: [0, 1.2, -1.2], fov: 40}},
	store: {sign: {p: [0, 3.3, -4.38], w: 6, h: 1}, bounds: [-6.7, 6.7, -4.2, 7, 4], C: Store, marks: M({counter: [1.6, .45, 0], aisle: [-2.4, -.5, .3], left: [-1.2, .75, .4], back_left: [-1.9, -.8, .3]}), wide: {pos: [-.5, 2, 6], look: [0, 1.1, -1], fov: 40}},
	aisle: {bounds: [-1.45, 1.45, -9, 4, 2.7], C: AisleSet, marks: M({left: [-.4, -1, .3], center: [0, -2, 0], right: [.4, -1, -.3], far: [0, -6, 0], back_left: [-.6, -3.2, .3], back_right: [.6, -3.2, -.3]}), wide: {pos: [0, 1.6, 3.6], look: [0, 1.2, -6], fov: 42}, high: {pos: [.3, 2.45, 3.4], look: [0, .8, -3], fov: 44}},  // high stays under the ceiling lights
	street: {C: Street, marks: M({}), wide: {pos: [0, 1.6, 6.5], look: [0, 1.1, 0], fov: 36}},
	storefront: {sign: {p: [0, 2.35, -1.93], w: 5, h: 1}, C: Storefront, marks: M({door: [0, -1.4, 0]}), wide: {pos: [0, 1.6, 7], look: [0, 1.6, -2], fov: 38}},
	warehouse: {bounds: [-7.7, 7.7, -4.7, 8, 5.8], C: Warehouse, marks: M({forklift: [1.35, .95, -.6], right: [1.0, -.1, -.4]}), wide: {pos: [-1, 2.4, 7], look: [0, 1.4, -2], fov: 42}},
	factory: {bounds: [-7.7, 7.7, -4.7, 8, 5.8], C: Factory, marks: M({line: [0, -.6, 0], back_left: [-1.5, -.8, .3], back_right: [1.5, -.8, -.3]}), wide: {pos: [-1, 2.4, 6.5], look: [0, 1.2, -2], fov: 42}},
	trading_floor: {sign: {p: [0, 2.4, -4.88], w: 4, h: 1.4, opt: 'screen'}, bounds: [-7.7, 7.7, -4.7, 8, 4.8], C: TradingFloor, marks: M({desk: [0, -2.0, 0], back_left: [-1.6, -.4, .3], back_right: [1.6, -.4, -.3]}), wide: {pos: [0, 2.6, 6.5], look: [0, 1.2, -2.5], fov: 42}},
	home: {bounds: [-5.7, 5.7, -3.2, 6, 4], C: Home, marks: M({sofa: [-.4, -1.24, 0], sofa_l: [-1.15, -1.24, 0], sofa_r: [.35, -1.24, 0], tv: [-.4, .45, Math.PI], back_left: [-2.2, -.5, .3]}), seats: {sofa: [-.35, -.6], sofa_l: [-1.2, -.55], sofa_r: [.4, -.55]}, wide: {pos: [3.2, 2.0, 3.6], look: [-.9, .9, -.7], fov: 42}},  // from the front corner: from the side, people on the usual marks stood behind one another
	city: {C: City, marks: M({}), wide: {pos: [-14, 12, 18], look: [0, 2, 0], fov: 40}, high: {pos: [0, 30, 8], look: [0, 0, 0], fov: 40}},
	map_room: {ground: (x, z) => x > -4.7 && x < 4.5 && z > -4.7 && z < .9 ? .14 : 0, C: MapRoom, marks: M({corner: [-3.4, -3.2, .6]}), wide: {pos: [0, 9, 6], look: [0, 0, -1], fov: 40}},
	courtroom: {ground: (x, z) => Math.abs(x) < 1.7 && z < -2.85 ? .45 : 0, seats: {judge: null}, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Courtroom, marks: M({judge: [0, -2.95, 0], stand: [2.6, -2.25, -.5], table_l: [-1.4, .6, Math.PI], table_r: [1.4, .6, Math.PI], left: [-2.2, .85, .4], right: [2.2, .85, -.4]}), wide: {pos: [0, 2.2, 5.6], look: [0, 1.3, -1.6], fov: 40}},
	vault: {bounds: [-5.7, 5.7, -3.2, 6, 4], C: Vault, marks: M({table: [0, .2, Math.PI], back_left: [-2.2, -1, .3], back_right: [2.2, -1, -.3]}), wide: {pos: [0, 2.2, 4.4], look: [0, 1, -.9], fov: 38}},
	restaurant: {sign: {p: [0, 3.15, -3.37], w: 3, h: .8}, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Restaurant, marks: M({table: [-2.0, .9, Math.PI / 2], counter: [-.5, -2.27, 0], booth: [1.9, -1.2, Math.PI / 2], left: [-1.3, .1, .4], right: [1.3, .1, -.4], back_left: [-1.3, -.9, .3], back_right: [1.3, -.9, -.3]}), seats: {table: null, booth: null}, wide: {pos: [0, 2.1, 5.6], look: [0, 1, -1], fov: 40}},
	airport: {sign: {p: [3.2, 2.3, .2], w: 2.4, h: .6}, C: Airport, marks: M({gate: [3.2, 1.7, -.3], window: [0, -2.4, Math.PI], left: [-1.6, 0, .4]}), wide: {pos: [0, 1.8, 7], look: [0, 1.4, -3], fov: 42}},
	bank: {sign: {p: [0, 3.3, -3.38], w: 3.4, h: .7}, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Bank, marks: M({teller: [-.2, -2.5, 0], vault: [4.4, -1.8, -.4]}), wide: {pos: [0, 2, 5.6], look: [0, 1.2, -1.5], fov: 40}},
	car_lot: {sign: {p: [0, 3.4, -8.45], w: 5, h: .8}, C: CarLot, marks: M({cars: [0, -1.2, 0], office: [.45, -7.3, 0]}), wide: {pos: [-2, 2.2, 7], look: [0, 1, -3], fov: 42}},
	data_center: {bounds: [-1.9, 1.9, -8, 5, 2.85], C: DataCenter, marks: M({aisle: [0, -1.5, 0], far: [0, -4.5, 0]}), wide: {pos: [0, 1.7, 4], look: [0, 1.2, -4], fov: 44}, high: {pos: [.3, 2.5, 3.8], look: [0, .8, -2.5], fov: 46}},
	port: {C: Port, marks: M({dock: [0, -1, 0]}), wide: {pos: [-3, 3, 8], look: [0, 2, -4], fov: 44}},
	keynote: {sign: {p: [0, 2.6, -2.54], w: 6.6, h: 3.3, opt: 'screen'}, C: Keynote, ground: (x, z) => Math.abs(x) < 4 && z > -2.35 && z < 1.15 ? .3 : 0, marks: M({stage: [0, -.2, 0], stage_l: [-1.6, -.2, .3], stage_r: [1.6, -.2, -.3]}), wide: {pos: [0, 1.6, 7], look: [0, 1.8, -1], fov: 40}},
	...MORE_SETS,
};
export const SET_NAMES = Object.keys(SETS);
