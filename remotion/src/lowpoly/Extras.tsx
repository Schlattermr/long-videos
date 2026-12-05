import React from 'react';
import {finish} from './Finish';
import * as D from './Detail';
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
// A path for an extra that keeps clear of the cast all the way along: the given one, else the same
// one moved back or forward a little, else none (the extra isn't in this shot at all). Chosen once
// for the shot, so nobody vanishes or pops up mid-shot when they'd cross someone.
const clearPath = (a: V2, b: V2, cast: V2[], d = 1): [V2, V2] | null => {
	for (const dz of [0, -.8, .8, -1.6, 1.6]) {
		const a2: V2 = [a[0], a[1] + dz], b2: V2 = [b[0], b[1] + dz];
		let ok = true;
		for (let k = 0; k <= 20 && ok; k++) ok = far([a2[0] + (b2[0] - a2[0]) * k / 20, a2[1] + (b2[1] - a2[1]) * k / 20], cast, d);
		if (ok) return [a2, b2];
	}
	return null;
};

// a person pacing back and forth between two points
const Pacer: React.FC<{a: V2; b: V2; speed: number; t: number; look: Look; phase: number; cast: V2[]; pause?: Pose}> = ({a: a0, b: b0, speed, t, look, phase, cast, pause = 'think'}) => {
	const path = clearPath(a0, b0, cast);
	if (!path) return null;
	const [a, b] = path;
	// walk a -> b, pause, walk back, pause: starting and stopping gently, turning (not snapping) at each end
	const d = Math.hypot(b[0] - a[0], b[1] - a[1]), W = d / speed, P = 3, C = 2 * W + 2 * P;
	const tc = (((t + phase * 7) % C) + C) % C;
	const go = Math.atan2(b[0] - a[0], b[1] - a[1]), back = Math.atan2(a[0] - b[0], a[1] - b[1]);
	const sm = (u: number) => { const c = Math.min(1, Math.max(0, u)); return c * c * (3 - 2 * c); };
	const turn = (x: number, y: number, u: number) => x + ((((y - x + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI) * sm(u);
	let pos: V2, rot: number, pose: Pose, from: Pose, since: number;
	if (tc < W) { const k = sm(tc / W); pos = [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]; rot = turn(go - Math.PI / 2, go, tc / .4); pose = 'walk'; from = pause; since = tc; }
	else if (tc < W + P) { pos = b; rot = turn(go, go + Math.PI / 2, (tc - W) / .5); pose = pause; from = 'walk'; since = tc - W; }
	else if (tc < 2 * W + P) { const k = sm((tc - W - P) / W); pos = [b[0] + (a[0] - b[0]) * k, b[1] + (a[1] - b[1]) * k]; rot = turn(go + Math.PI / 2, back, (tc - W - P) / .4); pose = 'walk'; from = pause; since = tc - W - P; }
	else { pos = a; rot = turn(back, go - Math.PI / 2, (tc - 2 * W - P) / .5); pose = pause; from = 'walk'; since = tc - 2 * W - P; }
	return <LowPerson look={look} pose={pose} from={from} since={since} t={t + phase} pos={[pos[0], 0, pos[1]]} rotY={rot} gesture={.4} phase={phase} />;
};
// someone crossing the frame in one direction, again and again
const Passer: React.FC<{z: number; speed: number; t: number; look: Look; phase: number; dir?: 1 | -1; span?: number; cast: V2[]}> = ({z, speed, t, look, phase, dir = 1, span = 18, cast}) => {
	if (!cast.every((c) => Math.abs(c[1] - z) > .7)) return null;   // their line would pass through someone: not in this shot
	const x = (((t * speed + phase * span) % span) - span / 2) * dir;
	return <LowPerson look={look} pose="walk" t={t + phase} pos={[x, 0, z]} rotY={dir > 0 ? Math.PI / 2 : -Math.PI / 2} gesture={0} />;
};
// a traveller pulling a wheeled case across the frame
const Traveller: React.FC<{z: number; speed: number; t: number; look: Look; phase: number; dir?: 1 | -1; span?: number; cast: V2[]; c: string}> = ({z, speed, t, look, phase, dir = 1, span = 18, cast, c}) => {
	if (!cast.every((p) => Math.abs(p[1] - z) > .7)) return null;
	const x = (((t * speed + phase * span) % span) - span / 2) * dir;
	return (<group>
		<LowPerson look={look} pose="walk" t={t + phase} pos={[x, 0, z]} rotY={dir > 0 ? Math.PI / 2 : -Math.PI / 2} gesture={0} />
		<group position={[x - dir * .55, 0, z + .28]} rotation={[0, 0, dir * .35]}>
			<D.Suitcase p={[0, 0, 0]} r={Math.PI / 2} c={c} />
			<D.Cy r={.012} h={.55} p={[dir * .12, .85, 0]} rot={[0, 0, -dir * .35]} c="#22252f" n={6} />
		</group>
	</group>);
};
const Car: React.FC<{z: number; speed: number; t: number; color: string; phase: number; dir?: 1 | -1}> = ({z, speed, t, color, phase, dir = 1}) => {
	const span = 34, x = (((t * speed + phase * span) % span) - span / 2) * dir;
	return (
		<group position={[x, 0, z]} rotation={[0, dir > 0 ? 0 : Math.PI, 0]}>
			<D.Car c={color} night />
		</group>
	);
};

export const Extras: React.FC<{set: string; t: number; cast: V2[]}> = ({set, t, cast}) => {
	switch (set) {
		case 'street':   // the cast on the near pavement; people pass behind them, cars on the road beyond
			return (<>
				<Passer z={-2.0} speed={1.1} t={t} look={LOOKS[0]} phase={.1} cast={cast} />
				<Passer z={-2.35} speed={.9} t={t} look={LOOKS[2]} phase={.6} dir={-1} cast={cast} />
				<Car z={-3.35} speed={5} t={t} color="#c1272d" phase={.2} />
				<Car z={-4.45} speed={4.2} t={t} color="#e9c46a" phase={.7} dir={-1} />
			</>);
		case 'storefront':   // the pavement in front of the store: passers-by, no road
			return (<>
				<Passer z={-1.75} speed={1.1} t={t} look={LOOKS[0]} phase={.1} cast={cast} />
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
					<D.Forklift lift={(Math.sin(t * .9) + 1) * .4} />
<Box s={[.5, .4, .5]} p={[0, .45 + (Math.sin(t * .9) + 1) * .4, 1.3]} c="#c49a64" />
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
				return <mesh key={i} position={[x + sway, .95 + Math.floor(i / 9) * .2, z]} material={finish('#0c0e16')}><icosahedronGeometry args={[.22, 0]} /></mesh>;
			})}</>);
		case 'office':   // a colleague reading by the whiteboard and pacing; someone on the phone by the water cooler
			return (<>
				<Pacer a={[-4.8, -2.3]} b={[-2.6, -2.3]} speed={.5} t={t} look={LOOKS[2]} phase={.3} cast={cast} pause="read" />
				{far([-4.9, 1.1], cast, 1.1) ? <LowPerson look={LOOKS[3]} pose="phone" t={t} pos={[-4.9, 0, 1.1]} rotY={.9} gesture={.5} phase={1.3} /> : null}
			</>);
		case 'restaurant':   // diners at the back tables, a waiter going between them
			return (<>
				{([[-3.3, -1.2, Math.PI / 2], [3.3, -1.2, -Math.PI / 2], [-.7, -1.6, Math.PI / 2], [.7, -1.6, -Math.PI / 2], [-1.9, -1.2, -Math.PI / 2]] as [number, number, number][])
					.filter(([x, z]) => far([x, z], cast, 1)).slice(0, 4).map(([x, z, r], i) => (
						<LowPerson key={i} look={LOOKS[i % 5]} pose={i % 3 === 1 ? 'laugh' : 'sit'} t={t + i} pos={[x, 0, z]} rotY={r} gesture={.5} phase={i * 1.9} />))}
				<Pacer a={[-4.6, -.3]} b={[4.4, -.3]} speed={.8} t={t} look={LOOKS[4]} phase={.6} cast={cast} pause="clasp" />
			</>);
		case 'bank':   // tellers behind the glass, a queue between the ropes
			return (<>
				{([[-2, -2.35], [2, -2.35]] as V2[]).filter((p) => far(p, cast, 1)).map((p, i) => (
					<LowPerson key={`t${i}`} look={LOOKS[i + 2]} pose={i ? 'type' : 'nod'} t={t + i} pos={[p[0], 0, p[1]]} rotY={0} gesture={.4} phase={i * 2.3} />))}
				{([[-2.6, .9], [-2.6, 1.8], [-2.6, 2.7]] as V2[]).filter((p) => far(p, cast, 1)).map((p, i) => (
					<LowPerson key={`q${i}`} look={LOOKS[(i + 1) % 5]} pose={(['clasp', 'phone', 'pockets'] as Pose[])[i]} t={t + i} pos={[p[0], 0, p[1]]} rotY={Math.PI} gesture={.4} phase={i * 1.4} />))}
			</>);
		case 'airport':   // travellers crossing with their cases
			return (<>
				<Traveller z={-1.7} speed={1.2} t={t} look={LOOKS[0]} phase={.15} cast={cast} c="#c1272d" />
				<Traveller z={-1.2} speed={1.0} t={t} look={LOOKS[3]} phase={.55} dir={-1} cast={cast} c="#2a3a5a" />
				<Passer z={2.9} speed={1.3} t={t} look={LOOKS[2]} phase={.8} cast={cast} />
			</>);
		case 'vault':
			return far([-4.6, .9], cast, 1) ? <LowPerson look={LOOKS[1]} pose="behind_back" t={t} pos={[-4.6, 0, .9]} rotY={.6} gesture={.3} phase={.7} /> : null;
		case 'data_center':
			return <Pacer a={[0, -5.5]} b={[0, -3]} speed={.5} t={t} look={LOOKS[3]} phase={.2} cast={cast} pause="type" />;
		case 'car_lot':
			return <Pacer a={[-3.5, -2.2]} b={[3.5, -2.2]} speed={.6} t={t} look={LOOKS[4]} phase={.4} cast={cast} pause="present" />;
		case 'garage':   // a co-founder heads-down at the folding table
			return far([3, -1.6], cast, 1) ? <LowPerson look={LOOKS[3]} pose="type" t={t} pos={[3, 0, -1.6]} rotY={Math.PI} gesture={.4} phase={.4} /> : null;
		case 'newsroom': {   // camera operators behind the cameras, a floor manager pacing with a count
			const ops: [number, number, number][] = [[-3, 2.2, .45 + Math.PI], [3.2, 1.8, -.5 + Math.PI]];
			return (<>
				{ops.map(([x, z, r], i) => { const p: V2 = [x - Math.sin(r) * .75, z - Math.cos(r) * .75]; return far(p, cast, .9) ?
					<LowPerson key={i} look={LOOKS[i + 1]} pose="pitch" t={t + i} pos={[p[0], 0, p[1]]} rotY={r} gesture={0} phase={i} /> : null; })}
				<Pacer a={[4.4, -.4]} b={[4.4, 1.2]} speed={.4} t={t} look={LOOKS[0]} phase={.5} cast={cast} pause="count" />
			</>);
		}
		case 'press_conference': {   // reporters in the rows, photographers behind their cameras
			const seats: [number, number][] = [[-2.4, 1.6], [-1.6, 1.6], [1.6, 1.6], [3.2, 1.6], [-3.2, 2.6], [-1.6, 2.6], [2.4, 2.6], [1.6, 3.5]];
			return (<>
				{seats.filter((p) => far(p, cast, .9)).map(([x, z], i) => (
					<LowPerson key={i} look={LOOKS[i % 5]} pose={i === 2 ? 'wave' : 'sit'} t={t + i} pos={[x, 0, z]} rotY={Math.PI} gesture={.4} phase={i * 1.7}
						holds={i % 3 === 0 ? 'newspaper' : undefined} />))}
				{([[-4.6, -1.8, .5], [4.4, -1.5, -.5], [4.7, .4, -.8]] as [number, number, number][]).map(([x, z, r], i) => {
					const p: V2 = [x + Math.sin(r) * .45, z + Math.cos(r) * .45]; return far(p, cast, .9) ?
						<LowPerson key={`p${i}`} look={LOOKS[(i + 2) % 5]} pose="pitch" t={t + i} pos={[p[0], 0, p[1]]} rotY={r + Math.PI} gesture={0} phase={i * 1.1} /> : null; })}
			</>);
		}
		case 'lab':   // a technician at the far bench, another at the fume hood
			return (<>
				{far([3.3, -1.3], cast, 1) ? <LowPerson look={LOOKS[2]} pose="read" t={t} pos={[3.3, 0, -1.3]} rotY={0} gesture={.4} phase={.9} holds="folder" /> : null}
				{far([2.3, -2.35], cast, 1) ? <LowPerson look={LOOKS[0]} pose="type" t={t} pos={[2.3, 0, -2.35]} rotY={Math.PI} gesture={.4} phase={2.1} /> : null}
			</>);
		case 'jet':   // a flight attendant up and down the aisle
			return <Pacer a={[0, -4.8]} b={[0, -1.6]} speed={.45} t={t} look={LOOKS[1]} phase={.3} cast={cast} pause="clasp" />;
		default:
			return null;
	}
};
