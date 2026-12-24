import React, {useMemo} from 'react';
import * as THREE from 'three';
import {Bg, Fog, glow, flat, textTex} from './Sets';
import type {SetDef, V3} from './Sets';

// The concept set: an idea that has no room of its own (encryption, a chip, a network, money moving,
// data piling up) shown as a glowing shape in a dark void over a lit grid. People can still stand
// in it and point at the idea. opts.motif chooses the shape (lock | chip | network | money | data),
// opts.accent its colour; every motif moves with t, so no shot of it is a still picture.

const rng = (s: number) => () => ((s = (s * 16807) % 2147483647) / 2147483647);
const mats = new Map<string, THREE.MeshStandardMaterial>();
// a glowing surface that still shades a little (pure glow reads flat)
const neon = (c: string, k = 1) => {
	const key = `${c}|${k}`;
	if (!mats.has(key)) mats.set(key, new THREE.MeshStandardMaterial({color: '#0b0d14', emissive: new THREE.Color(c).multiplyScalar(k), roughness: .35, metalness: .4}));
	return mats.get(key)!;
};
const dark = (c = '#151a26') => flat(c);

// the floor: dark and glossy, with a grid of thin glowing lines fading into the fog
const Grid: React.FC<{c: string; t: number}> = ({c, t}) => {
	const lines = useMemo(() => {
		const g = new THREE.BufferGeometry(), pts: number[] = [];
		for (let i = -20; i <= 20; i++) { pts.push(i, 0, -30, i, 0, 10, -20, 0, i - 10, 20, 0, i - 10); }
		g.setAttribute('position', new THREE.Float32BufferAttribute(pts, 3));
		return new THREE.LineSegments(g, new THREE.LineBasicMaterial({color: c, transparent: true, opacity: .35}));
	}, [c]);
	return (
		<group>
			<mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[60, 60]} /><meshStandardMaterial color="#07090f" roughness={.6} metalness={.6} />{/* (glossier, the idea's light lay on it like a flame at the camera's feet) */}</mesh>
			<primitive object={lines} position={[0, .004, 0]} />
			{/* a ring of light under the idea, breathing */}
			<mesh rotation={[-Math.PI / 2, 0, 0]} position={[0, .01, -2.6]} material={glow(c)}><ringGeometry args={[1.9 + Math.sin(t * 1.4) * .04, 1.96 + Math.sin(t * 1.4) * .04, 64]} /></mesh>
		</group>
	);
};

// motes of light drifting up through the dark
const Motes: React.FC<{c: string; t: number}> = ({c, t}) => {
	const m = useMemo(() => { const g = rng(11); return Array.from({length: 60}, () => ({x: (g() - .5) * 16, z: -9 + g() * 11, y: g() * 6, s: .2 + g() * .5, r: .012 + g() * .02})); }, []);
	return <group>{m.map((p, i) => <mesh key={i} position={[p.x + Math.sin(t * .3 + i) * .2, (p.y + t * p.s * .35) % 6, p.z]} material={glow(i % 3 ? c : '#ffffff')}><sphereGeometry args={[p.r, 6, 4]} /></mesh>)}</group>;
};

// a padlock: the body with a keyhole, the shackle lifting open and snapping shut, turning slowly
const Lock: React.FC<{c: string; t: number}> = ({c, t}) => {
	const open = Math.max(0, Math.sin(t * .9)) ** 2 * .35;
	return (
		<group position={[0, 1.7, -2.6]} rotation={[0, Math.sin(t * .4) * .5, 0]}>
			<mesh material={neon(c, .55)} castShadow><boxGeometry args={[1.5, 1.2, .5]} /></mesh>
			<mesh position={[0, 0, .26]} material={glow('#ffffff')}><circleGeometry args={[.11, 20]} /></mesh>
			<mesh position={[0, -.2, .26]} material={glow('#ffffff')}><planeGeometry args={[.08, .3]} /></mesh>
			<mesh position={[0, .6 + open, 0]} material={neon(c, 1)}><torusGeometry args={[.5, .09, 12, 32, Math.PI]} /></mesh>
			{[-1, 1].map((s) => <mesh key={s} position={[s * .5, .6 + open / 2 - (s > 0 ? open / 2 : 0), 0]} material={neon(c, 1)}><cylinderGeometry args={[.09, .09, .1 + (s < 0 ? open : 0), 12]} /></mesh>)}
		</group>
	);
};

// a chip: a black square with gold pins, traces running out across the floor with pulses on them
const Chip: React.FC<{c: string; t: number}> = ({c, t}) => {
	const traces = useMemo(() => { const g = rng(3); return Array.from({length: 18}, (_, i) => ({a: i / 18 * Math.PI * 2 + g() * .1, l: 3 + g() * 5, k: g()})); }, []);
	return (
		<group position={[0, 0, -2.6]}>
			<group position={[0, 1.4, 0]} rotation={[.9, t * .25, 0]}>
				<mesh material={dark('#10131c')} castShadow><boxGeometry args={[1.6, .16, 1.6]} /></mesh>
				<mesh position={[0, .085, 0]} rotation={[-Math.PI / 2, 0, 0]} material={neon(c, .6 + .4 * Math.sin(t * 3) ** 2)}><planeGeometry args={[.9, .9]} /></mesh>
				{Array.from({length: 4}, (_, side) => Array.from({length: 7}, (_, j) => {
					const u = -.6 + j * .2, r = side * Math.PI / 2;
					return <mesh key={`${side}${j}`} position={[Math.cos(r) * .88 - Math.sin(r) * u, 0, Math.sin(r) * .88 + Math.cos(r) * u]} rotation={[0, -r, 0]} material={neon('#e9c46a', .8)}><boxGeometry args={[.18, .04, .06]} /></mesh>;
				}))}
			</group>
			{traces.map((tr, i) => {
				const x = Math.cos(tr.a), z = Math.sin(tr.a), f = (t * .45 + tr.k) % 1;
				return <group key={i}>
					<mesh position={[x * (1.2 + tr.l / 2), .02, z * (1.2 + tr.l / 2)]} rotation={[0, -tr.a, 0]} material={neon(c, .35)}><boxGeometry args={[tr.l, .01, .03]} /></mesh>
					<mesh position={[x * (1.2 + f * tr.l), .05, z * (1.2 + f * tr.l)]} material={glow('#ffffff')}><sphereGeometry args={[.05, 8, 6]} /></mesh>
				</group>;
			})}
		</group>
	);
};

// a network: nodes hanging in space, joined by thin links with signals running along them
const Network: React.FC<{c: string; t: number}> = ({c, t}) => {
	const {nodes, links} = useMemo(() => {
		const g = rng(7), nodes: V3[] = Array.from({length: 16}, () => [(g() - .5) * 4.4, .6 + g() * 2.6, (g() - .5) * 2.4] as V3);
		const links: [number, number][] = [];
		nodes.forEach((a, i) => nodes.map((b, j) => [j, Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])] as [number, number])
			.filter(([j]) => j > i).sort((p, q) => p[1] - q[1]).slice(0, 2).forEach(([j]) => links.push([i, j])));
		return {nodes, links};
	}, []);
	const up = new THREE.Vector3(0, 1, 0);
	return (
		<group position={[0, 0, -2.8]} rotation={[0, Math.sin(t * .25) * .35, 0]}>   {/* a slow sway, not a spin: the nodes stay behind whoever stands at the idea */}
			{nodes.map((p, i) => <mesh key={i} position={p} material={i % 5 ? neon(c, .9) : glow('#ffffff')}><icosahedronGeometry args={[i % 5 ? .09 : .14, 1]} /></mesh>)}
			{links.map(([i, j], k) => {
				const a = new THREE.Vector3(...nodes[i]), b = new THREE.Vector3(...nodes[j]), d = b.clone().sub(a), mid = a.clone().add(b).multiplyScalar(.5);
				const q = new THREE.Quaternion().setFromUnitVectors(up, d.clone().normalize()), f = (t * .6 + k * .37) % 1, s = a.clone().addScaledVector(d, f);
				return <group key={k}>
					<mesh position={mid.toArray()} quaternion={q} material={neon(c, .4)}><cylinderGeometry args={[.012, .012, d.length(), 5]} /></mesh>
					<mesh position={s.toArray()} material={glow('#ffffff')}><sphereGeometry args={[.035, 6, 4]} /></mesh>
				</group>;
			})}
		</group>
	);
};

// money: a big coin with the dollar sign turning over a pile, coins dropping onto it
const Money: React.FC<{c: string; t: number}> = ({c, t}) => {
	const face = useMemo(() => textTex('$', '#0b0d14', c, 256, 256), [c]);
	const coins = useMemo(() => { const g = rng(9); return Array.from({length: 14}, () => ({x: (g() - .5) * 2.4, z: (g() - .5) * 1.2, k: g()})); }, []);
	return (
		<group position={[0, 0, -2.6]}>
			<group position={[0, 1.9, 0]} rotation={[0, t * .8, 0]}>
				<mesh rotation={[Math.PI / 2, 0, 0]} material={neon('#e9c46a', .7)} castShadow><cylinderGeometry args={[.8, .8, .12, 40]} /></mesh>
				{[1, -1].map((s) => <mesh key={s} position={[0, 0, s * .065]} rotation={[0, s > 0 ? 0 : Math.PI, 0]}><circleGeometry args={[.62, 40]} /><meshBasicMaterial map={face} /></mesh>)}
			</group>
			{Array.from({length: 9}, (_, i) => { const h = .12 + (i % 4) * .1; return <mesh key={`p${i}`} position={[(i % 3 - 1) * .55, h / 2, (Math.floor(i / 3) - 1) * .45]} material={neon('#e9c46a', .45)}><cylinderGeometry args={[.22, .22, h, 20]} /></mesh>; })}   {/* stacks of coins standing on the floor */}
			{coins.map((k, i) => { const f = (t * .5 + k.k) % 1; return <mesh key={i} position={[k.x, 3.4 - f * 3.2, k.z]} rotation={[f * 9, f * 5, 0]} material={neon('#e9c46a', .8)}><cylinderGeometry args={[.12, .12, .025, 16]} /></mesh>; })}
		</group>
	);
};

// data: a block of bars rising and falling like a live chart, small cubes streaming up out of it
const Data: React.FC<{c: string; t: number}> = ({c, t}) => {
	const cubes = useMemo(() => { const g = rng(5); return Array.from({length: 30}, () => ({x: (g() - .5) * 3, z: (g() - .5) * 1.4, k: g()})); }, []);
	return (
		<group position={[0, 0, -2.8]}>
			{Array.from({length: 7}, (_, i) => Array.from({length: 3}, (_, j) => {
				const h = .4 + 1.6 * (.5 + .5 * Math.sin(t * 1.1 + i * .8 + j * 1.7)) * (.5 + i / 12);
				return <mesh key={`${i}${j}`} position={[(i - 3) * .48, h / 2, (j - 1) * .5]} material={neon(j === 1 ? c : '#5a7ab8', j === 1 ? .8 : .45)} castShadow><boxGeometry args={[.34, h, .34]} /></mesh>;
			}))}
			{cubes.map((k, i) => { const f = (t * .3 + k.k) % 1; return <mesh key={i} position={[k.x, 1 + f * 3.2, k.z]} rotation={[f * 4, f * 3, 0]} material={glow(i % 4 ? c : '#ffffff')}><boxGeometry args={[.07, .07, .07]} /></mesh>; })}
		</group>
	);
};

const MOTIFS: Record<string, React.FC<{c: string; t: number}>> = {lock: Lock, chip: Chip, network: Network, money: Money, data: Data};
export const MOTIF_NAMES = Object.keys(MOTIFS);

export const Concept: SetDef['C'] = ({o, t}) => {
	const c = o.accent ?? '#3ad6ff', Motif = MOTIFS[o.motif ?? 'network'] ?? Network;
	return (
		<group>
			<Bg c="#05070d" />
			<Fog c="#05070d" near={7} far={22} />
			<hemisphereLight args={['#8a9ac0', '#10131c', 1.1]} />
			<directionalLight position={[3, 5, 4]} intensity={1.0} color="#dfe8ff" castShadow />
			{/* the idea lights the people from behind, a rim of its colour on them */}
			<pointLight position={[0, 2.2, -2.2]} intensity={6} distance={9} color={c} />
			{/* ... and a soft light from the camera's side their faces (they were black shapes) */}
			<pointLight position={[0, 2.6, 4.5]} intensity={22} distance={9} color="#e6ecff" />
			<Grid c={c} t={t} />
			<Motif c={c} t={t} />
			<Motes c={c} t={t} />
		</group>
	);
};
