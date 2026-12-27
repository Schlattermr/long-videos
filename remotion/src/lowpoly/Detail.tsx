import React from 'react';
import * as THREE from 'three';
import {finish, rounded, glass} from './Finish';

// Furniture and objects built from their real parts (legs, drawers, cushions, frames, wheels,
// bracing) instead of single blocks, shared by the sets and props. Each faces +z unless noted,
// stands on y = 0 and is sized in metres.

type V3 = [number, number, number];
const glowMat = (c: string) => finish('#000000', c);
const glassMat = new THREE.MeshStandardMaterial({color: '#1c2633', roughness: .08, metalness: .3});
const metal = (c: string) => finish(c, '#000000', .35);

export const B: React.FC<{s: V3; p: V3; c: string; r?: number; rx?: number; rz?: number; rough?: number}> = ({s, p, c, r = 0, rx = 0, rz = 0, rough}) => (
	<mesh position={p} rotation={[rx, r, rz]} material={finish(c, '#000000', rough)} castShadow receiveShadow geometry={rounded(s)} />
);
export const Cy: React.FC<{r: number; h: number; p: V3; c: string; r2?: number; rot?: V3; n?: number; mat?: THREE.Material}> = ({r, h, p, c, r2, rot = [0, 0, 0], n = 20, mat}) => (
	<mesh position={p} rotation={rot} material={mat ?? finish(c)} castShadow receiveShadow><cylinderGeometry args={[r, r2 ?? r, h, n]} /></mesh>
);

// a desk: overhanging top, a drawer pedestal on one side (drawers with handles), legs on the
// other, a modesty panel at the back
export const Desk: React.FC<{w?: number; d?: number; h?: number; c?: string; side?: 1 | -1}> = ({w = 1.6, d = .8, h = .76, c = '#5a3a26', side = 1}) => {
	const dark = '#2e1e14';
	const px = side * (w / 2 - .25);
	return (
		<group>
			<B s={[w, .05, d]} p={[0, h - .025, 0]} c={c} rough={.45} />
			<B s={[.44, h - .06, d - .08]} p={[px, (h - .06) / 2, 0]} c={c} />
			{[0, 1, 2].map((k) => <group key={k}>
				<B s={[.4, (h - .14) / 3 - .02, .02]} p={[px, .06 + (k + .5) * ((h - .14) / 3), d / 2 - .03]} c={c} />
				<B s={[.12, .018, .03]} p={[px, .06 + (k + .5) * ((h - .14) / 3), d / 2]} c="#b9bcc2" rough={.3} />
			</group>)}
			{[-1, 1].map((s) => <B key={s} s={[.05, h - .05, .05]} p={[-side * (w / 2 - .06), (h - .05) / 2, s * (d / 2 - .06)]} c={dark} />)}
			<B s={[w - .5, h * .5, .02]} p={[-side * .22, h * .6, -d / 2 + .05]} c={c} />
		</group>
	);
};

// a table on four turned legs (or a single pedestal when round)
export const Table: React.FC<{w?: number; d?: number; h?: number; c?: string; leg?: string}> = ({w = 1.2, d = .8, h = .75, c = '#6b4a30', leg = '#3a2618'}) => (
	<group>
		<B s={[w, .05, d]} p={[0, h - .025, 0]} c={c} rough={.4} />
		<B s={[w - .12, .08, d - .12]} p={[0, h - .09, 0]} c={leg} />
		{[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, z], i) => <Cy key={i} r={.03} r2={.022} h={h - .05} p={[x * (w / 2 - .08), (h - .05) / 2, z * (d / 2 - .08)]} c={leg} n={12} />)}
	</group>
);

// an office chair: five-star base on casters, gas lift, cushioned seat, curved back, armrests
export const OfficeChair: React.FC<{p?: V3; r?: number; c?: string}> = ({p = [0, 0, 0], r = 0, c = '#1b1b22'}) => (
	<group position={p} rotation={[0, r, 0]}>
		{Array.from({length: 5}, (_, i) => {
			const a = i * Math.PI * 2 / 5;
			return <group key={i} rotation={[0, a, 0]}>
				<B s={[.04, .035, .3]} p={[0, .07, .15]} c="#2a2a30" rough={.4} />
				<mesh position={[0, .03, .29]} material={finish('#111')}><sphereGeometry args={[.03, 10, 8]} /></mesh>
			</group>;
		})}
		<Cy r={.025} h={.32} p={[0, .24, 0]} c="#666" mat={metal('#8a8d93')} n={12} />
		<B s={[.48, .08, .46]} p={[0, .44, 0]} c={c} rough={.9} />
		<B s={[.44, .5, .07]} p={[0, .78, -.22]} c={c} rx={-.12} rough={.9} />
		<B s={[.3, .04, .04]} p={[0, .5, -.2]} c="#2a2a30" />
		{[-1, 1].map((s) => <group key={s}>
			<B s={[.03, .2, .03]} p={[s * .25, .56, -.02]} c="#2a2a30" />
			<B s={[.06, .03, .26]} p={[s * .25, .66, .0]} c="#2a2a30" rough={.6} />
		</group>)}
	</group>
);

// a simple wooden or plastic chair on four legs
export const SideChair: React.FC<{p?: V3; r?: number; c?: string}> = ({p = [0, 0, 0], r = 0, c = '#5a3a22'}) => (
	<group position={p} rotation={[0, r, 0]}>
		<B s={[.44, .05, .42]} p={[0, .46, 0]} c={c} />
		{[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, z], i) => <B key={i} s={[.035, .46, .035]} p={[x * .19, .23, z * .18]} c={c} />)}
		{[-1, 1].map((x) => <B key={x} s={[.035, .48, .035]} p={[x * .19, .7, -.18]} c={c} />)}
		<B s={[.42, .14, .03]} p={[0, .86, -.18]} c={c} />
		<B s={[.42, .05, .025]} p={[0, .64, -.18]} c={c} />
	</group>
);

// a flat-panel monitor on a stand, with a keyboard and mouse in front
export const Monitor: React.FC<{p?: V3; r?: number; glowColor?: string; keyboard?: boolean}> = ({p = [0, 0, 0], r = 0, glowColor = '#7fc8f8', keyboard = true}) => (
	<group position={p} rotation={[0, r, 0]}>
		<B s={[.2, .012, .14]} p={[0, .006, -.04]} c="#1a1c24" rough={.4} />
		<B s={[.035, .2, .025]} p={[0, .1, -.06]} c="#1a1c24" rough={.4} />
		<B s={[.58, .35, .025]} p={[0, .3, -.04]} c="#101218" rough={.3} />
		<mesh position={[0, .305, -.026]} material={glowMat(glowColor)}><planeGeometry args={[.54, .3]} /></mesh>
		{[0, 1, 2].map((k) => <mesh key={k} position={[-.1 + k * .02, .37 - k * .05, -.025]} material={finish('#000000', '#ffffff', .9)}><planeGeometry args={[.28 - k * .06, .015]} /></mesh>)}
		{keyboard ? <>
			<B s={[.42, .018, .13]} p={[0, .01, .16]} c="#20222a" rough={.5} />
			<mesh position={[0, .021, .16]} rotation={[-Math.PI / 2, 0, 0]} material={finish('#3a3d47')}><planeGeometry args={[.38, .1]} /></mesh>
			<mesh position={[.3, .015, .17]} scale={[.7, .35, 1]} material={finish('#20222a', '#000000', .4)}><sphereGeometry args={[.04, 12, 8]} /></mesh>
		</> : null}
	</group>
);

// a window: frame, crossbars, sill (what's seen through it is drawn by the set)
export const WindowFrame: React.FC<{w: number; h: number; p: V3; c?: string; panes?: number}> = ({w, h, p, c = '#e8e2d6', panes = 3}) => (
	<group position={p}>
		<B s={[w + .12, .08, .08]} p={[0, h / 2 + .04, 0]} c={c} />
		<B s={[w + .24, .06, .2]} p={[0, -h / 2 - .03, .06]} c={c} />
		{[-1, 1].map((s) => <B key={s} s={[.08, h + .1, .08]} p={[s * (w / 2 + .02), 0, 0]} c={c} />)}
		{Array.from({length: panes - 1}, (_, i) => <B key={i} s={[.045, h, .05]} p={[-w / 2 + (i + 1) * w / panes, 0, 0]} c={c} />)}
		<B s={[w, .045, .05]} p={[0, h * .1, 0]} c={c} />
	</group>
);

// skirting along the bottom of a room's three walls, and a cornice along the top
export const Trim: React.FC<{w: number; d: number; h: number; c: string}> = ({w, d, h, c}) => (
	<group>
		<B s={[w - .2, .12, .03]} p={[0, .06, -d / 2 + .115]} c={c} />
		<B s={[w - .2, .08, .05]} p={[0, h - .04, -d / 2 + .125]} c={c} />
		{[-1, 1].map((s) => <group key={s}>
			<B s={[.03, .12, d]} p={[s * (w / 2 - .115), .06, 0]} c={c} />
			<B s={[.05, .08, d]} p={[s * (w / 2 - .125), h - .04, 0]} c={c} />
		</group>)}
	</group>
);

// a potted plant: tapered pot, soil, leaves
export const Plant: React.FC<{p: V3; s?: number; c?: string; pot?: string}> = ({p, s = 1, c = '#3f7d58', pot = '#b5653a'}) => (
	<group position={p} scale={s}>
		<Cy r={.18} r2={.13} h={.34} p={[0, .17, 0]} c={pot} n={18} />
		<Cy r={.19} h={.04} p={[0, .34, 0]} c={pot} n={18} />
		<Cy r={.16} h={.01} p={[0, .345, 0]} c="#3a2a1e" n={16} />
		<Cy r={.015} h={.4} p={[0, .55, 0]} c="#4a6a3a" n={6} />
		{[[0, .85, 0, .24], [.14, .72, .05, .17], [-.13, .7, -.04, .18], [.04, .66, .15, .15], [-.05, 1.0, .02, .16]].map(([x, y, z, r], i) => (
			<mesh key={i} position={[x, y, z]} material={finish(i % 2 ? c : '#4f8f62', '#000000', .6)} castShadow><icosahedronGeometry args={[r, 2]} /></mesh>))}
	</group>
);

// a car (pointing along +x): rounded body, glass cabin, bumpers, lights, wheels with hubs
export const Car: React.FC<{c: string; night?: boolean}> = ({c, night}) => (
	<group>
		<B s={[2.0, .42, .9]} p={[0, .42, 0]} c={c} rough={.3} />
		<B s={[.55, .1, .86]} p={[.68, .66, 0]} c={c} rough={.3} rz={-.08} />
		<B s={[1.05, .36, .82]} p={[-.12, .8, 0]} c={c} rough={.3} />
		<mesh position={[-.12, .8, 0]} material={glassMat}><primitive object={rounded([1.0, .3, .84])} attach="geometry" /></mesh>
		<B s={[.08, .3, .76]} p={[-.12, .8, 0]} c={c} rough={.3} />
		<B s={[.12, .14, .92]} p={[1.0, .3, 0]} c="#2a2c33" />
		<B s={[.12, .14, .92]} p={[-1.0, .3, 0]} c="#2a2c33" />
		{[-1, 1].map((z) => <group key={z}>
			<mesh position={[1.005, .5, z * .3]} material={glowMat(night ? '#fff3c0' : '#d8dce6')}><boxGeometry args={[.02, .08, .18]} /></mesh>
			<mesh position={[-1.005, .5, z * .32]} material={glowMat(night ? '#ff3a2a' : '#a0281f')}><boxGeometry args={[.02, .08, .14]} /></mesh>
			<B s={[.1, .025, .03]} p={[.15, .6, z * .455]} c="#c9ccd2" rough={.3} />
		</group>)}
		{[-.62, .62].map((x) => [-.43, .43].map((z) => <group key={`${x}${z}`} position={[x, .19, z]} rotation={[Math.PI / 2, 0, 0]}>
			<Cy r={.19} h={.16} p={[0, 0, 0]} c="#15161c" n={22} />
			<Cy r={.11} h={.17} p={[0, 0, 0]} c="#9aa0aa" mat={metal('#aeb3bc')} n={16} />
		</group>))}
	</group>
);

// a shelf unit of products: uprights, shelves, and boxes, bottles and cans in rows
export const ShelfUnit: React.FC<{len: number; rows?: number; colors: string[]; seed?: number; body?: string; double?: boolean}> = ({len, rows = 4, colors, seed = 1, body = '#d0d4dc', double = true}) => {
	let s = seed * 97 + 13; const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
	const items: React.ReactNode[] = [];
	for (const side of double ? [-1, 1] : [1]) for (let row = 0; row < rows; row++) {
		// every item fits inside the end panels (z + its width never past the end)
		let z = -len / 2 + .08;
		const end = len / 2 - .06;
		while (z < len / 2 - .15) {
			const kind = r(), col = colors[Math.floor(r() * colors.length)], y = .12 + row * .42;
			if (kind < .45) { const w = .14 + r() * .12, h = .2 + r() * .14; if (z + w > end) break; items.push(<B key={items.length} s={[.22, h, w]} p={[side * .2, y + h / 2, z + w / 2]} c={col} />); z += w + .03; }
			else if (kind < .75) { const h = .2 + r() * .08; items.push(<group key={items.length}><Cy r={.04} h={h} p={[side * .2, y + h / 2, z + .05]} c={col} n={12} /><Cy r={.015} h={.06} p={[side * .2, y + h + .03, z + .05]} c="#e9e4da" n={8} /></group>); z += .11; }
			else { items.push(<Cy key={items.length} r={.045} h={.12} p={[side * .2, y + .06, z + .05]} c={col} n={14} />); z += .11; }
		}
	}
	return (
		<group userData={{whole: true}}>
			<B s={[.06, 1.7, len]} p={[0, .85, 0]} c={body} />
			{Array.from({length: rows}, (_, row) => <B key={row} s={[double ? .62 : .32, .03, len]} p={[double ? 0 : .16, .1 + row * .42, 0]} c={body} rough={.5} />)}
			{[-1, 1].map((e) => <B key={e} s={[double ? .62 : .32, 1.72, .05]} p={[double ? 0 : .16, .86, e * len / 2]} c={body} />)}
			{items}
		</group>
	);
};

// a pallet rack bay: uprights with cross-bracing, beams, pallets with taped cartons
export const RackBay: React.FC<{w?: number; levels?: number; fill?: number}> = ({w = 2.4, levels = 3, fill = .85}) => {
	const up = '#2f5aa8', beam = '#e07a1f';
	const boxes: React.ReactNode[] = [];
	let s = Math.round(w * 100 + levels); const r = () => ((s = (s * 16807) % 2147483647) / 2147483647);
	for (let l = 0; l < levels; l++) for (const x of [-w / 4, w / 4]) {
		const y = .15 + l * 1.4;
		boxes.push(<group key={`p${l}${x}`} position={[x, y, 0]}>
			{[-.4, 0, .4].map((px) => <B key={px} s={[.1, .1, 1.0]} p={[px, .05, 0]} c="#b08a5a" />)}
			<B s={[1.0, .03, 1.0]} p={[0, .115, 0]} c="#c49a64" />
		</group>);
		if (r() > fill) continue;
		const n = 1 + Math.floor(r() * 3);
		for (let k = 0; k < n; k++) {
			const bw = .42 + r() * .1, bh = .38 + r() * .2, bx = x - .25 + (k % 2) * .5, by = y + .13 + Math.floor(k / 2) * .5;
			boxes.push(<group key={`b${l}${x}${k}`}>
				<B s={[bw, bh, .7]} p={[bx, by + bh / 2, 0]} c={k % 2 ? '#b08a5a' : '#c49a64'} rough={.95} />
				<mesh position={[bx, by + bh + .002, 0]} rotation={[-Math.PI / 2, 0, 0]} material={finish('#d9c49a', '#000000', .5)}><planeGeometry args={[.06, .7]} /></mesh>
			</group>);
		}
	}
	return (
		<group userData={{whole: true}}>
			{[-1, 1].map((sx) => [-1, 1].map((sz) => <B key={`${sx}${sz}`} s={[.08, levels * 1.4 + .3, .08]} p={[sx * w / 2, (levels * 1.4 + .3) / 2, sz * .5]} c={up} />))}
			{[-1, 1].map((sx) => Array.from({length: levels * 2}, (_, k) => <B key={`x${sx}${k}`} s={[.025, 1.05, .025]} p={[sx * w / 2, .5 + k * .7, 0]} c={up} rx={k % 2 ? .8 : -.8} />))}
			{Array.from({length: levels}, (_, l) => [-1, 1].map((sz) => <B key={`m${l}${sz}`} s={[w, .1, .06]} p={[0, .1 + l * 1.4, sz * .5]} c={beam} />))}
			{boxes}
		</group>
	);
};

// a forklift (pointing along +z): body, counterweight, cage, seat, wheel, mast and forks
export const Forklift: React.FC<{lift?: number}> = ({lift = 0}) => (
	<group userData={{whole: true}}>
		<B s={[1.0, .55, 1.4]} p={[0, .5, -.1]} c="#f2c230" rough={.4} />
		<B s={[1.0, .5, .35]} p={[0, .55, -.85]} c="#2a2a2e" />
		{[-1, 1].map((sx) => [-1, 1].map((sz) => <Cy key={`${sx}${sz}`} r={.035} h={1.3} p={[sx * .42, 1.4, sz * .5 - .1]} c="#222" n={10} />))}
		<B s={[.95, .05, 1.1]} p={[0, 2.05, -.1]} c="#222" />
		<B s={[.45, .12, .4]} p={[0, .85, -.35]} c="#222" rough={.9} />
		<B s={[.45, .45, .1]} p={[0, 1.1, -.55]} c="#222" rough={.9} />
		<Cy r={.14} h={.03} p={[0, 1.15, .25]} rot={[-.9, 0, 0]} c="#111" n={18} />
		{[[-1, .35], [1, .35], [-1, -.55], [1, -.55]].map(([sx, z], i) => (
			<Cy key={i} r={i < 2 ? .26 : .22} h={.22} p={[sx * .5, i < 2 ? .26 : .22, z]} rot={[0, 0, Math.PI / 2]} c="#15161c" n={20} />))}
		{[-1, 1].map((sx) => <B key={sx} s={[.08, 2.2, .1]} p={[sx * .32, 1.1, .7]} c="#333" />)}
		<group position={[0, lift, 0]}>
			<B s={[.8, .35, .06]} p={[0, .4, .78]} c="#333" />
			{[-1, 1].map((sx) => <B key={sx} s={[.1, .04, 1.0]} p={[sx * .22, .22, 1.28]} c="#444" rough={.4} />)}
		</group>
	</group>
);

// a conveyor: frame on legs, rollers, a moving belt drawn by the set
export const Conveyor: React.FC<{len: number}> = ({len}) => (
	<group>
		{[-1, 1].map((s) => <B key={s} s={[len, .12, .05]} p={[0, .72, s * .45]} c="#3a3f48" rough={.4} />)}
		{Array.from({length: Math.floor(len / .5)}, (_, i) => <Cy key={i} r={.04} h={.88} p={[-len / 2 + .25 + i * .5, .72, 0]} rot={[Math.PI / 2, 0, 0]} c="#9aa0aa" mat={metal('#9aa0aa')} n={10} />)}
		<B s={[len, .02, .86]} p={[0, .77, 0]} c="#1c1e22" rough={.9} />
		{Array.from({length: Math.floor(len / 1.5) + 1}, (_, i) => [-1, 1].map((s) => <B key={`${i}${s}`} s={[.06, .7, .06]} p={[-len / 2 + .2 + i * 1.5, .35, s * .4]} c="#2e3138" />))}
	</group>
);

// a conveyor tunnel: a steel housing over one end of a belt with a strip curtain across its mouth, so
// boxes on the belt come out of it and go into it instead of popping in and out at the belt's end.
// side: -1 for the left end, 1 for the right; mouth: the x of the curtain; swing: each strip's tilt
// (radians, bottom towards +x) as boxes push through it
export const ConveyorTunnel: React.FC<{mouth: number; side: number; swing: number[]; c?: string}> = ({mouth, side, swing, c = '#59626e'}) => {
	const X = (dx: number) => mouth + side * dx;
	return (
		<group userData={{whole: true}}>
			{[-.55, .55].map((z) => <B key={z} s={[1.1, 1.45, .05]} p={[X(.55), .725, z]} c={c} rough={.5} />)}
			<B s={[1.2, .08, 1.2]} p={[X(.55), 1.49, 0]} c={c} rough={.5} />
			<B s={[.05, 1.45, 1.1]} p={[X(1.1), .725, 0]} c={c} rough={.5} />
			<B s={[.05, .2, 1.1]} p={[X(0), 1.35, 0]} c={c} rough={.5} />
			<B s={[.05, .78, 1.1]} p={[X(0), .39, 0]} c={c} rough={.5} />
			{[-1, 1].map((k) => <B key={k} s={[.05, .48, .17]} p={[X(0), 1.01, k * .465]} c={c} rough={.5} />)}
			<B s={[1.04, 1.4, 1.04]} p={[X(.57), .72, 0]} c="#16181c" />
			<B s={[.07, .06, .86]} p={[X(-.01), 1.27, 0]} c="#f2c230" />
			<Cy r={.06} h={.18} p={[X(.85), 1.62, .3]} c="#c1272d" n={12} />
			{swing.map((a, i) => (
				<group key={i} position={[X(-.04), 1.24, -.38 + .065 + i * .13]} rotation={[0, 0, a]}>
					<B s={[.012, .45, .12]} p={[0, -.225, 0]} c="#2b3038" rough={.8} />
				</group>
			))}
		</group>
	);
};

// a machine: cabinet with panels, a lit control screen, buttons, hazard stripes, a vent pipe
export const Machine: React.FC<{c?: string; screen?: string}> = ({c = '#3d6b8f', screen = '#9fe3c0'}) => (
	<group>
		<B s={[2, 2.2, 1.5]} p={[0, 1.15, 0]} c={c} rough={.5} />
		<B s={[2.04, .12, 1.54]} p={[0, .06, 0]} c="#222" />
		{[-.5, .5].map((x) => <B key={x} s={[.85, 1.2, .02]} p={[x, .9, .755]} c={c} rough={.45} />)}
		<B s={[.7, .5, .06]} p={[.3, 1.75, .76]} c="#22252c" />
		<mesh position={[.3, 1.77, .795]} material={glowMat(screen)}><planeGeometry args={[.6, .38]} /></mesh>
		{['#c1272d', '#2b8a3e', '#e9c46a'].map((col, i) => <Cy key={i} r={.04} h={.04} p={[-.4 + i * .14, 1.75, .78]} rot={[Math.PI / 2, 0, 0]} c={col} n={12} />)}
		{Array.from({length: 8}, (_, i) => <B key={i} s={[.22, .1, .01]} p={[-.875 + i * .25, .2, .757]} c={i % 2 ? '#111' : '#f2c230'} rz={.6} />)}
		<Cy r={.16} h={2.2} p={[.7, 3.2, -.3]} c="#6b6f78" mat={metal('#7a7f88')} n={16} />
		<Cy r={.2} h={.1} p={[.7, 2.3, -.3]} c="#555" n={16} />
	</group>
);

// a shipping container: corrugated sides, door bars at one end
export const Container: React.FC<{c: string}> = ({c}) => (
	<group userData={{whole: true}}>
		<B s={[2.0, .8, .8]} p={[0, .4, 0]} c={c} rough={.6} />
		{Array.from({length: 13}, (_, i) => [-1, 1].map((s) => <B key={`${i}${s}`} s={[.05, .7, .02]} p={[-.9 + i * .15, .4, s * .405]} c={c} rough={.6} />))}
		{[-.15, .15].map((z) => [-1, 1].map((s) => <Cy key={`${z}${s}`} r={.012} h={.72} p={[1.005, .4, z + s * .1]} c="#555" n={6} />))}
		<B s={[.02, .76, .02]} p={[1.005, .4, 0]} c="#333" />
	</group>
);

// a pew or long bench with a back
export const Pew: React.FC<{w: number; c: string}> = ({w, c}) => (
	<group>
		<B s={[w, .06, .42]} p={[0, .45, 0]} c={c} />
		<B s={[w, .5, .05]} p={[0, .75, -.2]} c={c} />
		<B s={[w, .3, .03]} p={[0, .25, -.18]} c={c} />
		{[-1, 1].map((s) => <B key={s} s={[.06, .95, .5]} p={[s * w / 2, .48, -.02]} c={c} />)}
	</group>
);

// a column with a base and a capital
export const Column: React.FC<{h: number; r?: number; c?: string}> = ({h, r = .28, c = '#e9e4da'}) => (
	<group>
		<B s={[r * 2.6, .18, r * 2.6]} p={[0, .09, 0]} c={c} />
		<Cy r={r * 1.1} h={.1} p={[0, .23, 0]} c={c} n={24} />
		<Cy r={r} h={h - .6} p={[0, h / 2, 0]} c={c} n={24} />
		<Cy r={r * 1.15} r2={r} h={.12} p={[0, h - .24, 0]} c={c} n={24} />
		<B s={[r * 2.6, .16, r * 2.6]} p={[0, h - .1, 0]} c={c} />
	</group>
);

// a sofa: base, three seat cushions, back cushions, rolled arms, small legs
export const Sofa: React.FC<{c: string; w?: number}> = ({c, w = 2.3}) => (
	<group>
		<B s={[w, .3, .9]} p={[0, .27, 0]} c={c} rough={.95} />
		{[-1, 0, 1].map((k) => <B key={k} s={[(w - .5) / 3 - .02, .14, .72]} p={[k * (w - .5) / 3, .48, .06]} c={c} rough={.95} />)}
		{[-1, 0, 1].map((k) => <B key={`b${k}`} s={[(w - .5) / 3 - .02, .45, .2]} p={[k * (w - .5) / 3, .72, -.3]} c={c} rough={.95} rx={-.12} />)}
		<B s={[w, .5, .16]} p={[0, .6, -.38]} c={c} rough={.95} />
		{[-1, 1].map((s) => <group key={s}>
			<B s={[.24, .48, .9]} p={[s * (w / 2 - .12), .4, 0]} c={c} rough={.95} />
			<Cy r={.13} h={.9} p={[s * (w / 2 - .12), .64, 0]} rot={[Math.PI / 2, 0, 0]} c={c} n={18} />
		</group>)}
		{[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, z], i) => <Cy key={i} r={.03} r2={.02} h={.1} p={[x * (w / 2 - .1), .05, z * .36]} c="#2a1e14" n={10} />)}
	</group>
);

// clothes on a rail: a floor rack with garments on hangers (its rail runs along x)
const Garment: React.FC<{c: string; long?: boolean}> = ({c, long}) => (
	<group>
		<Cy r={.006} h={.09} p={[0, -.035, 0]} c="#8a8f99" n={6} />
		<B s={[.05, .05, .24]} p={[0, -.1, 0]} c={c} rough={1} />
		<B s={[.055, .3, .4]} p={[0, -.26, 0]} c={c} rough={1} />
		<B s={[.06, long ? .62 : .34, .36]} p={[0, long ? -.7 : -.56, 0]} c={c} rough={1} />
	</group>
);
const Hung: React.FC<{w: number; y: number; colors: string[]; seed: number; long?: boolean}> = ({w, y, colors, seed, long}) => {
	const r = pick(seed), n = Math.floor(w / .1);
	return <>{Array.from({length: n}, (_, i) => { const gap = r() < .12, c = colors[Math.floor(i / 4 + r() * 1.4) % colors.length], tw = (r() - .5) * .25; return gap ? null : <group key={i} position={[-w / 2 + (i + .5) * (w / n), y, 0]} rotation={[0, tw, 0]}><Garment c={c} long={long} /></group>; })}</>;
};
export const ClothesRack: React.FC<{w?: number; colors: string[]; seed?: number}> = ({w = 1.6, colors, seed = 1}) => (
	<group>
		{[-1, 1].map((s) => <group key={s}>
			<Cy r={.018} h={1.5} p={[s * w / 2, .78, 0]} c="#c9ccd2" mat={metal('#c9ccd2')} n={10} />
			<B s={[.04, .04, .56]} p={[s * w / 2, .05, 0]} c="#8a8f99" rough={.4} />
		</group>)}
		<Cy r={.016} h={w} p={[0, 1.53, 0]} rot={[0, 0, Math.PI / 2]} c="#c9ccd2" mat={metal('#c9ccd2')} n={10} />
		<Hung w={w - .12} y={1.53} colors={colors} seed={seed} long={seed % 3 === 0} />
	</group>
);
// a pile of folded clothes
export const Folded: React.FC<{n?: number; colors: string[]; seed?: number}> = ({n = 5, colors, seed = 1}) => {
	const r = pick(seed);
	return <group>{Array.from({length: n}, (_, i) => <B key={i} s={[.26 + r() * .02, .05, .32 + r() * .03]} p={[(r() - .5) * .015, .028 + i * .052, (r() - .5) * .02]} c={colors[Math.floor(seed + i / 2) % colors.length]} rough={1} />)}</group>;
};
// a shop's display along a wall: a back panel with shelves of goods, a rail of clothes, or shoes
export const WallBay: React.FC<{w?: number; colors: string[]; seed?: number; hang?: boolean; shoes?: boolean}> = ({w = 2.2, colors, seed = 1, hang, shoes}) => {
	const r = pick(seed), rows = hang ? [.35] : [.35, .85, 1.35, 1.85];
	return (
		<group>
			<B s={[w, 2.35, .06]} p={[0, 1.175, -.22]} c="#d8cfc0" />
			{[-1, 1].map((s) => <B key={s} s={[.05, 2.35, .5]} p={[s * (w / 2 - .025), 1.175, 0]} c="#b8ad9a" />)}
			{rows.map((y) => <B key={y} s={[w - .1, .035, .46]} p={[0, y, 0]} c="#efe9df" />)}
			{rows.map((y, k) => Array.from({length: 6}, (_, i) => {
				const x = -w / 2 + .22 + i * ((w - .44) / 5), c = colors[(i + k * 2 + seed) % colors.length];
				if (r() < .1) return null;
				return shoes ? <group key={`${k}${i}`} position={[x, y + .02, .05]}>{[-.055, .055].map((d) => <group key={d}><B s={[.08, .05, .24]} p={[d, .025, 0]} c={c} rough={.5} /><B s={[.075, .07, .12]} p={[d, .075, -.055]} c={c} rough={.5} /></group>)}</group>
					: hang ? <group key={`${k}${i}`} position={[x, y + .02, 0]}><Folded n={4} colors={colors} seed={i + seed} /></group>
						: <B key={`${k}${i}`} s={[.26, .2 + r() * .14, .28]} p={[x, y + .16, 0]} c={c} rough={.6} />;
			}))}
			{hang ? <><Cy r={.016} h={w - .1} p={[0, 1.95, 0]} rot={[0, 0, Math.PI / 2]} c="#c9ccd2" mat={metal('#c9ccd2')} n={10} /><Hung w={w - .2} y={1.95} colors={colors} seed={seed} long /></> : null}
		</group>
	);
};
// a shop window dummy in a top and trousers, on a round base
export const Mannequin: React.FC<{c: string; c2: string}> = ({c, c2}) => (
	<group>
		<Cy r={.2} h={.03} p={[0, .015, 0]} c="#c9ccd2" />
		{[-1, 1].map((s) => <Cy key={s} r={.075} r2={.055} h={.8} p={[s * .085, .45, 0]} c={c2} n={14} />)}
		<Cy r={.17} r2={.15} h={.2} p={[0, .92, 0]} c={c2} n={18} />
		<Cy r={.2} r2={.155} h={.48} p={[0, 1.24, 0]} c={c} n={18} />
		{[-1, 1].map((s) => <group key={s}><Cy r={.055} r2={.045} h={.56} p={[s * .235, 1.18, 0]} rot={[0, 0, s * .1]} c={c} n={12} /><mesh position={[s * .19, 1.45, 0]} material={finish(c)} castShadow><sphereGeometry args={[.07, 14, 10]} /></mesh></group>)}
		<Cy r={.045} h={.12} p={[0, 1.53, 0]} c="#efe6da" n={12} />
		<mesh position={[0, 1.69, 0]} scale={[.85, 1.1, .95]} material={finish('#efe6da')} castShadow><sphereGeometry args={[.115, 20, 16]} /></mesh>
	</group>
);

// a counter: front panelling, a top that overhangs, a kick plate
export const Counter: React.FC<{w: number; h?: number; d?: number; c: string; top?: string}> = ({w, h = 1.0, d = .7, c, top = '#e9e4da'}) => (
	<group>
		<B s={[w, h - .05, d]} p={[0, (h - .05) / 2, 0]} c={c} />
		<B s={[w + .08, .05, d + .1]} p={[0, h - .025, .03]} c={top} rough={.3} />
		<B s={[w - .04, .1, .02]} p={[0, .05, d / 2 + .005]} c="#1c1c22" />
		{Array.from({length: Math.max(1, Math.round(w / .9))}, (_, i) => { const n = Math.max(1, Math.round(w / .9)); return <B key={i} s={[w / n - .1, h - .3, .015]} p={[-w / 2 + (i + .5) * w / n, h / 2, d / 2 + .01]} c={c} rough={.5} />; })}
	</group>
);

// a cash register: base, keypad, a small screen on a stalk
export const Register: React.FC = () => (
	<group>
		<B s={[.4, .1, .35]} p={[0, .05, 0]} c="#22252f" />
		<B s={[.3, .04, .2]} p={[0, .12, .04]} c="#2e313b" rx={-.25} />
		{Array.from({length: 12}, (_, i) => <B key={i} s={[.05, .015, .04]} p={[-.09 + (i % 4) * .06, .145, -.01 + Math.floor(i / 4) * .05]} c="#d0d4dc" rx={-.25} />)}
		<Cy r={.02} h={.2} p={[0, .2, -.12]} c="#22252f" n={8} />
		<B s={[.26, .16, .03]} p={[0, .34, -.12]} c="#22252f" />
		<mesh position={[0, .34, -.104]} material={glowMat('#7fd8a0')}><planeGeometry args={[.22, .12]} /></mesh>
	</group>
);

// a street lamp with an arm, and small street furniture
export const StreetLamp: React.FC<{on: boolean}> = ({on}) => (
	<group>
		<Cy r={.09} r2={.11} h={.3} p={[0, .15, 0]} c="#22263a" n={14} />
		<Cy r={.045} h={3.1} p={[0, 1.65, 0]} c="#22263a" n={12} />
		<B s={[.06, .06, .7]} p={[0, 3.15, .32]} c="#22263a" />
		<B s={[.24, .1, .36]} p={[0, 3.1, .66]} c="#22263a" />
		<mesh position={[0, 3.04, .66]} rotation={[Math.PI / 2, 0, 0]} material={glowMat(on ? '#ffd08a' : '#777777')}><planeGeometry args={[.2, .3]} /></mesh>
	</group>
);
export const Bench: React.FC = () => (
	<group>
		{[0, 1, 2].map((k) => <B key={k} s={[1.5, .035, .1]} p={[0, .45, -.13 + k * .12]} c="#7a5230" />)}
		{[0, 1].map((k) => <B key={`b${k}`} s={[1.5, .1, .03]} p={[0, .62 + k * .14, -.22]} c="#7a5230" rx={-.15} />)}
		{[-1, 1].map((s) => <group key={s}><B s={[.05, .45, .4]} p={[s * .62, .22, -.02]} c="#2a2c33" /><B s={[.05, .4, .04]} p={[s * .62, .65, -.22]} c="#2a2c33" /></group>)}
	</group>
);
export const Bin: React.FC = () => (
	<group><Cy r={.2} r2={.17} h={.75} p={[0, .375, 0]} c="#2f4a3a" n={18} /><Cy r={.21} h={.05} p={[0, .77, 0]} c="#22352a" n={18} /></group>
);

// ------------------------------------------------------------ clutter and dressing
// Smaller things that make a room look lived in. Wall pieces face +z with their back at z = 0.

const At: React.FC<{p: V3; r?: number; s?: number; children: React.ReactNode}> = ({p, r = 0, s = 1, children}) => <group position={p} rotation={[0, r, 0]} scale={s}>{children}</group>;
const pick = (seed: number) => { let s = seed * 7919 + 17; return () => ((s = (s * 16807) % 2147483647) / 2147483647); };
const BOOKS = ['#8c2f39', '#1d4e89', '#2a6b4f', '#c49a3a', '#3b3346', '#d9cdb8', '#a8573a', '#22252f', '#5a6b8c', '#e9e4da'];

export const FilingCabinet: React.FC<{p: V3; r?: number; c?: string; drawers?: number}> = ({p, r, c = '#8a9099', drawers = 4}) => (
	<At p={p} r={r}>
		<B s={[.48, drawers * .33, .6]} p={[0, drawers * .165, 0]} c={c} rough={.45} />
		{Array.from({length: drawers}, (_, k) => <group key={k}>
			<B s={[.42, .29, .02]} p={[0, .18 + k * .33, .305]} c={c} rough={.4} />
			<B s={[.16, .025, .03]} p={[0, .26 + k * .33, .325]} c="#d0d4dc" rough={.25} />
			<B s={[.08, .04, .01]} p={[0, .14 + k * .33, .318]} c="#f4f1ea" />
		</group>)}
	</At>
);

export const Bookshelf: React.FC<{p: V3; r?: number; w?: number; h?: number; c?: string; seed?: number}> = ({p, r, w = 1.2, h = 2, c = '#5a3a26', seed = 1}) => {
	const rnd = pick(seed), shelves = Math.round(h / .4), items: React.ReactNode[] = [];
	for (let s = 0; s < shelves; s++) {
		const y = .045 + s * (h - .05) / shelves; let x = -w / 2 + .06;
		while (x < w / 2 - .1) {
			const t = rnd();
			if (t < .08) { if (x + .12 > w / 2 - .05) break; items.push(<Cy key={items.length} r={.05} h={.14} p={[x + .06, y + .07, 0]} c={BOOKS[Math.floor(rnd() * 4)]} n={14} />); x += .15; continue; }
			if (t < .14) { x += .12 + rnd() * .15; continue; }
			const n = 3 + Math.floor(rnd() * 6);
			for (let k = 0; k < n && x < w / 2 - .08; k++) {
				const bw = .03 + rnd() * .03, bh = .2 + rnd() * .1, lean = k === n - 1 && rnd() < .3 ? .18 : 0;
				if (x + bw + lean * .3 + bh * Math.sin(lean) > w / 2 - .045) break;   // inside the side panel, leaning books too
				items.push(<B key={items.length} s={[bw, bh, .2 + rnd() * .04]} p={[x + bw / 2 + lean * .3, y + bh / 2, .01]} rz={-lean} c={BOOKS[Math.floor(rnd() * BOOKS.length)]} rough={.8} />);
				x += bw + .004;
			}
			x += .02;
		}
	}
	return (
		<At p={p} r={r}>
			<B s={[w, h, .03]} p={[0, h / 2, -.14]} c={c} />
			{[-1, 1].map((s) => <B key={s} s={[.04, h, .3]} p={[s * (w / 2 - .02), h / 2, 0]} c={c} />)}
			{Array.from({length: shelves + 1}, (_, s) => <B key={s} s={[w - .04, .03, .3]} p={[0, .03 + s * (h - .05) / shelves, 0]} c={c} />)}
			{items}
		</At>
	);
};

export const Whiteboard: React.FC<{p: V3; r?: number; w?: number; h?: number; seed?: number}> = ({p, r, w = 1.8, h = 1.1, seed = 1}) => {
	const rnd = pick(seed);
	return (
		<At p={p} r={r}>
			<B s={[w + .06, h + .06, .03]} p={[0, 0, .015]} c="#b9bcc2" rough={.3} />
			<mesh position={[0, 0, .032]} material={finish('#f7f7f4', '#000000', .2)}><planeGeometry args={[w, h]} /></mesh>
			{Array.from({length: 7}, (_, i) => <B key={i} s={[.2 + rnd() * w * .4, .018, .004]} p={[-w / 2 + .15 + rnd() * w * .45, h / 2 - .15 - i * .12, .035]} c={i < 2 ? '#1d4e89' : i < 5 ? '#22252f' : '#c1272d'} />)}
			<mesh position={[w * .25, -h * .1, .035]} material={finish('#2a9d8f')}><ringGeometry args={[.16, .18, 24]} /></mesh>
			<B s={[w * .6, .03, .08]} p={[0, -h / 2 - .03, .05]} c="#b9bcc2" />
			{['#c1272d', '#1d4e89', '#22252f'].map((m, i) => <Cy key={m} r={.012} h={.12} p={[-.2 + i * .15, -h / 2 + .005, .06]} rot={[0, 0, Math.PI / 2]} c={m} n={8} />)}
		</At>
	);
};

export const WaterCooler: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.32, .95, .32]} p={[0, .475, 0]} c="#e9e4da" rough={.4} />
		<B s={[.2, .12, .04]} p={[0, .78, .16]} c="#bfc4cc" />
		{[-1, 1].map((s) => <B key={s} s={[.03, .05, .04]} p={[s * .05, .74, .18]} c={s < 0 ? '#2a6bc1' : '#c1272d'} />)}
		<mesh position={[0, 1.15, 0]} material={glass('#8fc8ee', .55, .05, 0)}><cylinderGeometry args={[.14, .14, .42, 20]} /></mesh>
		<Cy r={.06} h={.06} p={[0, .97, 0]} c="#8fc8ee" />
	</At>
);

export const CoatRack: React.FC<{p: V3; r?: number; coat?: string}> = ({p, r, coat = '#3a3346'}) => (
	<At p={p} r={r}>
		<Cy r={.2} r2={.22} h={.04} p={[0, .02, 0]} c="#2a1e14" />
		<Cy r={.025} h={1.75} p={[0, .9, 0]} c="#4a2f22" n={10} />
		{[0, 1, 2, 3].map((k) => <Cy key={k} r={.012} h={.18} p={[Math.cos(k * 1.57) * .07, 1.72, Math.sin(k * 1.57) * .07]} rot={[Math.sin(k * 1.57) * .9, 0, -Math.cos(k * 1.57) * .9]} c="#2a1e14" n={6} />)}
		<B s={[.36, .8, .14]} p={[.06, 1.26, .08]} c={coat} rough={.95} rz={.05} />
		<Cy r={.13} r2={.15} h={.1} p={[-.08, 1.8, -.05]} c="#5a4030" />
	</At>
);

export const PaperStack: React.FC<{p: V3; r?: number; n?: number}> = ({p, r = 0, n = 6}) => (
	<At p={p} r={r}>
		{Array.from({length: n}, (_, i) => <B key={i} s={[.21, .006, .297]} p={[Math.sin(i * 2.3) * .01, .003 + i * .007, Math.cos(i * 1.7) * .01]} r={Math.sin(i * 3.1) * .06} c={i === n - 1 ? '#f4f1ea' : '#e9e4da'} />)}
	</At>
);

export const Binders: React.FC<{p: V3; r?: number; n?: number; seed?: number}> = ({p, r, n = 5, seed = 2}) => {
	const rnd = pick(seed);
	return (
		<At p={p} r={r}>
			{Array.from({length: n}, (_, i) => { const c = BOOKS[Math.floor(rnd() * 6)]; return <group key={i}>
				<B s={[.06, .3, .26]} p={[-n * .033 + i * .066, .15, 0]} c={c} rough={.5} />
				<B s={[.062, .06, .1]} p={[-n * .033 + i * .066, .2, .085]} c="#f4f1ea" />
			</group>; })}
		</At>
	);
};

export const DeskLamp: React.FC<{p: V3; r?: number; on?: boolean; c?: string}> = ({p, r, on = true, c = '#22252f'}) => (
	<At p={p} r={r}>
		<Cy r={.08} h={.025} p={[0, .012, 0]} c={c} />
		<Cy r={.012} h={.32} p={[0, .17, -.04]} rot={[-.35, 0, 0]} c={c} n={8} />
		<Cy r={.012} h={.26} p={[0, .38, .04]} rot={[.9, 0, 0]} c={c} n={8} />
		<Cy r={.035} r2={.09} h={.13} p={[0, .4, .16]} rot={[.6, 0, 0]} c={c} />
		{on ? <><mesh position={[0, .35, .2]} material={glowMat('#ffe2a8')}><sphereGeometry args={[.03, 10, 8]} /></mesh>
			<pointLight position={[0, .3, .25]} intensity={.8} distance={1.6} color="#ffd9a0" /></> : null}
	</At>
);

export const WallClock: React.FC<{p: V3; r?: number; s?: number; t?: number}> = ({p, r, s = 1, t = 0}) => (
	<At p={p} r={r} s={s}>
		<Cy r={.2} h={.05} p={[0, 0, .025]} rot={[Math.PI / 2, 0, 0]} c="#22252f" n={28} />
		<Cy r={.18} h={.052} p={[0, 0, .028]} rot={[Math.PI / 2, 0, 0]} c="#f4f1ea" n={28} />
		{Array.from({length: 12}, (_, k) => <B key={k} s={[.012, k % 3 ? .02 : .035, .004]} p={[Math.sin(k * Math.PI / 6) * .15, Math.cos(k * Math.PI / 6) * .15, .056]} rz={-k * Math.PI / 6} c="#22252f" />)}
		<group position={[0, 0, .058]} rotation={[0, 0, -2.1 - t * Math.PI * 2 / 43200]}><B s={[.016, .1, .004]} p={[0, .045, 0]} c="#22252f" /></group>
		<group position={[0, 0, .06]} rotation={[0, 0, -5.2 - t * Math.PI * 2 / 3600]}><B s={[.01, .14, .004]} p={[0, .065, 0]} c="#22252f" /></group>
		<group position={[0, 0, .062]} rotation={[0, 0, -t * 6.28 / 60]}><B s={[.004, .15, .003]} p={[0, .06, 0]} c="#c1272d" /></group>
	</At>
);

// a framed picture: frame, mount and a simple painted scene (sky, hills, sun) or an abstract
export const Frame: React.FC<{p: V3; r?: number; w?: number; h?: number; c?: string; art?: string; seed?: number}> = ({p, r, w = .8, h = .6, c = '#2a2420', art = '#5a8cb8', seed = 1}) => {
	const rnd = pick(seed), abstract = rnd() < .5;
	return (
		<At p={p} r={r}>
			<B s={[w, h, .04]} p={[0, 0, .02]} c={c} rough={.4} />
			<mesh position={[0, 0, .041]} material={finish('#f4f1ea')}><planeGeometry args={[w - .08, h - .08]} /></mesh>
			<mesh position={[0, 0, .042]} material={finish(art)}><planeGeometry args={[w - .16, h - .16]} /></mesh>
			{abstract
				? [0, 1, 2].map((k) => <mesh key={k} position={[(rnd() - .5) * (w - .3), (rnd() - .5) * (h - .3), .043 + k * .001]} material={finish(BOOKS[Math.floor(rnd() * BOOKS.length)])}><circleGeometry args={[.05 + rnd() * .1, 20]} /></mesh>)
				: <>
					<mesh position={[0, -(h - .16) * .25, .043]} material={finish('#3f7d58')}><planeGeometry args={[w - .16, (h - .16) * .5]} /></mesh>
					<mesh position={[-(w - .16) * .15, -(h - .16) * .05, .0435]} material={finish('#2f6b4f')}><circleGeometry args={[(h - .16) * .35, 20, 0, Math.PI]} /></mesh>
					<mesh position={[(w - .16) * .28, (h - .16) * .25, .044]} material={finish('#f4d06f', '#3a2a00')}><circleGeometry args={[(h - .16) * .1, 16]} /></mesh>
				</>}
		</At>
	);
};

export const CeilingLight: React.FC<{p: V3; w?: number; d?: number; on?: number}> = ({p, w = 1.2, d = .6, on = 1}) => (
	<group position={p}>
		<B s={[w + .06, .06, d + .06]} p={[0, .03, 0]} c="#d0d4dc" />
		<mesh position={[0, -.001, 0]} rotation={[Math.PI / 2, 0, 0]} material={glowMat(on > .5 ? '#fff6dc' : '#333333')}><planeGeometry args={[w, d]} /></mesh>
	</group>
);

// a light hanging on a cord: shade (cone, dome or industrial bowl) and a glowing bulb
export const Pendant: React.FC<{p: V3; drop?: number; c?: string; kind?: 'cone' | 'dome' | 'bowl'; light?: number; glow?: string}> = ({p, drop = .8, c = '#22252f', kind = 'dome', light = 0, glow = '#ffd9a0'}) => (
	<group position={p}>
		<Cy r={.008} h={drop} p={[0, -drop / 2, 0]} c="#111111" n={6} />
		<group position={[0, -drop, 0]}>
			{kind === 'cone' ? <Cy r={.05} r2={.2} h={.22} p={[0, -.1, 0]} c={c} n={20} /> : null}
			{kind === 'dome' ? <mesh position={[0, -.12, 0]} material={finish(c, '#000000', .4)} castShadow><sphereGeometry args={[.2, 20, 10, 0, Math.PI * 2, 0, Math.PI / 2]} /></mesh> : null}
			{kind === 'bowl' ? <Cy r={.08} r2={.42} h={.22} p={[0, -.1, 0]} c={c} n={24} /> : null}
			<mesh position={[0, -.2, 0]} material={glowMat(glow)}><sphereGeometry args={[.06, 12, 8]} /></mesh>
			{light ? <pointLight position={[0, -.35, 0]} intensity={light} distance={4.5} color={glow} /> : null}
		</group>
	</group>
);

export const Rug: React.FC<{p: V3; w: number; d: number; c: string; border?: string; r?: number}> = ({p, w, d, c, border = '#e9e4da', r}) => (
	<At p={p} r={r}>
		<B s={[w, .012, d]} p={[0, .007, 0]} c={border} rough={1} />
		<B s={[w - .2, .014, d - .2]} p={[0, .008, 0]} c={c} rough={1} />
		<B s={[w - .5, .016, d - .5]} p={[0, .009, 0]} c={border} rough={1} />
		<B s={[w - .56, .018, d - .56]} p={[0, .01, 0]} c={c} rough={1} />
	</At>
);

// pipes run along x: a cylinder held off the wall by brackets, with a valve wheel
export const Pipe: React.FC<{p: V3; len: number; r?: number; c?: string; rot?: number}> = ({p, len, r = .07, c = '#8a4a2a', rot = 0}) => (
	<At p={p} r={rot}>
		<Cy r={r} h={len} p={[0, 0, 0]} rot={[0, 0, Math.PI / 2]} c={c} n={14} />
		{Array.from({length: Math.max(2, Math.round(len / 1.5))}, (_, i) => { const n = Math.max(2, Math.round(len / 1.5)); return <group key={i}>
			<Cy r={r * 1.25} h={.05} p={[-len / 2 + (i + .5) * len / n, 0, 0]} rot={[0, 0, Math.PI / 2]} c="#3a3d45" n={14} />
			<B s={[.04, .04, .16]} p={[-len / 2 + (i + .5) * len / n, 0, -.1]} c="#3a3d45" />
		</group>; })}
		<mesh position={[len * .2, r + .08, 0]} rotation={[Math.PI / 2, 0, 0]} material={finish('#c1272d')}><torusGeometry args={[.08, .012, 6, 16]} /></mesh>
		<Cy r={.012} h={.08} p={[len * .2, r + .04, 0]} c="#3a3d45" n={6} />
	</At>
);

export const Duct: React.FC<{p: V3; len: number; rot?: number}> = ({p, len, rot = 0}) => (
	<At p={p} r={rot}>
		<Cy r={.28} h={len} p={[0, 0, 0]} rot={[0, 0, Math.PI / 2]} c="#b9bcc2" n={20} mat={finish('#b9bcc2', '#000000', .35)} />
		{Array.from({length: Math.round(len / .8)}, (_, i) => <Cy key={i} r={.29} h={.03} p={[-len / 2 + .4 + i * .8, 0, 0]} rot={[0, 0, Math.PI / 2]} c="#9a9ea6" n={20} />)}
		{Array.from({length: Math.round(len / 2.5)}, (_, i) => <Cy key={`h${i}`} r={.008} h={1} p={[-len / 2 + 1.2 + i * 2.5, .78, 0]} c="#333333" n={4} />)}
	</At>
);

export const Mug: React.FC<{p: V3; c?: string}> = ({p, c = '#f4f4f4'}) => (
	<group position={p}>
		<Cy r={.04} r2={.036} h={.1} p={[0, .05, 0]} c={c} n={16} />
		<Cy r={.034} h={.005} p={[0, .095, 0]} c="#3a2416" n={14} />
		<mesh position={[.045, .05, 0]} material={finish(c)}><torusGeometry args={[.025, .008, 6, 12]} /></mesh>
	</group>
);

export const Laptop: React.FC<{p: V3; r?: number; glow?: string; open?: number}> = ({p, r, glow = '#7fc8f8', open = 1.85}) => (
	<At p={p} r={r}>
		<B s={[.34, .018, .24]} p={[0, .009, 0]} c="#b9bcc2" rough={.3} />
		<B s={[.3, .002, .12]} p={[0, .019, -.03]} c="#22252f" />
		<group position={[0, .018, -.12]} rotation={[Math.PI / 2 - open, 0, 0]}>
			<B s={[.34, .01, .23]} p={[0, 0, .115]} c="#b9bcc2" rough={.3} />
			<mesh position={[0, .006, .115]} rotation={[-Math.PI / 2, 0, 0]} material={glowMat(glow)}><planeGeometry args={[.3, .19]} /></mesh>
		</group>
	</At>
);

export const DeskPhone: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.2, .05, .18]} p={[0, .025, 0]} c="#22252f" rx={-.15} />
		<B s={[.07, .035, .2]} p={[-.06, .07, -.01]} c="#2e313b" />
		<mesh position={[.04, .056, .02]} rotation={[-Math.PI / 2 - .15, 0, 0]} material={glowMat('#7fd8a0')}><planeGeometry args={[.07, .035]} /></mesh>
	</At>
);

export const Printer: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.6, .7, .55]} p={[0, .35, 0]} c="#d0d4dc" rough={.4} />
		<B s={[.5, .05, .3]} p={[0, .74, .05]} c="#b9bcc2" />
		<B s={[.46, .02, .2]} p={[0, .5, .3]} c="#f4f1ea" />
		<B s={[.14, .08, .02]} p={[.16, .64, .28]} c="#22252f" />
		<mesh position={[.16, .64, .292]} material={glowMat('#7fc8f8')}><planeGeometry args={[.1, .05]} /></mesh>
	</At>
);

export const Vent: React.FC<{p: V3; r?: number; w?: number; h?: number}> = ({p, r, w = .6, h = .3}) => (
	<At p={p} r={r}>
		<B s={[w, h, .03]} p={[0, 0, .015]} c="#c9ccd2" rough={.4} />
		{Array.from({length: Math.round(h / .05)}, (_, i) => <B key={i} s={[w - .06, .012, .02]} p={[0, -h / 2 + .04 + i * .05, .03]} rx={.5} c="#8a9099" />)}
	</At>
);

export const Radiator: React.FC<{p: V3; r?: number; w?: number}> = ({p, r, w = 1}) => (
	<At p={p} r={r}>
		{Array.from({length: Math.round(w / .07)}, (_, i) => <B key={i} s={[.05, .55, .08]} p={[-w / 2 + .035 + i * .07, .4, 0]} c="#e9e4da" rough={.35} />)}
		<Cy r={.02} h={w} p={[0, .15, 0]} rot={[0, 0, Math.PI / 2]} c="#e9e4da" n={8} />
	</At>
);

export const Pallet: React.FC<{p: V3; r?: number; load?: string; h?: number}> = ({p, r, load, h = .9}) => (
	<At p={p} r={r}>
		{[-1, 0, 1].map((k) => <B key={k} s={[1.2, .1, .1]} p={[0, .05, k * .45]} c="#a88458" />)}
		{Array.from({length: 7}, (_, i) => <B key={i} s={[.14, .025, 1.0]} p={[-.54 + i * .18, .115, 0]} c="#b8946a" />)}
		{load ? <>
			<B s={[1.1, h, .95]} p={[0, .13 + h / 2, 0]} c={load} rough={.9} />
			{[.25, .5, .75].map((y) => <B key={y} s={[1.12, .012, .97]} p={[0, .13 + h * y, 0]} c={shadeTape(load)} rough={.9} />)}
			<mesh position={[0, .13 + h / 2, .48]} material={glass('#ffffff', .18, .1, 0)}><planeGeometry args={[1.12, h]} /></mesh>
			<B s={[.2, .14, .005]} p={[.3, .13 + h * .6, .478]} c="#f4f1ea" />
		</> : null}
	</At>
);
const shadeTape = (c: string) => { const k = new THREE.Color(c); k.offsetHSL(0, 0, -.1); return `#${k.getHexString()}`; };

export const Barrel: React.FC<{p: V3; c?: string}> = ({p, c = '#1d4e89'}) => (
	<group position={p}>
		<Cy r={.29} h={.88} p={[0, .44, 0]} c={c} n={22} mat={finish(c, '#000000', .45)} />
		{[.12, .44, .76].map((y) => <Cy key={y} r={.3} h={.03} p={[0, y, 0]} c={c} n={22} />)}
		<Cy r={.27} h={.01} p={[0, .885, 0]} c="#3a3d45" n={20} />
		<Cy r={.03} h={.02} p={[.14, .895, 0]} c="#22252f" n={8} />
	</group>
);

export const Cone: React.FC<{p: V3}> = ({p}) => (
	<group position={p}>
		<B s={[.36, .03, .36]} p={[0, .015, 0]} c="#e0561f" />
		<Cy r={.03} r2={.14} h={.6} p={[0, .32, 0]} c="#ff6a1f" n={16} />
		<Cy r={.09} r2={.1} h={.08} p={[0, .3, 0]} c="#f4f4f4" n={16} />
	</group>
);

export const Extinguisher: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.3, .04, .04]} p={[0, .95, 0]} c="#3a3d45" />
		<Cy r={.075} h={.5} p={[0, .55, .1]} c="#c1272d" n={16} mat={finish('#c1272d', '#000000', .35)} />
		<Cy r={.03} h={.08} p={[0, .84, .1]} c="#22252f" n={10} />
		<B s={[.1, .02, .03]} p={[.03, .89, .1]} c="#22252f" />
		<B s={[.4, .22, .01]} p={[0, 1.25, .005]} c="#c1272d" />
	</At>
);

export const ExitSign: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.44, .18, .06]} p={[0, 0, .03]} c="#e9e4da" />
		<mesh position={[0, 0, .061]} material={glowMat('#3ddc84')}><planeGeometry args={[.38, .12]} /></mesh>
		{[-.12, -.04, .04, .12].map((x) => <B key={x} s={[.045, .07, .005]} p={[x, 0, .064]} c="#e9f9ef" />)}
	</At>
);

// a security camera on a wall bracket, looking down and across
export const SecurityCam: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<B s={[.1, .1, .03]} p={[0, 0, .015]} c="#e9e4da" />
		<Cy r={.015} h={.2} p={[0, 0, .1]} rot={[Math.PI / 2, 0, 0]} c="#e9e4da" n={8} />
		<group position={[0, -.03, .22]} rotation={[.4, 0, 0]}>
			<B s={[.1, .09, .24]} p={[0, 0, 0]} c="#e9e4da" rough={.35} />
			<Cy r={.035} h={.02} p={[0, 0, .12]} rot={[Math.PI / 2, 0, 0]} c="#111111" n={12} />
			<mesh position={[.03, .03, .121]} material={glowMat('#ff3030')}><circleGeometry args={[.007, 8]} /></mesh>
		</group>
	</At>
);

// a drinks fridge with glass doors: shelves of bottles behind, lit
export const Fridge: React.FC<{p: V3; r?: number; doors?: number; seed?: number}> = ({p, r, doors = 2, seed = 3}) => {
	const rnd = pick(seed), w = doors * .7, cols = ['#c1272d', '#2a6bc1', '#e9c46a', '#3ddc84', '#f4a261', '#e9e4da'];
	return (
		<At p={p} r={r}>
			{/* a hollow cabinet (back, sides, top, base) so the lit shelves show through the glass */}
			<B s={[w + .08, 2.1, .04]} p={[0, 1.05, -.33]} c="#22252f" />
			{[-1, 1].map((sx) => <B key={sx} s={[.04, 2.1, .7]} p={[sx * (w / 2 + .02), 1.05, 0]} c="#22252f" />)}
			<B s={[w + .08, .2, .7]} p={[0, 2.0, 0]} c="#22252f" /><B s={[w + .08, .15, .7]} p={[0, .075, 0]} c="#22252f" />
			<mesh position={[0, 1.05, -.305]} material={glowMat('#dfefff')}><planeGeometry args={[w - .04, 1.75]} /></mesh>
			{[0, 1, 2, 3, 4].map((sh) => <group key={sh}>
				<B s={[w - .04, .015, .55]} p={[0, .3 + sh * .36, -.02]} c="#b9bcc2" />
				{Array.from({length: Math.round(w / .1)}, (_, i) => { const c = cols[Math.floor(rnd() * cols.length)]; return <Cy key={i} r={.035} h={.24} p={[-w / 2 + .07 + i * .1, .43 + sh * .36, .05 + (i % 2) * .08]} c={c} n={10} />; })}
			</group>)}
			{Array.from({length: doors}, (_, d) => { const x = -w / 2 + (d + .5) * .7; return <group key={d}>
				<mesh position={[x, 1.05, .34]} material={glass('#e8f4ff', .1, .05, 0)}><planeGeometry args={[.66, 1.75]} /></mesh>
				{[-1, 1].map((sx) => <B key={sx} s={[.04, 1.8, .03]} p={[x + sx * .33, 1.05, .34]} c="#3a3d45" />)}
				<B s={[.03, .5, .04]} p={[x + .26, 1.1, .37]} c="#d0d4dc" />
			</group>; })}
			<B s={[w + .08, .25, .02]} p={[0, 2.0, .36]} c="#c1272d" />
		</At>
	);
};

// rope barriers: brass posts with a rope sagging between them
export const Stanchions: React.FC<{a: [number, number]; b: [number, number]; n?: number; rope?: string}> = ({a, b, n = 3, rope = '#8c2f39'}) => {
	const pts = Array.from({length: n}, (_, i) => [a[0] + (b[0] - a[0]) * i / (n - 1), a[1] + (b[1] - a[1]) * i / (n - 1)]);
	return (
		<group>
			{pts.map(([x, z], i) => <group key={i} position={[x, 0, z]}>
				<Cy r={.16} h={.03} p={[0, .015, 0]} c="#c9a24a" n={18} mat={finish('#c9a24a', '#000000', .3)} />
				<Cy r={.025} h={.95} p={[0, .5, 0]} c="#c9a24a" n={10} mat={finish('#c9a24a', '#000000', .3)} />
				<mesh position={[0, .99, 0]} material={finish('#c9a24a', '#000000', .3)}><sphereGeometry args={[.04, 10, 8]} /></mesh>
			</group>)}
			{pts.slice(1).map(([x, z], i) => {
				const [px, pz] = pts[i], len = Math.hypot(x - px, z - pz);
				return <group key={i} position={[(x + px) / 2, .82, (z + pz) / 2]} rotation={[0, -Math.atan2(z - pz, x - px), 0]}>
					<group position={[0, .12, 0]} scale={[1, Math.min(.5, .14 / (len / 2)), 1]}><mesh rotation={[0, 0, Math.PI]} material={finish(rope, '#000000', .9)}><torusGeometry args={[len / 2, .02, 6, 24, Math.PI]} /></mesh></group>
				</group>;
			})}
		</group>
	);
};

export const Suitcase: React.FC<{p: V3; r?: number; c?: string}> = ({p, r, c = '#2a3a5a'}) => (
	<At p={p} r={r}>
		<B s={[.42, .62, .25]} p={[0, .36, 0]} c={c} rough={.4} />
		{[-1, 1].map((s) => <B key={s} s={[.012, .6, .26]} p={[s * .12, .36, 0]} c={c} rough={.3} />)}
		<Cy r={.012} h={.35} p={[-.1, .84, -.1]} c="#3a3d45" n={6} /><Cy r={.012} h={.35} p={[.1, .84, -.1]} c="#3a3d45" n={6} />
		<B s={[.24, .03, .03]} p={[0, 1.02, -.1]} c="#22252f" />
		{[-1, 1].map((s) => <Cy key={s} r={.03} h={.03} p={[s * .15, .03, -.1]} rot={[0, 0, Math.PI / 2]} c="#111111" n={10} />)}
	</At>
);

// street furniture
export const Hydrant: React.FC<{p: V3}> = ({p}) => (
	<group position={p}>
		<Cy r={.13} h={.06} p={[0, .03, 0]} c="#b3261e" n={14} />
		<Cy r={.1} h={.5} p={[0, .3, 0]} c="#c1272d" n={14} />
		<mesh position={[0, .56, 0]} material={finish('#c1272d')}><sphereGeometry args={[.1, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2]} /></mesh>
		<Cy r={.03} h={.06} p={[0, .66, 0]} c="#b3261e" n={8} />
		{[-1, 1].map((s) => <Cy key={s} r={.045} h={.1} p={[s * .13, .38, 0]} rot={[0, 0, Math.PI / 2]} c="#b3261e" n={10} />)}
		<Cy r={.055} h={.08} p={[0, .38, .12]} rot={[Math.PI / 2, 0, 0]} c="#b3261e" n={10} />
	</group>
);
export const Mailbox: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		{[[-1, -1], [1, -1], [-1, 1], [1, 1]].map(([x, z], i) => <B key={i} s={[.05, .3, .05]} p={[x * .2, .15, z * .18]} c="#1a3a7a" />)}
		<B s={[.5, .75, .46]} p={[0, .66, 0]} c="#1d4e89" rough={.4} />
		<Cy r={.25} h={.46} p={[0, 1.03, 0]} rot={[Math.PI / 2, 0, 0]} c="#1d4e89" n={20} />
		<B s={[.3, .03, .02]} p={[0, .95, .24]} c="#0f2a55" />
		<B s={[.3, .1, .005]} p={[0, .7, .233]} c="#e9e4da" />
	</At>
);
export const ParkingMeter: React.FC<{p: V3; r?: number}> = ({p, r}) => (
	<At p={p} r={r}>
		<Cy r={.035} h={1.1} p={[0, .55, 0]} c="#3a3d45" n={10} />
		<B s={[.2, .32, .14]} p={[0, 1.25, 0]} c="#5a606b" rough={.35} />
		<mesh position={[0, 1.31, .071]} material={glowMat('#3ddc84')}><planeGeometry args={[.12, .06]} /></mesh>
		<mesh position={[0, 1.4, 0]} material={finish('#5a606b')}><sphereGeometry args={[.1, 14, 8, 0, Math.PI * 2, 0, Math.PI / 2]} /></mesh>
	</At>
);
export const Bollard: React.FC<{p: V3; c?: string}> = ({p, c = '#22263a'}) => (
	<group position={p}><Cy r={.08} h={.85} p={[0, .425, 0]} c={c} n={14} /><mesh position={[0, .85, 0]} material={finish(c)}><sphereGeometry args={[.08, 12, 6, 0, Math.PI * 2, 0, Math.PI / 2]} /></mesh><Cy r={.085} h={.05} p={[0, .7, 0]} c="#e9c46a" n={14} /></group>
);
export const BikeRack: React.FC<{p: V3; r?: number; bike?: string}> = ({p, r, bike}) => (
	<At p={p} r={r}>
		{[-.4, 0, .4].map((x) => <group key={`p${x}`}>{[-1, 1].map((e) => <Cy key={e} r={.025} h={.45} p={[x + e * .32, .225, 0]} c="#9aa0aa" n={8} mat={metal('#9aa0aa')} />)}</group>)}
		{[-.4, 0, .4].map((x) => <mesh key={x} position={[x, .45, 0]} material={finish('#9aa0aa', '#000000', .35)} castShadow><torusGeometry args={[.32, .025, 6, 18, Math.PI]} /></mesh>)}
		{bike ? <group position={[0, 0, .1]} rotation={[0, Math.PI / 2, 0]}>
			{[-1, 1].map((s) => <mesh key={s} position={[s * .5, .33, 0]} material={finish('#111111', '#000000', .8)}><torusGeometry args={[.32, .025, 6, 24]} /></mesh>)}
			<Cy r={.02} h={.75} p={[0, .55, 0]} rot={[0, 0, Math.PI / 2]} c={bike} n={6} />
			<Cy r={.02} h={.6} p={[-.25, .45, 0]} rot={[0, 0, -.9]} c={bike} n={6} />
			<Cy r={.02} h={.6} p={[.25, .45, 0]} rot={[0, 0, .9]} c={bike} n={6} />
			<B s={[.2, .04, .08]} p={[-.3, .8, 0]} c="#111111" />
			<B s={[.04, .04, .4]} p={[.42, .85, 0]} c="#111111" />
		</group> : null}
	</At>
);
export const BusShelter: React.FC<{p: V3; r?: number; ad?: string}> = ({p, r, ad = '#e9c46a'}) => (
	<At p={p} r={r}>
		{[-1, 1].map((s) => [-.6, .6].map((z) => <B key={`${s}${z}`} s={[.06, 2.3, .06]} p={[s * 1.4, 1.15, z * .0 + (z < 0 ? -.6 : .55)]} c="#3a3d45" />))}
		<B s={[3.0, .08, 1.4]} p={[0, 2.34, 0]} c="#3a3d45" />
		<mesh position={[0, 1.2, -.62]} material={glass('#cfe3ef', .25, .05, 0)}><planeGeometry args={[2.8, 2.1]} /></mesh>
		<B s={[.06, 1.7, 1.1]} p={[1.4, 1.1, 0]} c={ad} />
		<mesh position={[1.365, 1.1, 0]} rotation={[0, -Math.PI / 2, 0]} material={glowMat('#f4e7c0')}><planeGeometry args={[1, 1.6]} /></mesh>
		{[0, 1, 2].map((k) => <B key={k} s={[1.8, .035, .1]} p={[-.3, .48, -.4 + k * .11]} c="#7a5230" />)}
	</At>
);

// a row of shop fronts across the street: facades, lit windows, awnings, doors, a sign each
// (gap: a stretch either side of x 0 left empty, for a shop of the set's own to stand in the row)
export const ShopRow: React.FC<{z: number; night?: boolean; seed?: number; gap?: number; pavement?: boolean}> = ({z, night = true, seed = 4, gap = 0, pavement = true}) => {
	const rnd = pick(seed), FAC = ['#7a4a3a', '#5a6b8c', '#a8946a', '#4a5a4a', '#8c5a6a', '#6b6a73'], AWN = ['#c1272d', '#1d4e89', '#2a6b4f', '#e9c46a', '#3b3346'];
	const xs = gap ? [-1, 1].flatMap((d) => [0, 1, 2, 3].map((k) => d * (gap + 2 + k * 4))) : Array.from({length: 9}, (_, i) => -16 + i * 4);
	const shops = xs.map((x) => ({x, h: 4 + rnd() * 3.5, c: FAC[Math.floor(rnd() * FAC.length)], a: AWN[Math.floor(rnd() * AWN.length)], lit: rnd() < .75}));
	return (
		<group position={[0, 0, z]}>
			{pavement ? <B s={[40, .12, 2.2]} p={[0, .06, 1.6]} c={night ? '#3a4058' : '#a3a6ad'} /> : null}
			{shops.map((s, i) => <group key={i} position={[s.x, 0, 0]}>
				<B s={[3.96, s.h, 1]} p={[0, s.h / 2, 0]} c={s.c} />
				<B s={[4.0, .18, 1.1]} p={[0, s.h + .05, 0]} c="#2a2c33" />
				<mesh position={[-.5, 1.05, .51]} material={glowMat(night && s.lit ? '#ffcf7a' : '#2a3a4a')}><planeGeometry args={[2.2, 1.5]} /></mesh>
				<B s={[2.3, .08, .06]} p={[-.5, 1.85, .52]} c="#2a2c33" /><B s={[2.3, .08, .06]} p={[-.5, .26, .52]} c="#2a2c33" />
				<B s={[.8, 2, .06]} p={[1.3, 1, .51]} c="#1c2230" />
				<B s={[3.6, .05, .8]} p={[0, 2.35, .85]} c={s.a} rx={.35} />
				{Array.from({length: Math.floor((s.h - 3) / 1.1)}, (_, f) => [-1.1, 0, 1.1].map((wx) => <mesh key={`${f}${wx}`} position={[wx, 3.4 + f * 1.1, .51]} material={glowMat(night && rnd() < .5 ? '#ffd9a0' : '#1c2433')}><planeGeometry args={[.6, .7]} /></mesh>))}
			</group>)}
		</group>
	);
};

// a robot arm on a base (an industrial welding/picking arm), swinging with t
export const RobotArm: React.FC<{p: V3; r?: number; t: number; c?: string}> = ({p, r, t, c = '#e07a1f'}) => {
	const a = Math.sin(t * .9) * .8, b = -.6 + Math.sin(t * 1.3) * .35, cc = .9 + Math.sin(t * 1.7) * .3;
	return (
		<At p={p} r={r}>
			<Cy r={.35} r2={.4} h={.25} p={[0, .125, 0]} c="#3a3d45" />
			<group rotation={[0, a, 0]} position={[0, .25, 0]}>
				<Cy r={.25} h={.3} p={[0, .15, 0]} c={c} mat={finish(c, '#000000', .4)} />
				<group position={[0, .35, 0]} rotation={[0, 0, b]}>
					<B s={[.18, 1.2, .2]} p={[0, .6, 0]} c={c} rough={.4} />
					<Cy r={.13} h={.26} p={[0, 0, 0]} rot={[Math.PI / 2, 0, 0]} c="#3a3d45" />
					<group position={[0, 1.2, 0]} rotation={[0, 0, cc]}>
						<Cy r={.1} h={.24} p={[0, 0, 0]} rot={[Math.PI / 2, 0, 0]} c="#3a3d45" />
						<B s={[.13, .9, .14]} p={[0, .45, 0]} c={c} rough={.4} />
						<group position={[0, .95, 0]}>
							<Cy r={.06} h={.12} p={[0, 0, 0]} c="#3a3d45" />
							<B s={[.03, .12, .03]} p={[-.04, .1, 0]} c="#9aa0aa" /><B s={[.03, .12, .03]} p={[.04, .1, 0]} c="#9aa0aa" />
						</group>
					</group>
				</group>
			</group>
			<B s={[.5, .015, .5]} p={[0, .008, 0]} c="#e9c46a" />
		</At>
	);
};

// a control panel on legs: angled face, buttons, a stack light
export const ControlPanel: React.FC<{p: V3; r?: number; t?: number}> = ({p, r, t = 0}) => (
	<At p={p} r={r}>
		<B s={[.7, 1, .4]} p={[0, .5, 0]} c="#5a606b" />
		<B s={[.72, .05, .5]} p={[0, 1.05, .04]} c="#3a3d45" rx={-.5} />
		<mesh position={[-.12, 1.09, .07]} rotation={[-Math.PI / 2 + .5, 0, 0]} material={glowMat('#7fc8f8')}><planeGeometry args={[.3, .18]} /></mesh>
		{[0, 1, 2, 3].map((k) => <Cy key={k} r={.025} h={.03} p={[.12 + (k % 2) * .1, 1.1 - Math.floor(k / 2) * .04, .02 + Math.floor(k / 2) * .08]} rot={[-.5, 0, 0]} c={['#c1272d', '#3ddc84', '#e9c46a', '#2a6bc1'][k]} n={10} />)}
		<Cy r={.015} h={.4} p={[.3, 1.25, -.15]} c="#3a3d45" n={6} />
		{['#3ddc84', '#e9c46a', '#c1272d'].map((c, k) => <mesh key={c} position={[.3, 1.5 + k * .09, -.15]} material={(k === 0 || (k === 1 && Math.sin(t * 4) > 0)) ? glowMat(c) : finish(c)}><cylinderGeometry args={[.04, .04, .08, 12]} /></mesh>)}
	</At>
);

// a lighting truss across a stage with spotlights hanging under it
export const Truss: React.FC<{p: V3; len: number; lights?: number; aim?: number}> = ({p, len, lights = 6, aim = .5}) => (
	<group position={p}>
		{[[-1, -1], [-1, 1], [1, -1], [1, 1]].map(([y, z], i) => <Cy key={i} r={.025} h={len} p={[0, y * .15, z * .15]} rot={[0, 0, Math.PI / 2]} c="#9aa0aa" n={8} mat={metal('#9aa0aa')} />)}
		{Array.from({length: Math.round(len / .3)}, (_, i) => <Cy key={i} r={.012} h={.42} p={[-len / 2 + i * .3, 0, 0]} rot={[i % 2 ? .78 : -.78, 0, 0]} c="#9aa0aa" n={6} mat={metal('#9aa0aa')} />)}
		{Array.from({length: lights}, (_, i) => <group key={`l${i}`} position={[-len / 2 + (i + .5) * len / lights, -.3, 0]} rotation={[aim, 0, 0]}>
			<Cy r={.1} r2={.13} h={.3} p={[0, 0, 0]} rot={[Math.PI / 2, 0, 0]} c="#22252f" n={14} />
			<mesh position={[0, 0, .151]} material={glowMat(i % 3 === 1 ? '#7fc8f8' : '#fff1d0')}><circleGeometry args={[.11, 14]} /></mesh>
		</group>)}
	</group>
);

export const Speaker: React.FC<{p: V3; r?: number; h?: number}> = ({p, r, h = 1.4}) => (
	<At p={p} r={r}>
		<B s={[.6, h, .5]} p={[0, h / 2, 0]} c="#16181f" rough={.9} />
		{Array.from({length: Math.max(1, Math.floor((h - .1) / .55))}, (_, i) => { const n = Math.max(1, Math.floor((h - .1) / .55)); return <group key={i}>
			<Cy r={.22} h={.02} p={[0, (i + .5) * h / n, .25]} rot={[Math.PI / 2, 0, 0]} c="#2a2c33" n={20} />
			<Cy r={.08} h={.03} p={[0, (i + .5) * h / n, .26]} rot={[Math.PI / 2, 0, 0]} c="#3a3d45" n={14} />
		</group>; })}
	</At>
);

// a wall of safe deposit boxes: doors with keyholes and number plates
export const DepositWall: React.FC<{p: V3; r?: number; cols?: number; rows?: number}> = ({p, r, cols = 8, rows = 7}) => (
	<At p={p} r={r}>
		<B s={[cols * .4 + .1, rows * .32 + .1, .3]} p={[0, (rows * .32 + .1) / 2, 0]} c="#8a8f99" rough={.4} />
		{Array.from({length: cols * rows}, (_, i) => { const x = -cols * .2 + .2 + (i % cols) * .4, y = .21 + Math.floor(i / cols) * .32; return <group key={i}>
			<B s={[.36, .28, .02]} p={[x, y, .16]} c={i % 7 === 3 ? '#b9a26a' : '#a3a8b0'} rough={.3} />
			<Cy r={.018} h={.02} p={[x + .1, y, .175]} rot={[Math.PI / 2, 0, 0]} c="#3a3d45" n={8} />
			<B s={[.08, .03, .005]} p={[x - .08, y + .08, .172]} c="#e9e4da" />
		</group>; })}
	</At>
);

export const MoneyBag: React.FC<{p: V3; s?: number}> = ({p, s = 1}) => (
	<group position={p} scale={s}>
		<mesh position={[0, .2, 0]} material={finish('#c9b48a', '#000000', .95)} castShadow scale={[1, .9, 1]}><sphereGeometry args={[.22, 16, 12]} /></mesh>
		<Cy r={.06} r2={.1} h={.1} p={[0, .42, 0]} c="#c9b48a" n={12} />
		<mesh position={[0, .38, 0]} rotation={[Math.PI / 2, 0, 0]} material={finish('#5a3a22')}><torusGeometry args={[.07, .012, 6, 14]} /></mesh>
		<mesh position={[0, .2, .2]} material={finish('#2a6b4f')}><circleGeometry args={[.08, 16]} /></mesh>
	</group>
);

// a bar's back shelves: bottles of all shapes on lit glass shelves with a mirror behind
export const BackBar: React.FC<{p: V3; w?: number; seed?: number}> = ({p, w = 3.6, seed = 5}) => {
	const rnd = pick(seed), cols = ['#2a6b4f', '#8c5a2a', '#c9a24a', '#e9e4da', '#5a2a3a', '#3a5a8c', '#b3261e'];
	return (
		<group position={p}>
			<mesh position={[0, 1.95, .02]} material={finish('#3a4a5a', '#101820', .15)}><planeGeometry args={[w, 1.3]} /></mesh>
			{[1.45, 1.95, 2.45].map((y, s) => <group key={y}>
				<B s={[w, .03, .26]} p={[0, y, .13]} c="#d9e6ee" rough={.15} />
				<mesh position={[0, y - .02, .26]} material={glowMat('#ffcf8a')}><planeGeometry args={[w, .015]} /></mesh>
				{Array.from({length: Math.floor(w / .14)}, (_, i) => { const tall = .2 + rnd() * .15, c = cols[Math.floor(rnd() * cols.length)], x = -w / 2 + .08 + i * .14 + (rnd() - .5) * .03; return <group key={i}>
					<Cy r={.035 + rnd() * .015} h={tall} p={[x, y + .015 + tall / 2, .12]} c={c} n={10} mat={finish(c, '#000000', .15)} />
					<Cy r={.013} h={.08} p={[x, y + .015 + tall + .04, .12]} c={c} n={6} />
				</group>; })}
			</group>)}
		</group>
	);
};

// a chalkboard menu in a wooden frame
export const Chalkboard: React.FC<{p: V3; r?: number; w?: number; h?: number}> = ({p, r, w = 1.2, h = 1.6}) => (
	<At p={p} r={r}>
		<B s={[w + .08, h + .08, .04]} p={[0, 0, .02]} c="#5a3a22" />
		<mesh position={[0, 0, .041]} material={finish('#1f2a24', '#000000', .95)}><planeGeometry args={[w, h]} /></mesh>
		<B s={[w * .55, .07, .003]} p={[0, h / 2 - .15, .043]} c="#f4f1ea" />
		{Array.from({length: 9}, (_, i) => <group key={i}>
			<B s={[w * (.35 + (i * 37 % 10) / 40), .025, .003]} p={[-w * .12, h / 2 - .35 - i * .13, .043]} c="#e9e4da" />
			<B s={[.1, .025, .003]} p={[w * .36, h / 2 - .35 - i * .13, .043]} c="#e9c46a" />
		</group>)}
	</At>
);

export const Candle: React.FC<{p: V3; t?: number}> = ({p, t = 0}) => (
	<group position={p}>
		<Cy r={.035} h={.05} p={[0, .025, 0]} c="#cfe3ef" n={12} mat={glass('#cfe3ef', .6, .1, 0)} />
		<Cy r={.022} h={.04} p={[0, .03, 0]} c="#f4f1ea" n={10} />
		<mesh position={[0, .07, 0]} scale={[1, 1.6 + Math.sin(t * 13) * .2, 1]} material={glowMat('#ffb347')}><sphereGeometry args={[.012, 8, 6]} /></mesh>
	</group>
);

// a thin cylinder from one point to another (wires, cables)
export const Seg: React.FC<{a: V3; b: V3; r?: number; c?: string}> = ({a, b, r = .005, c = '#111111'}) => {
	const va = new THREE.Vector3(...a), vb = new THREE.Vector3(...b), d = vb.clone().sub(va), len = d.length();
	const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), d.normalize());
	return <mesh position={va.add(vb).multiplyScalar(.5)} quaternion={q} material={finish(c)}><cylinderGeometry args={[r, r, len, 4]} /></mesh>;
};

// string lights hung in a sag between two points
export const StringLights: React.FC<{a: V3; b: V3; n?: number; sag?: number; c?: string}> = ({a, b, n = 14, sag = .4, c = '#ffd08a'}) => {
	const pts: V3[] = Array.from({length: n + 1}, (_, i) => { const u = i / n; return [a[0] + (b[0] - a[0]) * u, a[1] + (b[1] - a[1]) * u - sag * 4 * u * (1 - u), a[2] + (b[2] - a[2]) * u]; });
	return (
		<group>
			{pts.map((q, i) => <mesh key={i} position={[q[0], q[1] - .05, q[2]]} material={glowMat(c)}><sphereGeometry args={[.035, 8, 6]} /></mesh>)}
			{pts.slice(1).map((q, i) => <Seg key={`w${i}`} a={pts[i]} b={q} />)}
		</group>
	);
};

// a big wall screen in a bezel showing a texture (a chart, a board of departures)
export const Screen: React.FC<{p: V3; r?: number; w: number; h: number; map: THREE.Texture}> = ({p, r, w, h, map}) => (
	<At p={p} r={r}>
		<B s={[w + .08, h + .08, .06]} p={[0, 0, .03]} c="#111218" rough={.3} />
		<mesh position={[0, 0, .061]}><planeGeometry args={[w, h]} /><meshBasicMaterial map={map} /></mesh>
	</At>
);

// a column of steel: an I-beam
export const IBeam: React.FC<{p: V3; h: number; c?: string}> = ({p, h, c = '#2f5aa8'}) => (
	<group position={p}>
		<B s={[.3, h, .03]} p={[0, h / 2, -.14]} c={c} rough={.4} /><B s={[.3, h, .03]} p={[0, h / 2, .14]} c={c} rough={.4} />
		<B s={[.03, h, .28]} p={[0, h / 2, 0]} c={c} rough={.4} />
		<B s={[.5, .03, .5]} p={[0, .015, 0]} c="#3a3d45" />
		<B s={[.32, .6, .32]} p={[0, .3, 0]} c="#e9c46a" rough={.6} />
	</group>
);

// a floor stripe (safety lane): yellow, or yellow and black hazard
export const FloorStripe: React.FC<{p: V3; len: number; r?: number; hazard?: boolean; w?: number}> = ({p, len, r, hazard, w = .1}) => (
	<At p={p} r={r}>
		<mesh position={[0, .004, 0]} rotation={[-Math.PI / 2, 0, 0]} material={finish('#e9c46a', '#1a1400', .6)}><planeGeometry args={[len, w]} /></mesh>
		{hazard ? Array.from({length: Math.floor(len / .2)}, (_, i) => <mesh key={i} position={[-len / 2 + .1 + i * .2, .005, 0]} rotation={[-Math.PI / 2, 0, .7]} material={finish('#16181f')}><planeGeometry args={[.06, w * 1.3]} /></mesh>) : null}
	</At>
);

export const Curtain: React.FC<{p: V3; w: number; h: number; c: string}> = ({p, w, h, c}) => (
	<group position={p}>
		<Cy r={.02} h={w + .3} p={[0, h + .05, .05]} rot={[0, 0, Math.PI / 2]} c="#2a2420" n={8} />
		{Array.from({length: Math.round(w / .09)}, (_, i) => <Cy key={i} r={.05} h={h} p={[-w / 2 + i * .09, h / 2, .05 + (i % 2) * .03]} c={c} n={10} mat={finish(c, '#000000', 1)} />)}
	</group>
);
