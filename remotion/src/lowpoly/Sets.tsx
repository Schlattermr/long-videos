import React, {useMemo} from 'react';
import * as THREE from 'three';
import {finish, rounded} from './Finish';
import * as D from './Detail';
import {surface, chartTex, boardTex, Surf} from './Surfaces';
import {Decor, Prop} from './Variety';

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
	floor?: string; variant?: number; road?: boolean;  // per-episode floor colour and dressing seed (set by longform/looks.py)
};
export type V3 = [number, number, number];
export type Cam = {pos: V3; look: V3; fov: number};
// bounds: the room's inside [xmin, xmax, zmin, zmax, ceiling] (the camera stays inside it);
// walkway: x of a clear lane from front to back, so people walking to or from a mark behind
// furniture go around it instead of through it.
type SetDef = {C: React.FC<{o: SetOpts; t: number}>; marks: Record<string, [number, number, number]>; wide: Cam; high?: Cam;
	bounds?: [number, number, number, number, number]; walkway?: number};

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

const flat = (color: string, emissive = '#000000') => finish(color, emissive);
const glow = (color: string) => flat('#000000', color);
let seed = 7;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);

export const Box: React.FC<{s: V3; p: V3; c: string; e?: string; r?: number}> = ({s, p, c, e, r = 0}) => (
	<mesh position={p} rotation={[0, r, 0]} material={flat(c, e)} castShadow receiveShadow geometry={rounded(s)} />
);
const Cyl: React.FC<{r: number; h: number; p: V3; c: string; n?: number; rot?: V3}> = ({r, h, p, c, n = 18, rot = [0, 0, 0]}) => (
	<mesh position={p} rotation={rot} material={flat(c)} castShadow><cylinderGeometry args={[r, r, h, n]} /></mesh>
);
const Tree: React.FC<{p: V3; s?: number; c?: string}> = ({p, s = 1, c = '#2f6b4f'}) => (
	<group position={p} scale={s}>
		<Cyl r={.07} h={.7} p={[0, .35, 0]} c="#5b4030" n={10} />
		<mesh position={[0, 1.05, 0]} material={flat(c)} castShadow><icosahedronGeometry args={[.45, 2]} /></mesh>
		<mesh position={[.2, 1.3, .05]} material={flat(c)} castShadow><icosahedronGeometry args={[.28, 2]} /></mesh>
		<mesh position={[-.18, 1.25, -.08]} material={flat(c)} castShadow><icosahedronGeometry args={[.3, 2]} /></mesh>
	</group>
);
const texCache = new Map<string, THREE.Texture>();
export const textTex = (text: string, bg: string, ink: string, w = 1024, h = 200, font = 'Anton') => {
	const k = [text, bg, ink, w, h, font].join('|');
	if (texCache.has(k)) return texCache.get(k)!;
	const c = document.createElement('canvas'); c.width = w; c.height = h;
	const g = c.getContext('2d')!;
	g.fillStyle = bg; g.fillRect(0, 0, w, h); g.fillStyle = ink; g.textAlign = 'center'; g.textBaseline = 'middle';
	const lines = text.split('\n'); const size = Math.min(h * .62 / lines.length, (w * 1.6) / Math.max(...lines.map((l) => l.length), 1));
	g.font = `bold ${Math.round(size)}px ${font}, Impact, sans-serif`;
	lines.forEach((l, i) => g.fillText(l, w / 2, h / 2 + (i - (lines.length - 1) / 2) * size * 1.1 + 4));
	const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.SRGBColorSpace; texCache.set(k, t); return t;
};
const Sign: React.FC<{text: string; p: V3; w: number; h: number; bg: string; ink: string; on?: number}> = ({text, p, w, h, bg, ink, on = 1}) => (
	<mesh position={p}><planeGeometry args={[w, h]} />
		<meshBasicMaterial map={textTex(text, bg, ink, 1024, Math.round(1024 * h / w))} color={new THREE.Color(on, on, on)} toneMapped={false} /></mesh>
);
const SKY: Record<string, string> = {day: '#a9d3f0', dusk: '#f2a65a', night: '#141a33', evening: '#3a2a4a'};
const Light: React.FC<{time?: string; k?: number; warm?: boolean}> = ({time = 'day', k = 1, warm}) => (
	<>
		<hemisphereLight args={[time === 'night' ? '#6f80c9' : warm ? '#fff1dc' : '#eef3ff', time === 'night' ? '#1b1530' : '#3b3450', (time === 'night' ? 1.1 : .95) * k]} />
		<directionalLight position={[3, 7, 5]} intensity={(time === 'night' ? .8 : 1.3) * k} color={time === 'night' ? '#aab8ff' : time === 'dusk' ? '#ffcc99' : '#fff4e0'}
			castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-.0004} shadow-normalBias={.02} shadow-camera-left={-8} shadow-camera-right={8} shadow-camera-top={8} shadow-camera-bottom={-8} />
	</>
);
const Floor: React.FC<{c: string; s?: number; kind?: Surf}> = ({c, s = 40, kind}) => (
	<mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow material={kind ? surface(kind, c, s, s) : flat(c)}><planeGeometry args={[s, s]} /></mesh>
);
const Wall: React.FC<{s: V3; p: V3; c: string; kind?: Surf}> = ({s, p, c, kind}) => (
	<mesh position={p} receiveShadow castShadow geometry={rounded(s)}
		material={kind ? surface(kind, c, s[0] > s[2] ? s[0] : s[2], s[1]) : flat(c)} />
);
// fk / wk: the floor's and the walls' surface (wood, tile, carpet, brick, ...)
const Room: React.FC<{wall: string; floor: string; w?: number; d?: number; h?: number; o?: SetOpts; decor?: number[] | false; fk?: Surf; wk?: Surf}> = ({wall, floor, w = 12, d = 7, h = 4.2, o, decor = false, fk, wk = 'plaster'}) => (
	<group>
		{decor && o?.variant !== undefined ? <Decor variant={o.variant} back={-d / 2} width={w} avoid={decor} /> : null}
		<Floor c={o?.floor ?? floor} kind={fk} />
		<Wall s={[w, h, .2]} p={[0, h / 2, -d / 2]} c={wall} kind={wk} />
		<Wall s={[.2, h, d]} p={[-w / 2, h / 2, 0]} c={wall} kind={wk} />
		<Wall s={[.2, h, d]} p={[w / 2, h / 2, 0]} c={wall} kind={wk} />
		<D.Trim w={w} d={d} h={h} c="#efe9df" />
	</group>
);
const Chair: React.FC<{p: V3; r?: number; c?: string}> = ({p, r = 0, c = '#1b1b22'}) => <D.OfficeChair p={p} r={r} c={c} />;
const Monitor: React.FC<{p: V3; r?: number; glowColor?: string}> = ({p, r = 0, glowColor = '#7fc8f8'}) => <D.Monitor p={p} r={r} glowColor={glowColor} />;

export const Skyline: React.FC<{z?: number; n?: number; tower?: boolean}> = ({z = -14, n = 26, tower = true}) => {
	const blds = useMemo(() => { seed = 11; return Array.from({length: n}, (_, i) => ({x: -13 + i * (27 / n) + rnd() * .3, h: 1.5 + rnd() * 5.5, w: .7 + rnd() * .5, c: ['#27324f', '#2e3b5c', '#222a42'][i % 3], win: Array.from({length: 14}, () => [rnd() - .5, rnd() < .45] as [number, boolean])})); }, [n]);
	return (
		<group position={[0, 0, z]}>
			{blds.map((b, i) => (
				<group key={i} position={[b.x, 0, (i % 3) * .6]}>
					<Box s={[b.w, b.h, b.w]} p={[0, b.h / 2, 0]} c={b.c} />
						<Box s={[b.w + .08, .1, b.w + .08]} p={[0, b.h + .05, 0]} c="#1a2036" />
						{b.h > 4 ? <Box s={[b.w * .6, b.h * .12, b.w * .6]} p={[0, b.h * 1.06 + .1, 0]} c={b.c} /> : null}
						{b.h > 5.5 ? <Box s={[.03, .8, .03]} p={[0, b.h * 1.12 + .5, 0]} c="#888" /> : null}
					{b.win.slice(0, Math.floor(b.h * 2)).map(([x, on], k) => on ? (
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

// ---------------------------------------------------------------- the sets

const Office: SetDef['C'] = ({o}) => (
	<group>
		<color attach="background" args={['#1d2236']} />
		<Light warm time={o.time} />
		<Room wall={o.wall ?? '#d9cdb8'} floor="#6b5a4a" o={o} decor={[-2.5, -1.5, -.5, .5, 1.5, 2.5, 3.2]} />
		<mesh position={[0, 2.4, -3.38]} material={flat(SKY[o.time ?? 'dusk'], o.time === 'night' ? '#141a33' : '#c86b3c')}><planeGeometry args={[6, 2.6]} /></mesh>
		<group position={[0, 1.1, -3.36]} scale={[.42, .26, .3]}><Skyline z={0} /></group>
		<D.WindowFrame w={6} h={2.6} p={[0, 2.4, -3.3]} c="#3b3346" panes={4} />
		<group position={[1.6, 0, -1.4]} rotation={[0, Math.PI, 0]}><D.Desk w={2.6} d={1.1} h={.8} c="#4a2f22" /></group>
		<D.B s={[.25, .3, .02]} p={[2.5, .95, -1.55]} c="#2a2420" r={.3} /><mesh position={[2.5, .95, -1.539]} rotation={[0, .3, 0]} material={flat('#c9b48a')}><planeGeometry args={[.2, .25]} /></mesh>
		<D.Cy r={.04} h={.1} p={[.6, .85, -1.3]} c="#f4f4f4" />
		<Chair p={[1.6, 0, -2.75]} /><Monitor p={[1.2, .83, -1.6]} r={Math.PI} />
		{o.screen ? <Sign text={o.screen} p={[-3.5, 2.2, -3.38]} w={1.8} h={1.1} bg="#ffffff" ink="#2d5fb8" /> : null}
		<D.Plant p={[-4.6, 0, -2.8]} s={1.6} />
	</group>
);

const Boardroom: SetDef['C'] = ({o}) => (
	<group>
		<color attach="background" args={['#161a28']} />
		<Light warm time={o.time} />
		<Room wall={o.wall ?? '#4a5070'} floor="#2b2f3d" o={o} decor={[-1.2, 0, 1.2]} />
		<pointLight position={[0, 3.4, -.4]} intensity={9} distance={9} color="#fff0dc" />
		<group position={[0, 0, -.9]}><D.Table w={4.4} d={1.4} h={.78} c="#5a3a26" /></group>
		{[-1.5, -.5, .5, 1.5].map((x) => <group key={`g${x}`}><D.Cy r={.035} r2={.03} h={.14} p={[x + .3, .85, -1.25]} c="#cfe3ef" /><D.B s={[.21, .005, .29]} p={[x, .785, -1.3]} c="#f4f1ea" /></group>)}
		{[-1.5, -.5, .5, 1.5].map((x) => <Chair key={x} p={[x, 0, -1.9]} />)}
		{[-1.5, -.5, .5, 1.5].map((x) => <Chair key={-x} p={[x, 0, .1]} r={Math.PI} />)}
		<Box s={[3.2, 1.7, .08]} p={[0, 2.3, -3.35]} c="#0d1020" />
		<Sign text={o.screen ?? 'Q3 RESULTS'} p={[0, 2.3, -3.3]} w={3} h={1.55} bg="#0f1830" ink={o.accent ?? '#ffd23f'} />
		{[-4, 4].map((x) => <D.Plant key={x} p={[x, 0, -2.8]} s={1.5} />)}
	</group>
);

const Store: SetDef['C'] = ({o}) => {
	const pal = o.products ?? ['#e63946', '#f4a261', '#2a9d8f', '#e9c46a', '#8d99ae', '#457b9d'];
	return (
		<group>
			<color attach="background" args={['#1a1d2a']} />
			<Light warm />
			<Room wall={o.wall ?? '#e9e4da'} floor="#cfc7b8" w={14} d={9} o={o} />
			{[-3.6, -1.2, 3.6].map((x, k) => (
				<group key={x} position={[x, 0, -1.6]}>
					<D.ShelfUnit len={3.6} rows={4} colors={pal} seed={k + 1} />
				</group>
			))}
			<group position={[1.6, 0, 1.2]}><D.Counter w={1.6} h={.95} c={o.accent ?? '#1b3f99'} /><group position={[.3, .95, 0]} rotation={[0, Math.PI, 0]}><D.Register /></group></group>
			<Sign text={o.sign ?? 'STORE'} p={[0, 3.3, -4.38]} w={6} h={1} bg={o.accent ?? '#1b3f99'} ink={o.signColor ?? '#ffd23f'} />
			{[-3, 0, 3].map((x) => <mesh key={x} position={[x, 4.1, -1]} material={glow('#fff6dc')}><primitive object={rounded([1.4, .05, .4])} attach="geometry" /></mesh>)}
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
			<color attach="background" args={['#0b0d16']} />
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
			<color attach="background" args={[SKY[o.time ?? 'night']]} />
			<fog attach="fog" args={[SKY[o.time ?? 'night'], 10, 30]} />
			<Light time={o.time ?? 'night'} />
			<Floor c={night ? '#2a3047' : '#8a8f99'} s={60} />
			{/* pavement where the cast stands (with its kerb), the road behind it, pavement beyond */}
			<Box s={[60, .02, 7.4]} p={[0, .011, .1]} c={night ? '#3a4058' : '#a3a6ad'} />
			<Box s={[60, .1, .14]} p={[0, .05, -2.66]} c={night ? '#4a5068' : '#c4c6cb'} />
			{road ? <>
				<Box s={[60, .02, 2.6]} p={[0, .01, -3.9]} c={night ? '#1d2235' : '#4a4f5a'} />
				{[-6, -3.5, -1, 1.5, 4, 6.5].map((x) => <Box key={x} s={[.9, .021, .12]} p={[x, .02, -3.9]} c="#c9b46a" />)}
			</> : null}
			{[-5, 5].map((x) => (
				<group key={x} position={[x, 0, -2.5]} rotation={[0, Math.PI, 0]}>
					<D.StreetLamp on={night} />
					{night ? <pointLight position={[0, 2.8, .66]} intensity={7} distance={7} color="#ffbf6b" /> : null}
				</group>
			))}
			<Tree p={[-3, 0, -2.55]} /><Tree p={[2.4, 0, -2.55]} s={1.2} /><Tree p={[6.5, 0, -2.55]} s={.9} />
			<Skyline tower={o.sign === undefined} />
		</group>
	);
};

const Storefront: SetDef['C'] = ({o, t}) => {
	const on = kf(o.lit, t, 1);
	return (
		<group>
			<Street o={{time: o.time ?? 'night', road: false}} t={t} />
			<Box s={[7, 2.8, 2.5]} p={[0, 1.4, -3.2]} c={o.wall ?? '#2b3350'} />
			<mesh position={[-.6, 1.1, -1.94]} material={flat('#000000', '#33467a')}><planeGeometry args={[4.2, 1.5]} /></mesh>
			<D.WindowFrame w={4.2} h={1.5} p={[-.6, 1.1, -1.91]} c="#d8d2c4" panes={3} />
			<D.B s={[1.0, 1.9, .06]} p={[2.3, .95, -1.94]} c="#1c2230" /><D.B s={[.06, .2, .04]} p={[1.95, 1.0, -1.89]} c="#c9ccd2" />
			<D.B s={[1.2, 2.05, .1]} p={[2.3, 1.0, -1.97]} c="#d8d2c4" />
			<D.B s={[6.2, .05, .7]} p={[0, 1.98, -1.62]} c={o.accent ?? '#123a9c'} rx={.32} />
			{[-.6, .6, -1.8, 1.8].map((x) => <D.Cy key={x} r={.06} h={.2} p={[x - .6, .45, -2.05]} c={['#e63946', '#e9c46a', '#2a9d8f', '#f4a261'][Math.abs(Math.round(x * 2)) % 4]} />)}
			<D.Plant p={[-3.2, 0, -1.75]} s={1.2} /><D.Plant p={[3.2, 0, -1.75]} s={1.2} />
			<Sign text={o.sign ?? 'STORE'} p={[0, 2.35, -1.93]} w={5} h={1} bg={o.accent ?? '#123a9c'} ink={o.signColor ?? '#ffd23f'} on={on} />
		</group>
	);
};

const Warehouse: SetDef['C'] = () => (
	<group>
		<color attach="background" args={['#1c1f26']} />
		<Light k={.9} />
		<Room wall="#6d6a63" floor="#8a8781" w={16} d={10} h={6} />
		{[-4.5, -1.5, 1.5, 4.5].map((x) => (
			<group key={x} position={[x, 0, -3]}>
				<D.RackBay w={2.4} levels={3} fill={.9} />
			</group>
		))}
		<group position={[2.6, 0, .8]} rotation={[0, -.6, 0]}>
			<D.Forklift />
		</group>
	</group>
);

const Factory: SetDef['C'] = ({t}) => (
	<group>
		<color attach="background" args={['#1a1c22']} />
		<Light k={.85} />
		<Room wall="#4b5058" floor="#5a5d63" w={16} d={10} h={6} />
		<group position={[0, 0, -1.6]}><D.Conveyor len={9} /></group>
		{Array.from({length: 10}, (_, i) => { const x = ((i * 1.0 + t * .8) % 10) - 5; return Math.abs(x) < 4.4 ? <Box key={i} s={[.5, .36, .5]} p={[x, .96, -1.6]} c="#c49a64" /> : null; })}
		{[-3, 2.5].map((x) => (
			<group key={x} position={[x, 0, -3.2]}>
				<D.Machine />
			</group>
		))}
		{[-4, 0, 4].map((x) => <mesh key={x} position={[x, 5.2, -1]} material={glow('#fff6dc')}><primitive object={rounded([1.4, .05, .4])} attach="geometry" /></mesh>)}
	</group>
);

const TradingFloor: SetDef['C'] = ({o, t}) => {
	const tick = textTex(o.ticker ?? 'DOW -2.3%   NASDAQ -3.1%   S&P 500 -2.7%   ', '#05070d', '#ff5a5a', 2048, 120, 'Inter');
	tick.wrapS = THREE.RepeatWrapping; tick.offset.x = (t * .05) % 1;
	return (
		<group>
			<color attach="background" args={['#0d1018']} />
			<Light k={.8} />
			<Room wall="#1f2433" floor="#2a2e38" w={16} d={10} h={5} />
			{[-2.6, 0, 2.6].map((z, row) => [-4, -2, 0, 2, 4].map((x, k) => (
				<group key={`${row}${k}`} position={[x, 0, z - 1.2]}>
					<D.Desk w={1.7} d={.8} h={.8} c="#3a3f4f" side={k % 2 ? 1 : -1} />
					<Monitor p={[-.35, .8, -.2]} glowColor={(row + k) % 3 ? '#ff5a5a' : '#3ddc84'} />
					<Monitor p={[.35, .8, -.2]} glowColor={(row * 2 + k) % 3 ? '#3ddc84' : '#ff5a5a'} />
				</group>
			)))}
			<mesh position={[0, 3.6, -4.88]}><planeGeometry args={[14, .7]} /><meshBasicMaterial map={tick} toneMapped={false} /></mesh>
			{o.screen ? <Sign text={o.screen} p={[0, 2.4, -4.88]} w={4} h={1.4} bg="#0f1830" ink={o.accent ?? '#ff5a5a'} /> : null}
		</group>
	);
};

const Home: SetDef['C'] = ({o, t}) => (
	<group>
		<color attach="background" args={['#1d1a24']} />
		<Light warm time={o.time ?? 'night'} k={1.15} />
		<pointLight position={[-.4, 1.8, .2]} intensity={5} distance={6} color="#ffe2b8" />
		<Room wall={o.wall ?? '#b89f87'} floor="#7a5c44" o={o} decor={[1.6]} />
		<group position={[-.4, 0, -1.4]}><D.Sofa c="#5a6b8c" w={2.5} /></group>
		<D.B s={[3.2, .01, 2.2]} p={[-.4, .006, -.2]} c="#8a5a4a" rough={1} />
		<group position={[-.4, 0, 1.1]}><D.Table w={1.4} d={.55} h={.42} c="#3a2a1e" leg="#2a1e14" /></group>
		<D.Cy r={.05} h={.1} p={[-.7, .47, 1.1]} c="#f4f4f4" /><D.B s={[.3, .02, .22]} p={[-.1, .43, 1.12]} c="#c1272d" r={.3} />
		<D.B s={[1.8, .45, .4]} p={[-.4, .23, 2.06]} c="#2a1e14" />
		<Box s={[1.8, 1.0, .06]} p={[-.4, 1.0, 2.0]} c="#111" r={Math.PI} />
		<mesh position={[-.4, 1.0, 1.96]} rotation={[0, Math.PI, 0]} material={glow(o.accent ?? '#5b8cff')}><planeGeometry args={[1.7, .92]} /></mesh>
		<pointLight position={[-.4, 1.1, 1.6]} intensity={3 * (.75 + .25 * Math.sin(t * 6.1) * Math.sin(t * 2.3))} distance={4} color={o.accent ?? '#5b8cff'} />
		<group position={[2.6, 0, -2.4]}><Cyl r={.03} h={1.6} p={[0, .8, 0]} c="#333" /><mesh position={[0, 1.7, 0]} material={glow('#ffcf8a')}><coneGeometry args={[.3, .35, 6]} /></mesh><pointLight position={[0, 1.5, .3]} intensity={3} distance={5} color="#ffcf8a" /></group>
		<mesh position={[1.6, 2.2, -3.38]} material={flat(SKY[o.time ?? 'night'])}><planeGeometry args={[1.6, 1.3]} /></mesh>
	</group>
);

const City: SetDef['C'] = ({o}) => {
	const night = (o.time ?? 'dusk') === 'night';
	const ref = React.useRef<THREE.InstancedMesh>(null);
	const N = 30;
	React.useLayoutEffect(() => {
		seed = 31; const mesh = ref.current!; const m = new THREE.Matrix4(); let k = 0;
		const cols = ['#3a4566', '#46507a', '#2f3858', '#55608a'];
		for (let i = 0; i < N; i++) for (let j = 0; j < N; j++) {
			const x = (i - N / 2) * 1.6, z = (j - N / 2) * 1.6; const c = Math.exp(-(x * x + z * z) / 220);
			const h = .4 + rnd() * 1.6 + c * 9 * rnd();
			m.compose(new THREE.Vector3(x, h / 2, z), new THREE.Quaternion(), new THREE.Vector3(1, h, 1));
			mesh.setMatrixAt(k, m); mesh.setColorAt(k, new THREE.Color(cols[k % 4])); k++;
		}
		mesh.instanceMatrix.needsUpdate = true; if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
	}, []);
	return (
		<group>
			<color attach="background" args={[SKY[o.time ?? 'dusk']]} />
			<fog attach="fog" args={[SKY[o.time ?? 'dusk'], 15, 55]} />
			<Light time={o.time ?? 'dusk'} />
			<Floor c={night ? '#1d2235' : '#6b7080'} s={120} />
			<instancedMesh ref={ref} args={[undefined, undefined, N * N]} castShadow><primitive object={rounded([1, 1, 1])} attach="geometry" /><meshStandardMaterial roughness={.72} /></instancedMesh>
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
			<color attach="background" args={['#0c0f1c']} />
			<hemisphereLight args={['#8a9bdc', '#120f1c', .7]} />
			<directionalLight position={[2, 7, 3]} intensity={.9} castShadow shadow-mapSize={[2048, 2048]} shadow-bias={-.0004} shadow-normalBias={.02} />
			<pointLight position={[0, 1.2, 0]} intensity={2 + 10 * lit} distance={9} color={o.accent ?? '#ffc94a'} />
			<Floor c="#151a2c" />
			<instancedMesh ref={ref} args={[undefined, undefined, N]} castShadow><primitive object={rounded([.18, .14, .18])} attach="geometry" /><meshStandardMaterial roughness={.72} /></instancedMesh>
		</group>
	);
};

const Courtroom: SetDef['C'] = ({o}) => (
	<group>
		<color attach="background" args={['#1a1612']} />
		<Light warm k={.9} />
		<Room wall={o.wall ?? '#7a5a3e'} floor="#5a4330" o={o} decor={[0, -.6, .6]} />
		<Box s={[3.4, 1.3, .9]} p={[0, .65, -2.4]} c="#4a2f1e" /><Box s={[3.6, .12, 1]} p={[0, 1.36, -2.4]} c="#3a2416" />
		<Chair p={[0, .45, -2.95]} c="#2a1a10" />
		<Box s={[1.1, 1.0, .8]} p={[2.6, .5, -1.6]} c="#4a2f1e" />
		{[-2.4, -.8, .8, 2.4].map((x) => <group key={x} position={[x, 0, 2.0]} rotation={[0, Math.PI, 0]}><D.Pew w={1.4} c="#3a2416" /></group>)}
		{Array.from({length: 13}, (_, i) => <D.Cy key={`r${i}`} r={.025} h={.7} p={[-3 + i * .5, .35, 1.2]} c="#5a3a22" n={10} />)}
		<D.B s={[6.2, .06, .08]} p={[0, .72, 1.2]} c="#4a2f1e" />
		{[-1, 1].map((sx) => <group key={sx} position={[sx * 2.0, 0, -3]}><D.Cy r={.02} h={2.3} p={[0, 1.15, 0]} c="#c9a24a" n={8} /><D.B s={[.02, .7, .55]} p={[0, 1.95, .28]} c={sx < 0 ? '#2a4a8c' : '#a3302a'} rough={1} /></group>)}
		<Box s={[.9, 1.1, .05]} p={[0, 2.6, -3.38]} c="#c9a24a" />

	</group>
);

const Vault: SetDef['C'] = ({o, t}) => {
	const share = kf(o.stacks, t, 1);
	const bricks = useMemo(() => { const out: V3[] = []; for (let y = 0; y < 6; y++) for (let r = 0; r < 4; r++) for (let c = 0; c < 8; c++) out.push([-1.4 + c * .4, .86 + y * .1, -1.1 + r * .2]); return out; }, []);
	return (
		<group>
			<color attach="background" args={['#14161c']} />
			<Light warm k={.85} />
			<Room wall={o.wall ?? '#4a4e57'} floor="#3a3d45" o={o} decor={[2.8, 2]} />
			<group position={[2.8, 0, -3.3]}><Cyl r={1.3} h={.3} p={[0, 1.5, 0]} c="#9aa0aa" n={40} rot={[Math.PI / 2, 0, 0]} /><Cyl r={.25} h={.4} p={[0, 1.5, .2]} c="#c9cfd8" n={24} rot={[Math.PI / 2, 0, 0]} /></group>
			<Box s={[3.6, .1, 1.4]} p={[0, .76, -.9]} c="#3a241a" />
			<Box s={[3.4, .7, 1.2]} p={[0, .38, -.9]} c="#2b1b12" />
			{bricks.slice(0, Math.round(bricks.length * share)).map((p, i) => <Box key={i} s={[.36, .09, .18]} p={p} c={i % 2 ? '#7fae6b' : '#8fbf78'} />)}
			<pointLight position={[0, 2.6, 0]} intensity={8} distance={6} color="#ffe2a8" />
		</group>
	);
};

const Keynote: SetDef['C'] = ({o}) => (
	<group>
		<color attach="background" args={['#05060b']} />
		<hemisphereLight args={['#6f7bb0', '#05060b', .4]} />
		<spotLight position={[0, 6, 4]} angle={.45} penumbra={.6} intensity={80} distance={14} castShadow />
		<Floor c="#14161f" />
		<Box s={[8, .3, 3.5]} p={[0, .15, -.6]} c="#1d2030" />
		<Box s={[7, 3.6, .1]} p={[0, 2.6, -2.6]} c="#0a0c14" />
		{Array.from({length: 16}, (_, i) => <mesh key={i} position={[-3.75 + i * .5, .2, 1.16]} material={glow('#5b8cff')}><planeGeometry args={[.3, .05]} /></mesh>)}
		<D.B s={[.55, 1.05, .45]} p={[2.6, .82, .3]} c="#1d2030" /><D.B s={[.6, .05, .5]} p={[2.6, 1.37, .28]} c="#2a2e40" rx={-.2} />
		<Sign text={o.screen ?? 'THE NEXT BIG THING'} p={[0, 2.6, -2.54]} w={6.6} h={3.3} bg={o.accent ?? '#101a3a'} ink="#ffffff" />
	</group>
);


const Restaurant: SetDef['C'] = ({o, t}) => (
	<group>
		<color attach="background" args={['#1c1612']} />
		<Light warm time={o.time ?? 'evening'} k={.9} />
		<Room wall={o.wall ?? '#a8573a'} floor="#4a3a2a" o={o} decor={[0]} />
		{[[-2.6, -1.2], [0, -1.6], [2.6, -1.2], [-1.3, .9], [1.3, .9]].map(([x, z], i) => (
			<group key={i} position={[x, 0, z]}>
				<Cyl r={.5} h={.05} p={[0, .745, 0]} c="#e9e4da" /><Cyl r={.05} h={.72} p={[0, .36, 0]} c="#333" /><Cyl r={.25} h={.03} p={[0, .015, 0]} c="#333" />
				{[-1, 1].map((s) => <group key={s}><Cyl r={.12} h={.015} p={[s * .25, .78, 0]} c="#ffffff" /><Cyl r={.035} h={.12} p={[s * .25, .83, .18]} c="#cfe3ef" /></group>)}
				<D.SideChair p={[-.7, 0, 0]} r={Math.PI / 2} c="#5a3a22" /><D.SideChair p={[.7, 0, 0]} r={-Math.PI / 2} c="#5a3a22" />
			</group>
		))}
		<group position={[0, 0, -2.9]}><D.Counter w={4} h={1.05} c="#3a2a1e" top="#2a1e14" /></group>
		{[-1.4, -.5, .4, 1.3].map((x) => <group key={x} position={[x, 0, -2.3]}><Cyl r={.18} h={.06} p={[0, .72, 0]} c="#8a2a1a" /><Cyl r={.03} h={.7} p={[0, .36, 0]} c="#333" /><Cyl r={.16} h={.02} p={[0, .01, 0]} c="#333" /></group>)}
		<Sign text={o.sign ?? 'OPEN'} p={[0, 3.1, -3.38]} w={3} h={.8} bg={o.accent ?? '#c1272d'} ink={o.signColor ?? '#ffffff'} on={.85 + .15 * Math.sin(t * 3)} />
		{[-2, 0, 2].map((x) => <group key={x} position={[x, 3.4, -.5]}><Cyl r={.02} h={.8} p={[0, .3, 0]} c="#333" /><mesh material={glow('#ffcf8a')}><coneGeometry args={[.25, .25, 6]} /></mesh><pointLight position={[0, -.3, 0]} intensity={3} distance={4} color="#ffcf8a" /></group>)}
	</group>
);

const Airport: SetDef['C'] = ({o, t}) => (
	<group>
		<color attach="background" args={[SKY[o.time ?? 'day']]} />
		<Light time={o.time ?? 'day'} />
		<Floor c={o.floor ?? '#b8bcc4'} s={60} />
		<Box s={[16, .2, .2]} p={[0, 3.6, -3]} c="#5a606b" />
		{Array.from({length: 9}, (_, i) => <Box key={i} s={[.12, 3.6, .12]} p={[-8 + i * 2, 1.8, -3]} c="#5a606b" />)}
		<mesh position={[0, 1.8, -3.05]} material={new THREE.MeshStandardMaterial({color: '#9fd0ee', transparent: true, opacity: .35, roughness: .1})}><planeGeometry args={[16, 3.6]} /></mesh>
		<group position={[(t * 1.5) % 30 - 15, 1.4 + Math.max(0, ((t * 1.5) % 30 - 5)) * .12, -9]} scale={1.4}><Prop p={{type: 'plane', pos: [0, 0], color: o.accent ?? '#1d4e89'}} t={t} /></group>
		<group position={[3, 0, -6]} scale={1.2}><Prop p={{type: 'plane', pos: [0, 0], y: .6, color: o.accent ?? '#c1272d'}} t={t} /></group>
		{[-4, -2.6, -1.2].map((x) => [0, 1].map((r) => <D.SideChair key={`${x}${r}`} p={[x, 0, .5 + r * 1.1]} r={Math.PI} c="#2a3a5a" />))}
		<group position={[3.2, 0, 1]}><D.Counter w={1.8} h={.95} c="#2b3350" /></group>
		<Sign text={o.sign ?? 'GATE 12  DELAYED'} p={[3.2, 2.3, .2]} w={2.4} h={.6} bg="#0d1020" ink={o.signColor ?? '#ffd23f'} />
	</group>
);

const Bank: SetDef['C'] = ({o}) => (
	<group>
		<color attach="background" args={['#1a1a1e']} />
		<Light warm k={.95} />
		<Room wall={o.wall ?? '#cbbf9e'} floor="#8a8070" o={o} decor={[-2.4, -.8, .8, 2.4]} />
		{[-3.6, 3.6].map((x) => <group key={x} position={[x, 0, -2.2]}><D.Column h={4.2} /></group>)}
		<group position={[0, 0, -1.8]}><D.Counter w={6} h={1.1} c="#4a3a2a" top="#d9cdb8" /></group>
		{[-2, 0, 2].map((x) => <group key={x}><mesh position={[x, 1.55, -1.75]} material={new THREE.MeshStandardMaterial({color: '#bfe0ee', transparent: true, opacity: .35, roughness: .1})}><planeGeometry args={[1.6, .9]} /></mesh><Box s={[.05, 1, .05]} p={[x - .82, 1.6, -1.75]} c="#b08a3a" /></group>)}
		<Sign text={o.sign ?? 'BANK'} p={[0, 3.3, -3.38]} w={3.4} h={.7} bg={o.accent ?? '#1d3f8f'} ink={o.signColor ?? '#e0b23a'} />
		<group position={[4.4, 0, -2.6]}><Prop p={{type: 'gold_bars', pos: [0, 0], y: .9}} t={0} /><Box s={[.9, .9, .6]} p={[0, .45, 0]} c="#3a3d45" /></group>
	</group>
);

const CarLot: SetDef['C'] = ({o, t}) => (
	<group>
		<color attach="background" args={[SKY[o.time ?? 'day']]} />
		<Light time={o.time ?? 'day'} />
		<Floor c="#6b7080" s={80} />
		{[-6, -3, 0, 3, 6].map((x, i) => [-2.6, -5].map((z, k) => <Prop key={`${x}${z}`} p={{type: 'car', pos: [x, z], rot: Math.PI / 2, color: ['#c1272d', '#e9edf5', '#1d4e89', '#2b2b30', '#e9c46a', '#2a9d8f'][(i + k * 2) % 6]}} t={t} />))}
		{[-7, -3.5, 0, 3.5, 7].map((x, i) => <group key={x} position={[x, 0, -7.5]}><Box s={[.06, 3, .06]} p={[0, 1.5, 0]} c="#888" /><Box s={[.03, .7, .5]} p={[0, 2.7, .28]} c={i % 2 ? '#c1272d' : '#1d4e89'} r={Math.sin(t * 3 + i) * .2} /></group>)}
		<Box s={[6, 3, 3]} p={[0, 1.5, -10]} c={o.wall ?? '#e9edf5'} />
		<mesh position={[-1, 1.2, -8.49]} material={new THREE.MeshStandardMaterial({color: '#2a3a4a', roughness: .1, metalness: .3})}><planeGeometry args={[3.2, 1.8]} /></mesh>
		<D.WindowFrame w={3.2} h={1.8} p={[-1, 1.2, -8.46]} c="#c9ccd2" panes={4} />
		<D.B s={[1, 2.1, .06]} p={[1.9, 1.05, -8.47]} c="#2a3a4a" />
		<Sign text={o.sign ?? 'AUTO SALES'} p={[0, 3.4, -8.45]} w={5} h={.8} bg={o.accent ?? '#c1272d'} ink={o.signColor ?? '#ffffff'} />
	</group>
);

const DataCenter: SetDef['C'] = ({t}) => (
	<group>
		<color attach="background" args={['#070a10']} />
		<hemisphereLight args={['#8aa6dc', '#1a2030', 1.0]} />
		<Floor c="#2a3142" />
		{[0, -2.5, -5].map((z) => <mesh key={`l${z}`} position={[0, 3, z]} material={glow('#cfe0ff')}><primitive object={rounded([.6, .04, 1.6])} attach="geometry" /></mesh>)}
		{[-2.4, 2.4].map((x) => Array.from({length: 7}, (_, i) => <Prop key={`${x}${i}`} p={{type: 'servers', pos: [x, 1.5 - i * 1], rot: x < 0 ? Math.PI / 2 : -Math.PI / 2}} t={t + i + x} />))}
		{[0, -2.5, -5].map((z) => <pointLight key={z} position={[0, 2.6, z]} intensity={9} distance={7} color="#9fc0ff" />)}
	</group>
);

const Port: SetDef['C'] = ({o, t}) => (
	<group>
		<color attach="background" args={[SKY[o.time ?? 'dusk']]} />
		<fog attach="fog" args={[SKY[o.time ?? 'dusk'], 20, 60]} />
		<Light time={o.time ?? 'dusk'} />
		<Floor c="#6a6e76" s={80} />
		<mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, .02, -9]} material={flat('#2a4a6a')}><planeGeometry args={[80, 10]} /></mesh>
		{Array.from({length: 18}, (_, i) => <group key={i} position={[-9 + (i % 6) * 3.4, Math.floor(i / 6) * .8, -5.5 - (i % 3) * .3]}><D.Container c={['#c1272d', '#1d4e89', '#e9c46a', '#2a9d8f', '#f4a261', '#6a4c93'][(i * 7) % 6]} /></group>)}
		<group position={[4, 0, -6]}><Box s={[.4, 7, .4]} p={[-1.5, 3.5, 0]} c="#e0b23a" /><Box s={[.4, 7, .4]} p={[1.5, 3.5, 0]} c="#e0b23a" /><Box s={[6, .4, .5]} p={[0, 7, 0]} c="#e0b23a" />
			<group position={[Math.sin(t * .4) * 2, 6, 0]}><Box s={[.05, 2 + Math.sin(t * .7), .05]} p={[0, -1, 0]} c="#222" /><Box s={[2.4, 1, 1]} p={[0, -2.6 - Math.sin(t * .7), 0]} c="#2a9d8f" /></group></group>
		<Box s={[18, 2.5, 4]} p={[-2, 1, -11]} c="#2b2f3a" />
	</group>
);

// marks: name -> [x, z, rotY]; people face +z (the camera) at rotY 0.
const M = (o: Record<string, [number, number, number]>) => ({left: [-1.3, .4, .4], center: [0, .3, 0], right: [1.3, .4, -.4], back_left: [-1.6, -1, .3], back_right: [1.6, -1, -.3], ...o}) as Record<string, [number, number, number]>;
export const SETS: Record<string, SetDef> = {
	office: {C: Office, marks: M({desk: [1.6, -2.4, 0], window: [-1.2, -2.8, 0]}), wide: {pos: [-1, 1.7, 5.4], look: [.3, 1.2, -.8], fov: 38}, bounds: [-5.7, 5.7, -3.2, 6.5, 4], walkway: -.4},
	boardroom: {walkway: 2.9, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Boardroom, marks: M({head: [0, -2.6, 0], screen: [1.9, -2.6, -.5], seat_l: [-1, -1.9, 0], seat_r: [1, -1.9, 0], near_l: [-1, .2, Math.PI], near_r: [1, .2, Math.PI]}), wide: {pos: [0, 2.3, 4.8], look: [0, 1.2, -1.2], fov: 40}},
	store: {walkway: .4, bounds: [-6.7, 6.7, -4.2, 7, 4], C: Store, marks: M({counter: [1.6, .45, 0], aisle: [-2.4, -.5, .3]}), wide: {pos: [-.5, 2, 6], look: [0, 1.1, -1], fov: 40}},
	aisle: {C: AisleSet, marks: M({left: [-.4, -1, .3], center: [0, -2, 0], right: [.4, -1, -.3], far: [0, -6, 0]}), wide: {pos: [0, 1.6, 3.6], look: [0, 1.2, -6], fov: 42}},
	street: {C: Street, marks: M({}), wide: {pos: [0, 1.6, 6.5], look: [0, 1.1, 0], fov: 36}},
	storefront: {C: Storefront, marks: M({door: [0, -1.4, 0]}), wide: {pos: [0, 1.6, 7], look: [0, 1.6, -2], fov: 38}},
	warehouse: {walkway: 0, bounds: [-7.7, 7.7, -4.7, 8, 5.8], C: Warehouse, marks: M({forklift: [1.8, 1.4, -.6]}), wide: {pos: [-1, 2.4, 7], look: [0, 1.4, -2], fov: 42}},
	factory: {walkway: 0, bounds: [-7.7, 7.7, -4.7, 8, 5.8], C: Factory, marks: M({line: [0, -.6, 0]}), wide: {pos: [-1, 2.4, 6.5], look: [0, 1.2, -2], fov: 42}},
	trading_floor: {walkway: -5, bounds: [-7.7, 7.7, -4.7, 8, 4.8], C: TradingFloor, marks: M({desk: [0, -1.6, 0]}), wide: {pos: [0, 2.6, 6.5], look: [0, 1.2, -2.5], fov: 42}},
	home: {walkway: 2, bounds: [-5.7, 5.7, -3.2, 6, 4], C: Home, marks: M({sofa: [-.4, -1.12, 0], tv: [-.4, 1.4, Math.PI]}), wide: {pos: [3.6, 2.0, .9], look: [-1.2, .9, -.9], fov: 42}},
	city: {C: City, marks: M({}), wide: {pos: [-14, 12, 18], look: [0, 2, 0], fov: 40}, high: {pos: [0, 30, 8], look: [0, 0, 0], fov: 40}},
	map_room: {C: MapRoom, marks: M({corner: [-3.4, -3.2, .6]}), wide: {pos: [0, 9, 6], look: [0, 0, -1], fov: 40}},
	courtroom: {walkway: -2.2, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Courtroom, marks: M({judge: [0, -2.95, 0], stand: [2.6, -1.6, -.5], table_l: [-1.4, .6, Math.PI], table_r: [1.4, .6, Math.PI]}), wide: {pos: [0, 2.2, 5.6], look: [0, 1.3, -1.6], fov: 40}},
	vault: {walkway: 2.3, bounds: [-5.7, 5.7, -3.2, 6, 4], C: Vault, marks: M({table: [0, .2, Math.PI]}), wide: {pos: [0, 2.2, 4.4], look: [0, 1, -.9], fov: 38}},
	restaurant: {walkway: 0, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Restaurant, marks: M({table: [-1.3, .4, 0], counter: [0, -2.4, 0], booth: [2.6, -.7, -.6]}), wide: {pos: [0, 2.1, 5.6], look: [0, 1, -1], fov: 40}},
	airport: {C: Airport, marks: M({gate: [3.2, 1.7, -.3], window: [0, -2.4, Math.PI]}), wide: {pos: [0, 1.8, 7], look: [0, 1.4, -3], fov: 42}},
	bank: {walkway: 3, bounds: [-5.7, 5.7, -3.2, 6.5, 4], C: Bank, marks: M({teller: [0, -2.4, 0], vault: [4.4, -1.8, -.4]}), wide: {pos: [0, 2, 5.6], look: [0, 1.2, -1.5], fov: 40}},
	car_lot: {C: CarLot, marks: M({cars: [0, -1.2, 0], office: [0, -7.6, 0]}), wide: {pos: [-2, 2.2, 7], look: [0, 1, -3], fov: 42}},
	data_center: {C: DataCenter, marks: M({aisle: [0, -1.5, 0], far: [0, -4.5, 0]}), wide: {pos: [0, 1.7, 4], look: [0, 1.2, -4], fov: 44}},
	port: {C: Port, marks: M({dock: [0, -1, 0]}), wide: {pos: [-3, 3, 8], look: [0, 2, -4], fov: 44}},
	keynote: {C: Keynote, marks: M({stage: [0, -.2, 0], stage_l: [-1.6, -.2, .3], stage_r: [1.6, -.2, -.3]}), wide: {pos: [0, 1.6, 7], look: [0, 1.8, -1], fov: 40}},
};
export const SET_NAMES = Object.keys(SETS);
