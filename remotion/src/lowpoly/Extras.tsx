import React from 'react';
import {finish} from './Finish';
import * as D from './Detail';
import {LowPerson, Look, Pose, PULL_HAND} from './Person';
import {Box} from './Sets';
import {Plan, clearLine} from './Floor';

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
// A path for an extra that keeps clear of the cast and of the furniture all the way along: the given
// one, else the same one moved back or forward a little, else none (the extra isn't in this shot at
// all). The cast is everywhere they are over the whole shot, so the choice holds for all of it and
// nobody vanishes or pops up mid-shot when they'd cross someone.
const clearPath = (a: V2, b: V2, cast: V2[], plan: Plan | undefined, d = 1): [V2, V2] | null => {
	for (const dz of [0, -.8, .8, -1.6, 1.6]) {
		const a2: V2 = [a[0], a[1] + dz], b2: V2 = [b[0], b[1] + dz];
		let ok = !plan || clearLine({...plan, bounds: [-99, 99, -99, 99]}, a2, b2, [], .3);
		for (let k = 0; k <= 40 && ok; k++) ok = far([a2[0] + (b2[0] - a2[0]) * k / 40, a2[1] + (b2[1] - a2[1]) * k / 40], cast, d);
		if (ok) return [a2, b2];
	}
	return null;
};

// Anyone moving who would come right up to the lens during the shot isn't in it at all: they vanished as they
// reached the camera and popped back once past it. lens: where the camera goes, from when to when, how near is near.
export type LensSpec = {at: [number, number, number][]; from: number; to: number; near: number};
const Lens = React.createContext<LensSpec | undefined>(undefined);
const useAtLens = (where: (t: number) => V2): boolean => {
	const l = React.useContext(Lens);
	if (!l) return false;
	for (let t = l.from; t <= l.to + .2; t += .2) { const [x, z] = where(t); if (l.at.some((c) => Math.hypot(c[0] - x, c[2] - z) < l.near)) return true; }
	return false;
};

// a person pacing back and forth between two points
const Pacer: React.FC<{a: V2; b: V2; speed: number; t: number; look: Look; phase: number; cast: V2[]; plan?: Plan; pause?: Pose}> = ({a: a0, b: b0, speed, t, look, phase, cast, plan, pause = 'think'}) => {
	const path = clearPath(a0, b0, cast, plan), [a, b] = path ?? [a0, b0];
	// walk a -> b, pause, walk back, pause: starting and stopping gently, turning (not snapping) at each end
	const d = Math.hypot(b[0] - a[0], b[1] - a[1]), W = d / speed, P = 3, C = 2 * W + 2 * P;
	const when = (tt: number) => (((tt + phase * 7) % C) + C) % C, tc = when(t);
	const go = Math.atan2(b[0] - a[0], b[1] - a[1]), back = Math.atan2(a[0] - b[0], a[1] - b[1]);
	const sm = (u: number) => { const c = Math.min(1, Math.max(0, u)); return c * c * (3 - 2 * c); };
	const turn = (x: number, y: number, u: number) => x + ((((y - x + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI) * sm(u);
	const along = (u: number): V2 => { const k = u < W ? sm(u / W) : u < W + P ? 1 : u < 2 * W + P ? 1 - sm((u - W - P) / W) : 0; return [a[0] + (b[0] - a[0]) * k, a[1] + (b[1] - a[1]) * k]; };
	const atLens = useAtLens((tt) => along(when(tt)));
	if (!path || atLens) return null;
	const pos = along(tc);
	let rot: number, pose: Pose, from: Pose, since: number;
	if (tc < W) { rot = turn(go - Math.PI / 2, go, tc / .4); pose = 'walk'; from = pause; since = tc; }
	else if (tc < W + P) { rot = turn(go, go + Math.PI / 2, (tc - W) / .5); pose = pause; from = 'walk'; since = tc - W; }
	else if (tc < 2 * W + P) { rot = turn(go + Math.PI / 2, back, (tc - W - P) / .4); pose = 'walk'; from = pause; since = tc - W - P; }
	else { rot = turn(back, go - Math.PI / 2, (tc - 2 * W - P) / .5); pose = pause; from = 'walk'; since = tc - 2 * W - P; }
	return <LowPerson look={look} pose={pose} from={from} since={since} t={t + phase} pos={[pos[0], 0, pos[1]]} rotY={rot} gesture={.4} phase={phase} />;
};
// someone crossing the frame in one direction, again and again
// the line someone crosses on: the one given, else the nearest clear one (nobody in the cast on it, no
// tree, bench or planter in the way), else none (they aren't in this shot)
// (within room of the given line, so two crossings never drift onto one line)
const crossing = (z: number, cast: V2[], plan: Plan | undefined, room: number): number | null => {
	for (let k = 0; k <= Math.round(room / .1) * 2; k++) {
		const z2 = z + (k % 2 ? 1 : -1) * Math.ceil(k / 2) * .1;
		if (cast.every((c) => Math.abs(c[1] - z2) > .7) && (!plan || clearLine({...plan, bounds: [-99, 99, -99, 99]}, [plan.bounds[0], z2], [plan.bounds[1], z2], [], .3))) return z2;
	}
	return null;
};
const Passer: React.FC<{z: number; speed: number; t: number; look: Look; phase: number; dir?: 1 | -1; span?: number; cast: V2[]; plan?: Plan; room?: number}> = ({z: z0, speed, t, look, phase, dir = 1, span = 18, cast, plan, room = .2}) => {
	const z = crossing(z0, cast, plan, room), at = (tt: number) => (((tt * speed + phase * span) % span) - span / 2) * dir;
	const atLens = useAtLens((tt) => [at(tt), z ?? 0]);
	if (z === null || atLens) return null;
	const x = at(t);
	return <LowPerson look={look} pose="walk" t={t + phase} pos={[x, 0, z]} rotY={dir > 0 ? Math.PI / 2 : -Math.PI / 2} gesture={0} />;
};
// a traveller pulling a wheeled case across the frame: the case trails on its wheels, tilted back, its handle in the
// traveller's right hand and its wheels and handle side toward them (it used to float half a metre behind, upright,
// and for those walking right it faced the wrong way, so it plainly followed them rather than being pulled)
const Traveller: React.FC<{z: number; speed: number; t: number; look: Look; phase: number; dir?: 1 | -1; span?: number; cast: V2[]; plan?: Plan; room?: number; c: string}> = ({z: z0, speed, t, look, phase, dir = 1, span = 18, cast, plan, room = .2, c}) => {
	const z = crossing(z0, cast, plan, room), at = (tt: number) => (((tt * speed + phase * span) % span) - span / 2) * dir;
	const atLens = useAtLens((tt) => [at(tt), z ?? 0]);
	if (z === null || atLens) return null;
	const x = at(t);
	// the hand in the world (the traveller faces +x when dir is 1: their own +z turned by rotY)
	const hx = x + PULL_HAND[2] * dir, hy = PULL_HAND[1], hz = z - PULL_HAND[0] * dir;
	// the case's handle bar is .99 m above its axle: tilted by phi it reaches the hand's height
	const reach = .99, phi = Math.acos(Math.min(1, (hy - .03) / reach));
	const px = hx - dir * reach * Math.sin(phi);
	return (<group>
		<LowPerson look={look} pose="walk" t={t + phase} pos={[x, 0, z]} rotY={dir > 0 ? Math.PI / 2 : -Math.PI / 2} gesture={0} pull />
		<group position={[px, .03, hz]} rotation={[0, 0, -dir * phi]}>
			<D.Suitcase p={[-.1 * dir, -.03, 0]} r={-dir * Math.PI / 2} c={c} />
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

export const Extras: React.FC<{set: string; t: number; cast: V2[]; plan?: Plan; lens?: LensSpec}> = ({lens, ...p}) => <Lens.Provider value={lens}><People {...p} /></Lens.Provider>;
const People: React.FC<{set: string; t: number; cast: V2[]; plan?: Plan}> = ({set, t, cast, plan}) => {
	switch (set) {
		case 'street':   // the cast on the near pavement; people pass behind them, cars on the road beyond
			return (<>
				<Passer z={-1.65} room={.05} speed={1.1} t={t} look={LOOKS[0]} phase={.1} cast={cast} plan={plan} />
				<Passer z={-.95} room={.1} speed={.9} t={t} look={LOOKS[2]} phase={.6} dir={-1} cast={cast} plan={plan} />
				<Car z={-3.35} speed={5} t={t} color="#c1272d" phase={.2} />
				<Car z={-4.45} speed={4.2} t={t} color="#e9c46a" phase={.7} dir={-1} />
			</>);
		case 'storefront':   // the pavement in front of the store: passers-by, no road
			return (<>
				<Passer z={-1.05} speed={1.1} t={t} look={LOOKS[0]} phase={.1} cast={cast} plan={plan} />
			</>);
		case 'store':
			return (<>
				<Pacer a={[-2.4, -2.4]} b={[-2.4, -.4]} speed={.7} t={t} look={LOOKS[2]} phase={.2} cast={cast} plan={plan} />
				<Pacer a={[2.6, -2.6]} b={[2.6, -.6]} speed={.6} t={t} look={LOOKS[4]} phase={.7} cast={cast} plan={plan} />
			</>);
		case 'aisle':
			return <Pacer a={[.3, -7]} b={[.3, -4.2]} speed={.5} t={t} look={LOOKS[3]} phase={.4} cast={cast} plan={plan} pause="think" />;
		case 'boardroom':
			return (<>{([[1.5, -1.9], [-1.5, -1.9], [.5, -1.9]] as V2[]).filter((p) => far(p, cast, 1)).slice(0, 2).map((p, i) => (
				<LowPerson key={i} look={LOOKS[i + 2]} pose="sit" t={t + i} pos={[p[0], 0, p[1]]} rotY={0} gesture={.5} phase={i * 2.1} />))}</>);
		case 'trading_floor':
			return (<>{([[-4, -3.1], [-2, -.5], [2, -3.1], [4, -.5], [2, 2.1]] as V2[]).filter((p) => far(p, cast, 1.2)).map((p, i) => (
				<LowPerson key={i} look={LOOKS[i % 5]} pose={i % 2 ? 'type' : 'phone'} t={t + i} pos={[p[0], 0, p[1]]} rotY={Math.PI} gesture={.6} phase={i * 1.3} />))}</>);
		case 'warehouse': {
			// a forklift working the racks: forward along them, then backing up (in front of the cast it drove through
			// the parked one and across whoever the shot was of, and spun round on the spot at each end)
			const x = 2.8 + Math.sin(t * .5) * 1.8, clear = cast.every((c) => c[1] > -.5 || c[0] < -1.2);
			return (<>
				{clear ? <group position={[x, 0, -1.85]} rotation={[0, Math.PI / 2, 0]}>
					<D.Forklift lift={(Math.sin(t * .9) + 1) * .4} />
					<Box s={[.5, .4, .5]} p={[0, .45 + (Math.sin(t * .9) + 1) * .4, 1.3]} c="#c49a64" />
				</group> : null}
				<Pacer a={[-5, -1]} b={[-1.5, -1]} speed={.8} t={t} look={LOOKS[3]} phase={.5} cast={cast} plan={plan} pause="point" />
			</>);
		}
		case 'factory':
			return <Pacer a={[-3.5, -.6]} b={[2.5, -.6]} speed={.6} t={t} look={LOOKS[4]} phase={.3} cast={cast} plan={plan} pause="type" />;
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
				<Pacer a={[-3.9, -2.0]} b={[-2.4, -2.0]} speed={.5} t={t} look={LOOKS[2]} phase={.3} cast={cast} plan={plan} pause="read" />
				{far([-4.9, 1.1], cast, 1.1) ? <LowPerson look={LOOKS[3]} pose="phone" t={t} pos={[-4.9, 0, 1.1]} rotY={.9} gesture={.5} phase={1.3} /> : null}
			</>);
		case 'restaurant':   // diners at the back tables, a waiter going between them
			return (<>
				{([[-3.3, -1.2, Math.PI / 2], [3.3, -1.2, -Math.PI / 2], [-.7, -1.2, Math.PI / 2], [.7, -1.2, -Math.PI / 2], [-1.9, -1.2, -Math.PI / 2]] as [number, number, number][])
					.filter(([x, z]) => far([x, z], cast, 1)).slice(0, 4).map(([x, z, r], i) => (
						<LowPerson key={i} look={LOOKS[i % 5]} pose={i % 3 === 1 ? 'laugh' : 'sit'} t={t + i} pos={[x, 0, z]} rotY={r} gesture={.5} phase={i * 1.9} />))}
				<Pacer a={[-4.6, -.3]} b={[4.4, -.3]} speed={.8} t={t} look={LOOKS[4]} phase={.6} cast={cast} plan={plan} pause="clasp" />
			</>);
		case 'bank':   // tellers behind the glass, a queue between the ropes
			return (<>
				{([[-2, -2.47], [2, -2.47]] as V2[]).filter((p) => far(p, cast, 1)).map((p, i) => (
					<LowPerson key={`t${i}`} look={LOOKS[i + 2]} pose={i ? 'type' : 'nod'} t={t + i} pos={[p[0], 0, p[1]]} rotY={0} gesture={.4} phase={i * 2.3} />))}
				{([[-2.6, .9], [-2.6, 1.8], [-2.6, 2.7]] as V2[]).filter((p) => far(p, cast, 1)).map((p, i) => (
					<LowPerson key={`q${i}`} look={LOOKS[(i + 1) % 5]} pose={(['clasp', 'phone', 'pockets'] as Pose[])[i]} t={t + i} pos={[p[0], 0, p[1]]} rotY={Math.PI} gesture={.4} phase={i * 1.4} />))}
			</>);
		case 'airport':   // travellers crossing with their cases
			return (<>
				<Traveller z={-1.45} room={.05} speed={1.2} t={t} look={LOOKS[0]} phase={.15} cast={cast} plan={plan} c="#c1272d" />
				<Traveller z={3.7} speed={1.0} t={t} look={LOOKS[3]} phase={.55} dir={-1} cast={cast} plan={plan} c="#2a3a5a" />
				<Passer z={2.9} room={.1} speed={1.3} t={t} look={LOOKS[2]} phase={.8} cast={cast} plan={plan} />
			</>);
		case 'vault':
			return far([-4.6, .9], cast, 1) ? <LowPerson look={LOOKS[1]} pose="behind_back" t={t} pos={[-4.6, 0, .9]} rotY={.6} gesture={.3} phase={.7} /> : null;
		case 'data_center':
			return <Pacer a={[0, -5.5]} b={[0, -3]} speed={.5} t={t} look={LOOKS[3]} phase={.2} cast={cast} plan={plan} pause="type" />;
		case 'car_lot':
			return <Pacer a={[-3.5, -1.1]} b={[3.5, -1.1]} speed={.6} t={t} look={LOOKS[4]} phase={.4} cast={cast} plan={plan} pause="present" />;
		case 'garage':   // a co-founder heads-down at the folding table
			return far([3, -1.6], cast, 1) ? <LowPerson look={LOOKS[3]} pose="type" t={t} pos={[3, 0, -1.6]} rotY={Math.PI} gesture={.4} phase={.4} /> : null;
		case 'newsroom': {   // camera operators behind the cameras, a floor manager pacing with a count
			const ops: [number, number, number][] = [[-3, 2.2, .45 + Math.PI], [3.2, 1.8, -.5 + Math.PI]];
			return (<>
				{ops.map(([x, z, r], i) => { const p: V2 = [x - Math.sin(r) * .75, z - Math.cos(r) * .75]; return far(p, cast, .9) ?
					<LowPerson key={i} look={LOOKS[i + 1]} pose="pitch" t={t + i} pos={[p[0], 0, p[1]]} rotY={r} gesture={0} phase={i} /> : null; })}
				<Pacer a={[4.0, -.4]} b={[4.0, 1.2]} speed={.4} t={t} look={LOOKS[0]} phase={.5} cast={cast} plan={plan} pause="count" />
			</>);
		}
		case 'press_conference': {   // reporters in the rows, photographers behind their cameras
			const seats: [number, number][] = [[-2.4, 1.6], [-1.6, 1.6], [1.6, 1.6], [3.2, 1.6], [-3.2, 2.6], [-1.6, 2.6], [2.4, 2.6], [1.6, 3.5]];
			return (<>
				{/* (one on their feet with a hand up, in front of their chair, off to the side: they stood in the seat of
				    it, between the camera and the podium) */}
				{seats.map(([x, z], i) => !far([x, z], cast, .9) ? null : (
					<LowPerson key={i} look={LOOKS[i % 5]} pose={i === 3 ? 'wave' : 'sit'} t={t + i} pos={[x, 0, i === 3 ? z - .45 : z]} rotY={Math.PI} gesture={.4} phase={i * 1.7}
						holds={i % 3 === 0 && i !== 3 ? 'newspaper' : undefined} />))}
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
			return <Pacer a={[0, -4.8]} b={[0, -1.6]} speed={.45} t={t} look={LOOKS[1]} phase={.3} cast={cast} plan={plan} pause="clasp" />;
		default:
			return null;
	}
};
