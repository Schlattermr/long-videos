import React from 'react';
import * as THREE from 'three';
import {LowPerson, Look, Pose} from './Person';
import {Box} from './Sets';

// Background life: people and things that keep moving behind the story, so no shot is a
// still picture. Everything is a function of time; extras keep clear of the cast.

const LOOKS: Look[] = [
	{skin: '#e8b892', shirt: '#6b7fa3', pants: '#2e3648', hair: '#3a2c22', hairStyle: 'short'},
	{skin: '#8d5a3b', shirt: '#c98a3c', pants: '#3a3f4f', hair: '#1c1410', hairStyle: 'bun', skirt: true},
	{skin: '#f0c8a8', shirt: '#7a5a8c', pants: '#22252c', hair: '#8a5a2b', hairStyle: 'long'},
	{skin: '#c98e6a', shirt: '#4f7a5a', pants: '#3a4a6b', hair: '#2a1d14', hairStyle: 'curly'},
	{skin: '#e3ad86', shirt: '#9a4a4a', pants: '#2b2f3a', hair: '#6b6b6b', hairStyle: 'side'},
];
type V2 = [number, number];
const far = (p: V2, cast: V2[], d = .9) => cast.every((c) => Math.hypot(c[0] - p[0], c[1] - p[1]) > d);

// a person pacing back and forth between two points
const Pacer: React.FC<{a: V2; b: V2; speed: number; t: number; look: Look; phase: number; cast: V2[]; pause?: Pose}> = ({a, b, speed, t, look, phase, cast, pause = 'think'}) => {
	const d = Math.hypot(b[0] - a[0], b[1] - a[1]); const cycle = 2 * d / speed + 6;
	let u = ((t + phase * 7) % cycle) / cycle; let pos: V2, rot: number, pose: Pose = 'walk';
	const legs = (2 * d / speed) / cycle;
	if (u < legs / 2) { const k = u / (legs / 2); pos = [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]; rot = Math.atan2(b[0] - a[0], b[1] - a[1]); }
	else if (u < legs / 2 + (1 - legs) / 2) { pos = b; rot = Math.atan2(b[0] - a[0], b[1] - a[1]) + Math.PI / 2; pose = pause; }
	else if (u < legs + (1 - legs) / 2) { const k = (u - legs / 2 - (1 - legs) / 2) / (legs / 2); pos = [b[0] + (a[0] - b[0]) * k, b[1] + (a[1] - b[1]) * k]; rot = Math.atan2(a[0] - b[0], a[1] - b[1]); }
	else { pos = a; rot = Math.atan2(b[0] - a[0], b[1] - a[1]) - Math.PI / 2; pose = pause; }
	if (!far(pos, cast)) return null;
	return <LowPerson look={look} pose={pose} t={t + phase} pos={[pos[0], 0, pos[1]]} rotY={rot} gesture={.4} phase={phase} />;
};
// someone crossing the frame in one direction, again and again
const Passer: React.FC<{z: number; speed: number; t: number; look: Look; phase: number; dir?: 1 | -1; span?: number}> = ({z, speed, t, look, phase, dir = 1, span = 18}) => {
	const x = (((t * speed + phase * span) % span) - span / 2) * dir;
	return <LowPerson look={look} pose="walk" t={t + phase} pos={[x, 0, z]} rotY={dir > 0 ? Math.PI / 2 : -Math.PI / 2} gesture={0} />;
};
const Car: React.FC<{z: number; speed: number; t: number; color: string; phase: number; dir?: 1 | -1}> = ({z, speed, t, color, phase, dir = 1}) => {
	const span = 34, x = (((t * speed + phase * span) % span) - span / 2) * dir;
	return (
		<group position={[x, 0, z]} rotation={[0, dir > 0 ? 0 : Math.PI, 0]}>
			<Box s={[1.9, .45, .9]} p={[0, .38, 0]} c={color} /><Box s={[1.0, .35, .8]} p={[-.1, .78, 0]} c={color} />
			<mesh position={[.96, .42, .28]} material={new THREE.MeshBasicMaterial({color: '#fff3c0'})}><boxGeometry args={[.04, .1, .16]} /></mesh>
			<mesh position={[.96, .42, -.28]} material={new THREE.MeshBasicMaterial({color: '#fff3c0'})}><boxGeometry args={[.04, .1, .16]} /></mesh>
			{[-.6, .6].map((wx) => [-.42, .42].map((wz) => <Box key={`${wx}${wz}`} s={[.36, .36, .14]} p={[wx, .18, wz]} c="#15161c" />))}
		</group>
	);
};

export const Extras: React.FC<{set: string; t: number; cast: V2[]}> = ({set, t, cast}) => {
	switch (set) {
		case 'street':
		case 'storefront':
			return (<>
				<Passer z={-1.7} speed={1.1} t={t} look={LOOKS[0]} phase={.1} />
				<Passer z={-1.9} speed={.9} t={t} look={LOOKS[2]} phase={.6} dir={-1} />
				<Car z={-2.3} speed={5} t={t} color="#c1272d" phase={.2} />
				<Car z={-3.3} speed={4.2} t={t} color="#e9c46a" phase={.7} dir={-1} />
			</>);
		case 'store':
			return (<>
				<Pacer a={[-2.4, -2.4]} b={[-2.4, -.4]} speed={.7} t={t} look={LOOKS[2]} phase={.2} cast={cast} />
				<Pacer a={[2.6, -2.6]} b={[2.6, -.6]} speed={.6} t={t} look={LOOKS[4]} phase={.7} cast={cast} />
			</>);
		case 'aisle':
			return <Pacer a={[.3, -7]} b={[.3, -4.2]} speed={.5} t={t} look={LOOKS[3]} phase={.4} cast={cast} pause="think" />;
		case 'boardroom':
			return (<>{([[1.5, -1.9], [-1.5, -1.9], [.5, -1.9]] as V2[]).filter((p) => far(p, cast, 1)).slice(0, 2).map((p, i) => (
				<LowPerson key={i} look={LOOKS[i + 2]} pose="sit" t={t + i} pos={[p[0], 0, p[1]]} rotY={0} gesture={.5} phase={i * 2.1} />))}</>);
		case 'trading_floor':
			return (<>{([[-4, -3.5], [-2, -1], [2, -3.5], [4, -1], [0, 1.2]] as V2[]).filter((p) => far(p, cast, 1.2)).map((p, i) => (
				<LowPerson key={i} look={LOOKS[i % 5]} pose={i % 2 ? 'type' : 'phone'} t={t + i} pos={[p[0], 0, p[1]]} rotY={Math.PI} gesture={.6} phase={i * 1.3} />))}</>);
		case 'warehouse': {
			const x = Math.sin(t * .35) * 4;
			return (<>
				<group position={[x, 0, 2.2]} rotation={[0, Math.cos(t * .35) > 0 ? Math.PI / 2 : -Math.PI / 2, 0]}>
					<Box s={[1, .6, 1.6]} p={[0, .5, 0]} c="#f2c230" /><Box s={[.9, .9, .1]} p={[0, 1.3, -.5]} c="#222" />
					<Box s={[.8, .05, .6]} p={[0, .3 + (Math.sin(t * .9) + 1) * .4, 1.1]} c="#333" /><Box s={[.5, .4, .5]} p={[0, .55 + (Math.sin(t * .9) + 1) * .4, 1.1]} c="#c49a64" />
				</group>
				<Pacer a={[-5, -1]} b={[-1.5, -1]} speed={.8} t={t} look={LOOKS[3]} phase={.5} cast={cast} pause="point" />
			</>);
		}
		case 'factory':
			return <Pacer a={[-3.5, -.6]} b={[2.5, -.6]} speed={.6} t={t} look={LOOKS[4]} phase={.3} cast={cast} pause="type" />;
		case 'courtroom':
			return (<>{([[-2.4, 2.0], [.8, 2.0], [2.4, 2.0]] as V2[]).map((p, i) => (
				<LowPerson key={i} look={LOOKS[i]} pose="sit" t={t + i} pos={[p[0], 0, p[1]]} rotY={Math.PI} gesture={.4} phase={i * 1.7} />))}</>);
		case 'keynote':
			return (<>{Array.from({length: 18}, (_, i) => {
				const x = -4.5 + (i % 9) * 1.1, z = 2.2 + Math.floor(i / 9) * 1.1, sway = Math.sin(t * 1.4 + i) * .03;
				return <mesh key={i} position={[x + sway, .95 + Math.floor(i / 9) * .2, z]} material={new THREE.MeshLambertMaterial({color: '#0c0e16', flatShading: true})}><icosahedronGeometry args={[.22, 0]} /></mesh>;
			})}</>);
		default:
			return null;
	}
};
