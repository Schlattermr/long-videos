import React from 'react';
import * as THREE from 'three';
import {finish, rounded} from './Finish';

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
		let z = -len / 2 + .08;
		while (z < len / 2 - .15) {
			const kind = r(), col = colors[Math.floor(r() * colors.length)], y = .12 + row * .42;
			if (kind < .45) { const w = .14 + r() * .12, h = .2 + r() * .14; items.push(<B key={items.length} s={[.22, h, w]} p={[side * .2, y + h / 2, z + w / 2]} c={col} />); z += w + .03; }
			else if (kind < .75) { const h = .2 + r() * .08; items.push(<group key={items.length}><Cy r={.04} h={h} p={[side * .2, y + h / 2, z + .05]} c={col} n={12} /><Cy r={.015} h={.06} p={[side * .2, y + h + .03, z + .05]} c="#e9e4da" n={8} /></group>); z += .11; }
			else { items.push(<Cy key={items.length} r={.045} h={.12} p={[side * .2, y + .06, z + .05]} c={col} n={14} />); z += .11; }
		}
	}
	return (
		<group>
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
		<group>
			{[-1, 1].map((sx) => [-1, 1].map((sz) => <B key={`${sx}${sz}`} s={[.08, levels * 1.4 + .3, .08]} p={[sx * w / 2, (levels * 1.4 + .3) / 2, sz * .5]} c={up} />))}
			{[-1, 1].map((sx) => Array.from({length: levels * 2}, (_, k) => <B key={`x${sx}${k}`} s={[.025, 1.05, .025]} p={[sx * w / 2, .5 + k * .7, 0]} c={up} rx={k % 2 ? .8 : -.8} />))}
			{Array.from({length: levels}, (_, l) => [-1, 1].map((sz) => <B key={`m${l}${sz}`} s={[w, .1, .06]} p={[0, .1 + l * 1.4, sz * .5]} c={beam} />))}
			{boxes}
		</group>
	);
};

// a forklift (pointing along +z): body, counterweight, cage, seat, wheel, mast and forks
export const Forklift: React.FC<{lift?: number}> = ({lift = 0}) => (
	<group>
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
	<group>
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
