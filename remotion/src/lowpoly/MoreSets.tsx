import React, {useMemo} from 'react';
import * as THREE from 'three';
import {glass} from './Finish';
import * as D from './Detail';
import {chartTex, boardTex} from './Surfaces';
import {Sign, Light, Floor, Wall, Room, Chair, Tree, textTex, scrollTex, flat, glow, Bg, Fog, SKY, readable} from './Sets';
import type {SetDef, V3} from './Sets';
import {Concept} from './Concept';

// More places for the stories: the garage a company starts in, the TV studio that breaks the
// news, the press conference, the interrogation room, the lab, the mansion, the private jet.
// Every one keeps the middle of the floor (x -2..2, z -1.3..1) clear for the cast and has
// something moving in it, so no shot is a still picture.

// the marks every set has, with this set's own (a set can move the shared ones too)
const M = (o: Record<string, [number, number, number]>) => ({left: [-1.3, .4, .4], center: [0, .3, 0], right: [1.3, .4, -.4], back_left: [-1.6, -1, .3], back_right: [1.6, -1, -.3], ...o}) as Record<string, [number, number, number]>;

// the inside of a tube (a cabin): drawn from inside
const cabinMats = new Map<string, THREE.MeshStandardMaterial>();
const cabinWall = (c: string) => { if (!cabinMats.has(c)) cabinMats.set(c, new THREE.MeshStandardMaterial({color: c, roughness: .7, side: THREE.BackSide})); return cabinMats.get(c)!; };
const rng = (s: number) => () => ((s = (s * 16807) % 2147483647) / 2147483647);

// a roll-up garage door: horizontal panels in a frame, light leaking under it
const GarageDoor: React.FC<{p: V3; w?: number; h?: number; c?: string}> = ({p, w = 4.4, h = 2.6, c = '#d9d6cf'}) => (
	<group position={p}>
		{Array.from({length: 6}, (_, i) => <D.B key={i} s={[w, h / 6 - .03, .06]} p={[0, h / 12 + i * h / 6, 0]} c={c} rough={.6} />)}
		{Array.from({length: 4}, (_, i) => <mesh key={`w${i}`} position={[-w / 2 + w * (i + .5) / 4, h * .78, .035]} material={glass('#cfe6f5', 1, .1)}><planeGeometry args={[w / 4 - .3, .22]} /></mesh>)}
		<D.B s={[.12, h + .1, .14]} p={[-w / 2 - .06, h / 2, 0]} c="#8a8780" />
		<D.B s={[.12, h + .1, .14]} p={[w / 2 + .06, h / 2, 0]} c="#8a8780" />
		<D.B s={[w + .24, .12, .14]} p={[0, h + .06, 0]} c="#8a8780" />
		<D.B s={[.25, .04, .05]} p={[0, .5, .06]} c="#55524c" />
		<mesh position={[0, .012, .5]} rotation={[-Math.PI / 2, 0, 0]} material={glow('#fff2c8')}><planeGeometry args={[w, .05]} /></mesh>
	</group>
);
// a pegboard with tools hung on it
const Pegboard: React.FC<{p: V3; r?: number; w?: number; h?: number}> = ({p, r = 0, w = 2.2, h = 1.1}) => {
	const tools = useMemo(() => { const g = rng(5); return Array.from({length: 11}, (_, i) => ({x: -w / 2 + .18 + i * (w - .36) / 10, y: (g() - .5) * h * .4, l: .18 + g() * .3, c: ['#c1272d', '#2a2e38', '#e9c46a', '#8a9099'][i % 4]})); }, [w, h]);
	return (
		<group position={p} rotation={[0, r, 0]}>
			<D.B s={[w, h, .03]} p={[0, 0, 0]} c="#b9946a" rough={.9} />
			{tools.map((t, i) => <group key={i} position={[t.x, t.y, .04]}>
				<D.B s={[.025, t.l, .02]} p={[0, -t.l / 2, 0]} c="#9aa0aa" rough={.35} />
				<D.B s={[.06, .09, .035]} p={[0, -.02, 0]} c={t.c} />
			</group>)}
		</group>
	);
};
// a TV studio camera on a pedestal, its red tally light on when it is "live"
const StudioCamera: React.FC<{p: V3; r?: number; live?: boolean}> = ({p, r = 0, live}) => (
	<group position={p} rotation={[0, r, 0]}>
		<D.Cy r={.28} r2={.32} h={.12} p={[0, .06, 0]} c="#2a2e38" n={16} />
		{[0, 1, 2].map((k) => <D.B key={k} s={[.06, .04, .45]} p={[Math.sin(k * 2.1) * .2, .04, Math.cos(k * 2.1) * .2]} r={k * 2.1} c="#1b1d24" />)}
		<D.Cy r={.06} h={1.1} p={[0, .65, 0]} c="#5a606b" n={12} />
		<D.B s={[.3, .32, .62]} p={[0, 1.35, 0]} c="#1b1d24" rough={.4} />
		<D.Cy r={.11} h={.3} p={[0, 1.35, .45]} rot={[Math.PI / 2, 0, 0]} c="#0d0e12" n={16} />
		<D.B s={[.26, .2, .04]} p={[0, 1.38, -.33]} c="#0d0e12" />
		<mesh position={[0, 1.38, -.355]} rotation={[0, Math.PI, 0]} material={glow('#5f8fd0')}><planeGeometry args={[.22, .15]} /></mesh>
		<mesh position={[0, 1.54, .1]} material={live ? glow('#ff2a2a') : flat('#3a0d0d')}><sphereGeometry args={[.03, 8, 6]} /></mesh>
		{[-1, 1].map((s) => <D.Cy key={s} r={.015} h={.5} p={[s * .22, 1.25, -.45]} rot={[.9, 0, 0]} c="#9aa0aa" n={6} />)}
	</group>
);
// a flag on a pole
const Flag: React.FC<{p: V3; c: string; c2?: string; t?: number}> = ({p, c, c2 = '#ffffff', t = 0}) => (
	<group position={p}>
		<D.Cy r={.025} h={2.4} p={[0, 1.2, 0]} c="#c9a24a" n={8} />
		<mesh position={[0, 2.42, 0]} material={flat('#c9a24a')}><sphereGeometry args={[.05, 10, 8]} /></mesh>
		<D.Cy r={.18} r2={.22} h={.06} p={[0, .03, 0]} c="#2a2e38" n={14} />
		{[0, 1, 2].map((k) => <D.B key={k} s={[.03, .28, .6]} p={[0, 2.12 - k * .28, .32]} r={Math.sin(t * 1.4 + k) * .12} c={k === 1 ? c2 : c} rough={.9} />)}
	</group>
);
// a bunch of microphones on a podium, from different stations (coloured flags on them)
const MicBunch: React.FC<{p: V3}> = ({p}) => (
	<group position={p}>
		{['#c1272d', '#1d4e89', '#e9c46a', '#2a9d8f', '#f4f4f4', '#6a4c93', '#f4a261'].map((c, i) => {
			const a = (i - 3) * .16;
			return <group key={i} rotation={[-.55, a, 0]}>
				<D.Cy r={.012} h={.32} p={[0, .16, 0]} c="#16181f" n={6} />
				<D.Cy r={.028} h={.09} p={[0, .34, 0]} c="#22252f" n={10} />
				<D.B s={[.07, .05, .07]} p={[0, .27, 0]} c={c} />
			</group>;
		})}
	</group>
);
// a news photographer's camera: it fires a flash now and then
const flashOn = (t: number, seed: number) => { const k = Math.floor(t * 2.3 + seed * 7.1); const f = Math.abs(Math.sin(k * 12.9898 + seed) * 43758.5453) % 1; return f < .22 && (t * 2.3 + seed * 7.1) % 1 < .12; };
const PressCamera: React.FC<{p: V3; r?: number; t: number; seed: number}> = ({p, r = 0, t, seed}) => {
	const on = flashOn(t, seed);
	return (
		<group position={p} rotation={[0, r, 0]}>
			<D.B s={[.16, .11, .09]} p={[0, 0, 0]} c="#16181f" />
			{[0, 1, 2].map((k) => <D.Seg key={k} a={[0, -.06, 0]} b={[Math.sin(k * 2.1) * .3, -p[1], Math.cos(k * 2.1) * .3]} r={.012} c="#22252f" />)}
			<D.Cy r={.04} h={.12} p={[0, 0, .1]} rot={[Math.PI / 2, 0, 0]} c="#0d0e12" n={12} />
			<D.B s={[.07, .05, .05]} p={[0, .09, .02]} c={on ? '#ffffff' : '#2a2e38'} />
			{on ? <pointLight position={[0, .1, .3]} intensity={14} distance={5} color="#eef4ff" /> : null}
		</group>
	);
};
// a step-and-repeat backdrop: the organiser's name over and over
const backdropTex = (text: string, bg: string) => {
	const W = 1024, H = 512, cv = document.createElement('canvas'); cv.width = W; cv.height = H;
	const g = cv.getContext('2d')!; g.fillStyle = bg; g.fillRect(0, 0, W, H);
	g.fillStyle = readable(bg, '#ffffff'); g.globalAlpha = .85; g.textAlign = 'center'; g.textBaseline = 'middle';
	// the name repeated in rows, spaced by its own width so a long name never runs into the next
	// (a fixed spacing overlapped 'FEDERAL TRADE COMMISSION' with itself)
	let size = 30; g.font = `bold ${size}px Inter, sans-serif`;
	const tw = g.measureText(text).width;
	if (tw > W * .42) { size *= W * .42 / tw; g.font = `bold ${size}px Inter, sans-serif`; }
	const step = g.measureText(text).width + 70;
	for (let y = 0; y < 6; y++) for (let x = -step + (y % 2) * step / 2; x < W + step; x += step) g.fillText(text, x, 45 + y * 85);
	const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace; return t;
};
// an oval aircraft window with sky and clouds going past
// a cloud's way across a window, -.7 to .7: it swells and thins out inside the glass
const cloudU = (t: number, i: number) => ((t * .3 + i * .37) % 1.4) - .7;
const JetWindow: React.FC<{p: V3; side: 1 | -1; t: number; i: number; sky?: string}> = ({p, side, t, i, sky = '#9fcff2'}) => (
	<group position={p} rotation={[.26, -side * Math.PI / 2, 0, 'YXZ']}>   {/* leaning with the curved wall, or the wall cuts its top off */}
		<mesh scale={[.75, 1, 1]} material={flat('#e9e4da')}><circleGeometry args={[.25, 24]} /></mesh>
		<mesh position={[0, 0, .005]} scale={[.62, .85, 1]} material={glow(sky)}><circleGeometry args={[.25, 24]} /></mesh>
		{sky === '#9fcff2' ? <mesh position={[cloudU(t, i) * .1 * side, -.05, .008]} scale={[1.6 * (1 - (cloudU(t, i) / .7) ** 2) + .001, .5, 1]} material={glow('#ffffff')}><circleGeometry args={[.05, 10]} /></mesh> : null}
	</group>
);
// a beaker or flask with coloured liquid
const Glassware: React.FC<{p: V3; c: string; kind?: number}> = ({p, c, kind = 0}) => (
	<group position={p}>
		{kind === 0 ? <>
			<D.Cy r={.045} h={.13} p={[0, .065, 0]} c="#cfe6f5" mat={glass('#d8ecf7', .35, .05)} n={14} />
			<D.Cy r={.04} h={.07} p={[0, .035, 0]} c={c} n={14} />
		</> : <>
			<D.Cy r={.015} r2={.06} h={.12} p={[0, .06, 0]} c="#cfe6f5" mat={glass('#d8ecf7', .35, .05)} n={14} />
			<D.Cy r={.03} r2={.058} h={.05} p={[0, .025, 0]} c={c} n={14} />
			<D.Cy r={.015} h={.08} p={[0, .16, 0]} c="#cfe6f5" mat={glass('#d8ecf7', .35, .05)} n={10} />
		</>}
	</group>
);
const Microscope: React.FC<{p: V3; r?: number}> = ({p, r = 0}) => (
	<group position={p} rotation={[0, r, 0]}>
		<D.B s={[.16, .03, .2]} p={[0, .015, 0]} c="#e9e4da" />
		<D.B s={[.04, .25, .05]} p={[0, .14, -.07]} c="#e9e4da" rx={.2} />
		<D.Cy r={.025} h={.2} p={[0, .26, .0]} rot={[.5, 0, 0]} c="#22252f" n={10} />
		<D.B s={[.1, .015, .1]} p={[0, .11, .02]} c="#22252f" />
	</group>
);
// a crystal chandelier: rings of glass drops round a candle-lit frame
const Chandelier: React.FC<{p: V3; t: number}> = ({p, t}) => (
	<group position={p}>
		<D.Cy r={.012} h={.7} p={[0, -.35, 0]} c="#c9a24a" n={6} />
		{[[.55, -.8, 14], [.38, -1.0, 10], [.2, -1.15, 6]].map(([r, y, n], k) => <group key={k}>
			<mesh position={[0, y, 0]} rotation={[Math.PI / 2, 0, 0]} material={flat('#c9a24a')}><torusGeometry args={[r, .012, 6, 30]} /></mesh>
			{Array.from({length: n}, (_, i) => <mesh key={i} position={[Math.cos(i / n * 6.283) * r, y - .08 - Math.sin(t * 2 + i) * .003, Math.sin(i / n * 6.283) * r]} material={glass('#f2f8ff', .7, .02)}><octahedronGeometry args={[.035, 0]} /></mesh>)}
			{Array.from({length: Math.round(n / 2)}, (_, i) => <mesh key={`c${i}`} position={[Math.cos(i / (n / 2) * 6.283) * r, y + .06, Math.sin(i / (n / 2) * 6.283) * r]} material={glow('#ffe3a6')}><sphereGeometry args={[.02, 6, 4]} /></mesh>)}
		</group>)}
		<pointLight position={[0, -1, 0]} intensity={6} distance={7} color="#ffe3a6" />
	</group>
);
// a fireplace with a fire that flickers
const Fireplace: React.FC<{p: V3; t: number}> = ({p, t}) => {
	const f = .75 + .25 * Math.sin(t * 9) * Math.sin(t * 5.3 + 1);
	return (
		<group position={p}>
			<D.B s={[2.0, 1.3, .35]} p={[0, .65, 0]} c="#ece7de" rough={.3} />
			<D.B s={[2.3, .1, .45]} p={[0, 1.35, .03]} c="#ece7de" rough={.3} />
			<D.B s={[1.1, .75, .2]} p={[0, .45, .1]} c="#1a1410" />
			{[0, 1, 2].map((k) => <mesh key={k} position={[(k - 1) * .25, .25 + Math.sin(t * 7 + k) * .03, .21]} scale={[1, 1.4 + Math.sin(t * 6 + k * 2) * .3, 1]} material={glow(k === 1 ? '#ffb347' : '#ff7a2a')}><coneGeometry args={[.12, .35, 6]} /></mesh>)}
			<pointLight position={[0, .5, .6]} intensity={5 * f} distance={4} color="#ff9a4a" />
		</group>
	);
};
const Piano: React.FC<{p: V3; r?: number}> = ({p, r = 0}) => (
	<group position={p} rotation={[0, r, 0]}>
		<D.B s={[1.5, .32, 1.9]} p={[0, .85, 0]} c="#0b0b0e" rough={.15} />
		<D.B s={[1.45, .03, 1.85]} p={[.05, 1.35, -.15]} rz={.0} rx={-.45} c="#0b0b0e" rough={.15} />
		<D.Cy r={.012} h={.55} p={[.55, 1.25, .15]} rot={[-.2, 0, 0]} c="#0b0b0e" n={6} />
		<D.B s={[1.4, .05, .18]} p={[0, .9, 1.02]} c="#f4f1e8" />
		{Array.from({length: 20}, (_, i) => i % 7 === 2 || i % 7 === 6 ? null : <D.B key={i} s={[.03, .03, .1]} p={[-.66 + i * .07, .93, .99]} c="#0b0b0e" />)}
		{[[-.6, -.8], [.6, -.8], [0, .8]].map(([x, z], i) => <D.Cy key={i} r={.04} h={.7} p={[x, .35, z]} c="#0b0b0e" n={8} />)}
		<D.B s={[.7, .45, .3]} p={[0, .25, 1.45]} c="#0b0b0e" rough={.15} />
	</group>
);
const JetSeat: React.FC<{p: V3; r?: number; c?: string}> = ({p, r = 0, c = '#e8dcc4'}) => (
	<group position={p} rotation={[0, r, 0]}>
		<D.B s={[.62, .2, .6]} p={[0, .42, 0]} c={c} rough={.55} />
		<D.B s={[.62, .75, .16]} p={[0, .85, -.25]} c={c} rough={.55} />
		<D.B s={[.3, .18, .12]} p={[0, 1.3, -.25]} c={c} rough={.55} />
		{[-1, 1].map((s) => <D.B key={s} s={[.1, .16, .5]} p={[s * .33, .6, 0]} c="#6b4a30" rough={.3} />)}
		<D.Cy r={.2} r2={.25} h={.32} p={[0, .16, 0]} c="#3a3a40" n={12} />
	</group>
);

const Garage: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={'#1b1a18'} />
		<Light warm k={.85} time={o.time ?? 'day'} />
		<Room wall={o.wall ?? '#bdb6a8'} floor="#7d7a74" w={11} d={7} h={3.4} o={o} fk="concrete" wk="plaster" />
		<GarageDoor p={[.6, 0, -3.38]} />
		<D.B s={[.12, 3.4, 2.4]} p={[-5.4, 1.7, 0]} c="#9a948a" />
		{/* the workbench and pegboard on the left */}
		<group position={[-4.6, 0, -1.6]} rotation={[0, Math.PI / 2, 0]}>
			<D.B s={[2.6, .08, .75]} p={[0, .92, 0]} c="#9a6a3e" rough={.8} />
			{[-1.2, 1.2].map((x) => [-.3, .3].map((z) => <D.B key={`${x}${z}`} s={[.08, .9, .08]} p={[x, .45, z]} c="#6b4a30" />))}
			<D.B s={[2.5, .04, .7]} p={[0, .25, 0]} c="#8a5e36" />
			<Pegboard p={[0, 1.75, -.38]} w={2.4} />
			<D.Laptop p={[-.5, .96, .05]} glow="#7fc8f8" />
			<D.Mug p={[.2, .96, .15]} c="#c1272d" />
			<D.PaperStack p={[.6, .96, 0]} n={8} />
			{[0, 1, 2].map((k) => <D.B key={k} s={[.32, .22, .28]} p={[.95 - k * .02, .38 + k * .23, .05]} c={['#c49a64', '#b58a55', '#d1a874'][k]} />)}
		</group>
		{/* the founders' folding table with screens at the back right */}
		<group position={[3, 0, -2.3]}>
			<D.B s={[2.0, .05, .8]} p={[0, .74, 0]} c="#e9e4da" />
			{[-.9, .9].map((x) => <D.B key={x} s={[.05, .72, .7]} p={[x, .36, 0]} c="#9aa0aa" />)}
			<D.Monitor p={[-.5, .76, -.15]} glowColor="#3ddc84" />
			<D.Laptop p={[.4, .77, .05]} glow="#9fd0ff" />
			<D.Mug p={[.85, .77, .2]} />
			<Chair p={[-.5, 0, .7]} r={Math.PI} c="#2a2e38" />
		</group>
		{/* pizza boxes, a mini fridge, an old sofa, storage shelves */}
		{[0, 1, 2].map((k) => <D.B key={k} s={[.4, .045, .4]} p={[4.6, .03 + k * .05, -.6]} r={k * .2} c="#d8c39a" />)}
		<D.B s={[.55, .85, .55]} p={[4.9, .43, -2.9]} c="#f1f1ee" rough={.3} />
		<group position={[4.2, 0, 1.6]} rotation={[0, -Math.PI / 2, 0]}><D.Sofa c="#6b5a7a" w={2} /></group>
		{/* (its back to the wall: turned the other way it stood half through it) */}
		<group position={[-5.32, 0, 1.4]}><D.ShelfUnit len={2} rows={4} colors={['#c49a64', '#5a7a9a', '#b58a55', '#8a9099']} body="#6b6b70" double={false} /></group>
		<D.Whiteboard p={[5.4, 1.6, -.6]} r={-Math.PI / 2} seed={4} />
		<D.Pendant p={[-1.2, 3.4, -.6]} drop={.9} kind="dome" c="#2a2e38" light={4} />
		<D.Pendant p={[1.8, 3.4, -.6]} drop={.9} kind="dome" c="#2a2e38" light={4} />
		<D.Extinguisher p={[-5.3, 0, -3.1]} r={Math.PI / 2} />
		<D.Rug p={[0, .005, -.2]} w={3} d={2} c="#7a3a2e" border="#c9a24a" />
		<Sign text={o.sign ?? 'WORKSHOP'} p={[-2.6, 2.75, -3.37]} w={1.4} h={.45} bg={o.accent ?? '#1d4e89'} ink="#ffffff" area={o.area} />
		<D.WallClock p={[3.6, 2.7, -3.38]} t={t} />
	</group>
);

const Newsroom: SetDef['C'] = ({o, t}) => {
	const tick = scrollTex(textTex(o.ticker ?? 'BREAKING NEWS   LIVE COVERAGE   MORE TO COME   ', '#b4121b', '#ffffff', 2048, 120, 'Inter'), t * .06);
	return (
		<group>
			<Bg c={'#05070f'} />
			<hemisphereLight args={['#7f9ad0', '#0a0c18', .55]} />
			<spotLight position={[0, 5.5, 4]} angle={.6} penumbra={.7} intensity={70} distance={14} castShadow />
			{/* the key lights on the desk: the spot's beam lands in front of it, and whoever read the news was a dark shape */}
			{[-1, 1].map((s) => <pointLight key={`key${s}`} position={[s * 1.7, 2.6, .1]} intensity={7} distance={6} color="#eef2ff" />)}
			<pointLight position={[-2.3, 2.5, -1.1]} intensity={4} distance={4} color="#eef2ff" />   {/* (whoever presents at the wall, to the side of the desk) */}
			<Floor c="#141a2c" kind="tile" />
			{/* the video wall behind the desk: the headline, a chart, a city */}
			<D.B s={[9, 4.2, .2]} p={[0, 2.1, -3.6]} c="#0a0d18" />
			<Sign text={o.screen ?? 'BREAKING NEWS'} p={[0, 2.55, -3.48]} w={4.6} h={2.2} bg={o.accent ?? '#0f2a5a'} ink="#ffffff" area={o.area} />
			<D.Screen p={[-3.4, 2.55, -3.48]} w={2.0} h={2.2} map={chartTex(4, true)} />
			<D.Screen p={[3.4, 2.55, -3.48]} w={2.0} h={2.2} map={boardTex(['LIVE', 'NEW YORK', 'MARKETS', 'DEVELOPING'], '#ffffff', '#101a34')} />
			<mesh position={[0, 1.22, -3.47]}><planeGeometry args={[8.8, .32]} /><meshBasicMaterial map={tick} /></mesh>
			{/* the anchor desk, curved, glowing along its edge */}
			{[-1, 0, 1].map((k) => <group key={k} position={[k * 1.45, 0, -1.6 + Math.abs(k) * .35]} rotation={[0, -k * .35, 0]}>
				<D.B s={[1.5, .78, .6]} p={[0, .39, 0]} c="#1b2442" rough={.3} />
				<D.B s={[1.56, .05, .7]} p={[0, .8, -.04]} c="#dfe6f2" rough={.2} />
				<mesh position={[0, .55, .305]} material={glow(o.accent ?? '#2f6bff')}><planeGeometry args={[1.5, .04]} /></mesh>
			</group>)}
			<D.Laptop p={[.5, .83, -1.75]} r={Math.PI} glow="#9fd0ff" />
			<D.PaperStack p={[-.4, .83, -1.55]} n={4} />
			<D.Mug p={[-.9, .83, -1.6]} c="#1d4e89" />
			{[-1, 1].map((s) => <Chair key={s} p={[s * .9, 0, -2.3]} c="#1b1b22" />)}
			{/* studio cameras, lights and a floor monitor */}
			<StudioCamera p={[-3, 0, 2.2]} r={.45 + Math.PI} live={Math.sin(t * .3) > 0} />
			<StudioCamera p={[3.2, 0, 1.8]} r={-.5 + Math.PI} live={Math.sin(t * .3) <= 0} />
			<D.Truss p={[0, 4.6, 0]} len={9} lights={7} aim={.7} />
			<D.Truss p={[0, 4.6, -2.4]} len={9} lights={5} aim={.2} />
			{[-1, 1].map((s) => <D.Seg key={s} a={[s * 4.5, 4.6, 0]} b={[s * 4.5, 0, 0]} r={.04} c="#5a606b" />)}
			<group position={[4.6, 0, -.8]} rotation={[0, -1.2, 0]}><D.B s={[.6, .4, .1]} p={[0, 1.2, 0]} c="#16181f" /><mesh position={[0, 1.2, .06]} material={glow('#5f8fd0')}><planeGeometry args={[.52, .32]} /></mesh><D.Cy r={.03} h={1} p={[0, .5, 0]} c="#5a606b" /></group>
			<D.Plant p={[-4.4, 0, -2.6]} s={1.3} />
		</group>
	);
};

const PressConference: SetDef['C'] = ({o, t}) => {
	const tex = useMemo(() => backdropTex((o.sign ?? 'PRESS BRIEFING').toUpperCase(), o.accent ?? '#173b7a'), [o.sign, o.accent]);
	return (
		<group>
			<Bg c={'#101218'} />
			<Light k={.9} />
			<Room wall={o.wall ?? '#c9c2b4'} floor="#3a3f4f" w={12} d={8} h={4.2} o={o} fk="carpet" wk="panel" />
			<mesh position={[0, 2.0, -3.85]}><planeGeometry args={[6.4, 3.4]} /><meshStandardMaterial map={tex} roughness={.9} /></mesh>
			{/* the podium with the microphones, flags either side */}
			<group position={[0, 0, -2.4]} userData={{stays: true}}>
				<D.B s={[.9, 1.15, .55]} p={[0, .58, 0]} c="#5a3a26" rough={.4} />
				<D.B s={[1.0, .06, .7]} p={[0, 1.18, .02]} c="#6b4a30" rx={-.15} />
				<mesh position={[0, .7, .28]} material={flat('#c9a24a')}><circleGeometry args={[.2, 24]} /></mesh>
				<MicBunch p={[0, 1.2, .25]} />
				<D.Cy r={.035} h={.16} p={[.35, 1.29, -.05]} c="#cfe3ef" mat={glass('#d8ecf7', .4, .05)} />
			</group>
			<Flag p={[-2.4, 0, -3.3]} c={o.accent ?? '#1d4e89'} t={t} />
			<Flag p={[2.4, 0, -3.3]} c="#c1272d" c2="#f4f4f4" t={t + 1} />
			{/* rows of reporters' chairs, a camera riser at the back, photographers' cameras flashing */}
			{[1.6, 2.6, 3.5].map((z, r) => [-3.2, -2.4, -1.6, 1.6, 2.4, 3.2].map((x) => <D.SideChair key={`${r}${x}`} p={[x, 0, z]} r={Math.PI} c="#2a2e38" />))}
			<group position={[4.6, 0, 3.0]} rotation={[0, -.9, 0]}>
				<D.B s={[2.2, .35, 1.2]} p={[0, .18, 0]} c="#2a2e38" />
				{[-.6, .6].map((x) => <group key={x} position={[x, .35, 0]} rotation={[0, Math.PI, 0]}><D.Cy r={.02} h={1.2} p={[0, .6, 0]} c="#16181f" n={6} /><D.B s={[.22, .18, .4]} p={[0, 1.3, .05]} c="#16181f" /></group>)}
			</group>
			{[[-4.6, 1.35, -1.8, .5], [-4.2, 1.5, 0, .8], [4.4, 1.4, -1.5, -.5], [4.7, 1.5, .4, -.8], [-3.6, 1.45, 1.0, .9]].map(([x, y, z, r], i) => <PressCamera key={i} p={[x, y, z]} r={r + Math.PI} t={t} seed={i + 1} />)}
			{[-1, 1].map((s) => <D.Speaker key={s} p={[s * 3.6, 0, -3.3]} h={1.4} r={-s * .2} />)}
			<D.Truss p={[0, 4.0, -1.0]} len={8} lights={5} aim={.5} />
		</group>
	);
};

const Interrogation: SetDef['C'] = ({o, t}) => {
	// what the lamp shines at: the table under it (a spot light left alone aims at the middle of the room, so it lit
	// the detective's side and left the suspect in the dark)
	const under = useMemo(() => new THREE.Object3D(), []);
	return (
	<group>
		<primitive object={under} position={[0, 0, -.6]} />
		<Bg c={'#08090c'} />
		<hemisphereLight args={['#9aa3b8', '#2a2c34', .75]} />
		<Room wall={o.wall ?? '#5c6168'} floor="#3a3d42" w={7} d={6} h={3.2} front={4.8} o={o} fk="concrete" wk="concrete" />
		{/* the one lamp over the table */}
		<group position={[0, 3.2, -.6]}>
			<D.Cy r={.01} h={1.0} p={[0, -.5, 0]} c="#111" n={6} />
			<mesh position={[0, -1.1, 0]} material={flat('#2a2e38')}><coneGeometry args={[.32, .3, 16, 1, true]} /></mesh>
			<mesh position={[0, -1.2, 0]} material={glow('#fff3d0')}><sphereGeometry args={[.06, 10, 8]} /></mesh>
			<spotLight target={under} position={[0, -1.15, 0]} angle={1.0} penumbra={.5} intensity={15 * (.96 + .04 * Math.sin(t * 40))} distance={6} castShadow />
		</group>
		{/* a soft light from the camera's side: whoever stands outside the lamp's cone was a black shape */}
		<pointLight position={[.4, 2.4, 3]} intensity={13} distance={8} color="#c9d4ee" />
		<pointLight position={[1.5, 2.3, -.8]} intensity={3.5} distance={3.6} color="#c9d4ee" />   {/* (it hardly reaches the door) */}
		<D.B s={[1.6, .06, .9]} p={[0, .76, -.6]} c="#8a9099" rough={.35} />
		{[-.75, .75].map((x) => [-1, -.2].map((z) => <D.Cy key={`${x}${z}`} r={.025} h={.74} p={[x, .37, z]} c="#5a606b" n={8} />))}
		<D.SideChair p={[0, 0, -1.4]} c="#5a606b" />
		<D.SideChair p={[0, 0, .25]} r={Math.PI} c="#5a606b" />
		<D.B s={[.32, .03, .24]} p={[-.3, .8, -.5]} r={.15} c="#e9c46a" />
		<D.Cy r={.04} r2={.035} h={.1} p={[.45, .84, -.7]} c="#f4f4f4" n={10} />
		<D.B s={[.12, .03, .2]} p={[.15, .8, -.75]} c="#16181f" />
		{/* the one-way mirror, the door, the camera in the corner */}
		<D.B s={[.06, 1.4, 3.2]} p={[-3.38, 1.7, -.4]} c="#0b0d12" rough={.05} />
		<D.B s={[.08, 1.5, 3.3]} p={[-3.4, 1.7, -.4]} c="#3a3d42" />
		{/* (standing out of the wall: its face lay exactly in the wall's and the two flickered through each other) */}
		<D.B s={[1.0, 2.1, .08]} p={[2, 1.05, -2.89]} c="#4a4e55" />
		<D.B s={[.35, .25, .02]} p={[2, 1.65, -2.845]} c="#9fb4c9" rough={.1} />
		<D.B s={[.06, .04, .14]} p={[2.38, 1.05, -2.83]} c="#c9cfd8" />
		<D.SecurityCam p={[3.35, 2.9, -2.8]} r={-Math.PI / 4} />
		<mesh position={[3.25, 2.95, -2.68]} material={Math.sin(t * 3) > 0 ? glow('#ff2a2a') : flat('#3a0d0d')}><sphereGeometry args={[.02, 6, 4]} /></mesh>
		<D.WallClock p={[0, 2.6, -2.88]} t={t} />
	</group>
	);
};

const Lab: SetDef['C'] = ({o, t}) => {
	const liquids = ['#3ddc84', '#5b8cff', '#ff5a5a', '#e9c46a', '#b07cff', '#2ad4d4'];
	return (
		<group>
			<Bg c={'#e6ebf0'} />
			<Light k={1.05} />
			<Room wall={o.wall ?? '#e9eef2'} floor="#cfd6dd" o={o} fk="tile" wk="plaster" />
			{/* two island benches, glassware and microscopes on them, shelves of reagents over them */}
			{[-3.3, 3.3].map((x, b) => <group key={x} position={[x, 0, -.4]}>
				<D.B s={[2.2, .86, .9]} p={[0, .43, 0]} c="#f1f3f5" />
				<D.B s={[2.3, .05, 1.0]} p={[0, .885, 0]} c="#22252f" rough={.25} />
				{Array.from({length: 6}, (_, i) => <Glassware key={i} p={[-.9 + i * .34, .91, (i % 2 ? .2 : -.15)]} c={liquids[(i + b * 2) % 6]} kind={i % 2} />)}
				<Microscope p={[b ? -.75 : .75, .91, .25]} r={b ? .4 : -.4} />
			</group>)}
			{/* the fume hood with its sash glowing, a centrifuge, a fridge, a biohazard bin */}
			<group position={[2.3, 0, -3.1]}>
				<D.B s={[2.0, 2.3, .8]} p={[0, 1.15, 0]} c="#dfe4ea" />
				<mesh position={[0, 1.35, .41]} material={glow('#cfefff')}><planeGeometry args={[1.7, .9]} /></mesh>
				<D.B s={[1.75, .04, .05]} p={[0, 1.82, .43]} c="#9aa0aa" />
				{[0, 1, 2].map((i) => <Glassware key={i} p={[-.5 + i * .5, .93, .1]} c={liquids[i + 2]} kind={1} />)}
			</group>
			<group position={[-1.8, 0, -3.0]}><D.Machine c="#e9eef2" screen="#9fe3c0" /></group>
			<D.Fridge p={[-4.9, 0, -2.9]} doors={1} seed={9} />
			<D.B s={[.4, .6, .4]} p={[5.2, .3, -2.9]} c="#e63946" />
			<Sign text="BIOHAZARD" p={[5.2, .45, -2.69]} w={.36} h={.12} bg="#e63946" ink="#ffffff" />
			<D.Whiteboard p={[-.4, 1.7, -3.38]} seed={7} />
			{[1.3, 1.75, 2.2].map((y, r) => <group key={y} position={[-4.1, y, -3.25]}>
				<D.B s={[2.0, .03, .28]} p={[0, 0, 0]} c="#f1f3f5" />
				{Array.from({length: 9}, (_, i) => <D.Cy key={i} r={.04} h={.16} p={[-.88 + i * .22, .095, 0]} c={['#8a5a2b', '#f4f4f4', '#3a5a8a', '#2a6b4f'][(i + r) % 4]} n={10} />)}
			</group>)}
			{[-2, 0, 2].map((x) => <D.CeilingLight key={x} p={[x, 4.12, -.4]} w={1.6} />)}
			<D.WallClock p={[4.6, 3.0, -3.38]} t={t} />
			<D.Extinguisher p={[-5.85, 0, .5]} r={Math.PI / 2} />
		</group>
	);
};

const Mansion: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={o.time && o.time !== 'day' ? SKY[o.time] : '#8fc3ea'} />
		<Light warm k={1.0} time={o.time ?? 'day'} />
		<Floor c="#e9e4da" kind="marble" />
		<Wall s={[.2, 5.2, 8]} p={[-6, 2.6, 0]} c={o.wall ?? '#efe6d4'} kind="panel" />
		<Wall s={[.2, 5.2, 8]} p={[6, 2.6, 0]} c={o.wall ?? '#efe6d4'} kind="panel" />
		{/* a wall of glass at the back: a terrace, a pool, the sea */}
		<mesh position={[0, .01, -6]} rotation={[-Math.PI / 2, 0, 0]} material={flat('#d9cfbd')}><planeGeometry args={[30, 4]} /></mesh>
		<mesh position={[1, .03, -6]} rotation={[-Math.PI / 2, 0, 0]} material={glow('#2aa6d8')}><planeGeometry args={[6, 2.2]} /></mesh>
		{/* (just above the marble floor, which runs on under it: level with it, the two flickered in stripes) */}
		<mesh position={[0, .02, -14]} rotation={[-Math.PI / 2, 0, 0]} material={flat('#2f7fb5')}><planeGeometry args={[60, 12]} /></mesh>
		{[-5, -1, 3, 7].map((x, i) => <Tree key={x} p={[x, 0, -7.6 - (i % 2)]} s={1.6} c="#3f7d58" />)}
		{Array.from({length: 7}, (_, i) => <D.B key={i} s={[.08, 5, .12]} p={[-6 + i * 2, 2.5, -4]} c="#e9e4da" />)}
		<mesh position={[0, 2.5, -4.02]} material={glass('#cfe6f5', .12, .05)}><planeGeometry args={[12, 5]} /></mesh>
		<D.B s={[12.2, .3, .3]} p={[0, 5.1, -4]} c="#e9e4da" />
		{/* the living room: sofas round a coffee table on a rug, a fireplace, a piano, art */}
		<D.Rug p={[-1.8, .005, .2]} w={4} d={3} c="#c9b99a" border="#8a6a3a" />
		<group position={[-3.6, 0, .2]} rotation={[0, Math.PI / 2, 0]}><D.Sofa c="#f4f1e8" w={2.4} /></group>
		<group position={[-1.6, 0, 1.9]} rotation={[0, Math.PI, 0]}><D.Sofa c="#f4f1e8" w={2.2} /></group>
		<D.B s={[1.3, .38, .8]} p={[-1.8, .19, .2]} c="#2a2420" rough={.2} />
		<D.Cy r={.12} r2={.1} h={.22} p={[-2.0, .49, .15]} c="#c9cfd8" n={14} />
		<D.Cy r={.02} h={.36} p={[-2.0, .62, .12]} rot={[.3, 0, .1]} c="#1c3a22" n={6} />
		<D.Cy r={.03} r2={.035} h={.14} p={[-1.6, .45, .3]} c="#f2f8ff" mat={glass('#f2f8ff', .5, .05)} n={10} />
		<group position={[-5.72, 0, -1.9]} rotation={[0, Math.PI / 2, 0]}><Fireplace p={[0, 0, 0]} t={t} /></group>
		<Piano p={[3.6, 0, -2.2]} r={-.5} />
		<D.Frame p={[5.88, 2.6, .4]} r={-Math.PI / 2} w={1.6} h={1.2} c="#c9a24a" art="#b5523a" seed={3} />
		<D.Frame p={[-5.88, 2.9, 1.8]} r={Math.PI / 2} w={1.0} h={1.3} c="#c9a24a" art="#3a6a8a" seed={6} />
		{[-4.8, 4.8].map((x) => <D.Plant key={x} p={[x, 0, -3.4]} s={2} c="#3f7d58" pot="#e9e4da" />)}
		<group position={[4.6, 0, 2.2]}><D.Column h={5} c="#ece7de" /></group>
		<Chandelier p={[-1.8, 5.2, .2]} t={t} />
	</group>
);

const Jet: SetDef['C'] = ({o, t}) => (
	<group>
		<Bg c={o.time && o.time !== 'day' ? SKY[o.time] : '#9fcff2'} />
		<hemisphereLight args={['#fff6e6', '#5a4a3a', 1.0]} />
		<directionalLight position={[2, 3, 2]} intensity={.6} color="#fff4e0" />
		{/* the cabin: a carpeted aisle, curved walls with oval windows, a curved ceiling with a light strip */}
		<mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, 0, -2]} material={flat('#5a4a3e')}><planeGeometry args={[2.6, 14]} /></mesh>
		<mesh position={[0, .9, -2]} rotation={[Math.PI / 2, 0, 0]} material={cabinWall('#efe9de')}><cylinderGeometry args={[1.35, 1.35, 14, 36, 1, true]} /></mesh>
		<mesh position={[0, 2.23, -2]} rotation={[Math.PI / 2, 0, 0]} material={flat('#f1e7d2', '#6b5f48')}><planeGeometry args={[.14, 14]} /></mesh>
		{Array.from({length: 7}, (_, i) => [-1, 1].map((s) => <JetWindow key={`${i}${s}`} p={[s * 1.275, 1.24, 2.5 - i * 1.15]} side={s as 1 | -1} t={t} i={i * 2 + (s > 0 ? 1 : 0)} sky={o.time && o.time !== 'day' ? SKY[o.time] : '#9fcff2'} />))}
		{[-1, 1].map((s) => <D.B key={s} s={[.06, .05, 14]} p={[s * 1.31, .82, -2]} c="#6b4a30" rough={.3} />)}
		{/* club seats facing each other over tables, a sofa further back, the cockpit door */}
		{[[.3, 0], [-1.6, Math.PI], [-3.3, 0]].map(([z, r], i) => [-1, 1].map((s) => <JetSeat key={`${i}${s}`} p={[s * .68, 0, z]} r={r} />))}
		{[1.05, -2.45].map((z) => [-1, 1].map((s) => <group key={`${z}${s}`}>
			<D.B s={[.55, .04, .6]} p={[s * .74, .7, z]} c="#6b4a30" rough={.25} />
			<D.Cy r={.03} h={.68} p={[s * .74, .34, z]} c="#9aa0aa" n={8} />
		</group>))}
		<D.Cy r={.03} r2={.035} h={.14} p={[.68, .79, 1.0]} c="#f2f8ff" mat={glass('#f2f8ff', .5, .05)} n={10} />
		<D.Laptop p={[-.76, .73, -2.5]} r={Math.PI} glow="#9fd0ff" />
		<D.B s={[.12, .04, .24]} p={[-.7, .74, 1.1]} c="#16181f" />
		<group position={[0, 0, -6.2]}><D.Sofa c="#e8dcc4" w={1.9} /></group>
		<D.B s={[2.6, 2.4, .1]} p={[0, 1.2, -8.3]} c="#e9e4da" />
		<D.B s={[.8, 1.9, .05]} p={[0, .95, -8.24]} c="#d8cfbe" />
	</group>
);

export const MORE_SETS: Record<string, SetDef> = {
	garage: {sign: {p: [-2.6, 2.75, -3.37], w: 1.4, h: .45}, C: Garage, bounds: [-5.2, 5.2, -3.2, 6.5, 3.3], marks: M({bench: [-3.9, -1.6, -Math.PI / 2], table: [3, -1.5, Math.PI], door: [.6, -2.6, 0]}), wide: {pos: [-.6, 1.9, 5.4], look: [.2, 1.1, -1], fov: 40}},
	newsroom: {sign: {p: [0, 2.55, -3.48], w: 4.6, h: 2.2}, C: Newsroom, bounds: [-5.7, 5.7, -3.3, 6.5, 4.4], marks: M({anchor: [0, -2.3, 0], anchor_2: [1.5, -2.25, -.3], wall: [-2.6, -2.7, .6], back_left: [-1.6, -.3, .3], back_right: [1.6, -.3, -.3]}), wide: {pos: [0, 1.9, 5.8], look: [0, 1.3, -2], fov: 38}},
	press_conference: {C: PressConference, bounds: [-5.7, 5.7, -3.6, 6, 4], marks: M({podium: [0, -2.95, 0], podium_l: [-1.3, -3.05, .2], podium_r: [1.3, -3.05, -.2], center: [0, -.2, 0], left: [-1.3, 0, .4], right: [1.3, 0, -.4]}), wide: {pos: [.6, 1.9, 5.6], look: [0, 1.4, -2.2], fov: 38}},
	interrogation: {C: Interrogation, bounds: [-3.2, 3.2, -2.8, 4.5, 3], seats: {suspect: null, detective: null}, marks: M({suspect: [0, -1.4, 0], detective: [0, .25, Math.PI], door: [2, -2.4, 0], mirror: [-2.6, -.4, -Math.PI / 2], left: [-1.4, .6, .5], right: [1.4, .6, -.5], center: [0, 1.2, 0]}), wide: {pos: [1.6, 1.9, 3.8], look: [-.2, 1.0, -.7], fov: 42}},
	lab: {C: Lab, bounds: [-5.7, 5.7, -3.2, 6.5, 4], marks: M({bench: [-3.3, -1.3, 0], bench_r: [3.3, -1.3, 0], hood: [2.3, -2.3, Math.PI]}), wide: {pos: [0, 2.0, 5.6], look: [0, 1.15, -1.4], fov: 40}},
	mansion: {C: Mansion, bounds: [-5.7, 5.7, -3.7, 6.5, 5], seats: {sofa: [-2.8, .2], sofa_2: [-2.8, .95]}, marks: M({left: [-.8, .4, .4], sofa: [-3.4, .2, Math.PI / 2], sofa_2: [-3.4, .95, Math.PI / 2], piano: [3.7, -.55, -.5], window: [1, -3.4, Math.PI], fireplace: [-4.6, -1.6, Math.PI / 2]}), wide: {pos: [2.4, 2.2, 5.8], look: [-.6, 1.4, -1.5], fov: 42}},
	concept: {C: Concept, bounds: [-9, 9, -9, 9, 6], marks: M({idea: [0, -.5, 0], left: [-1.9, .2, .5], right: [1.9, .2, -.5]}), wide: {pos: [0, 1.9, 5.8], look: [0, 1.4, -1.8], fov: 40}, high: {pos: [0, 4.6, 5.2], look: [0, .9, -2.2], fov: 42}, establish: {pos: [0, 4.2, 9], look: [0, 1.4, -2.6], fov: 40}},
	jet: {C: Jet, seats: {left: null, right: null, seat_l: null, seat_r: null, back_left: null, back_right: null, sofa: null}, bounds: [-1, 1, -8, 3.4, 2.1], marks: M({left: [-.68, .35, 0], right: [.68, .35, 0], center: [0, -.6, 0], back_left: [-.68, -3.25, 0], back_right: [.68, -3.25, 0], seat_l: [-.68, .35, 0], seat_r: [.68, .35, 0], aisle: [0, -.9, 0], sofa: [0, -5.9, 0]}), wide: {pos: [0, 1.55, 3.2], look: [0, 1.05, -3], fov: 48}},
};
