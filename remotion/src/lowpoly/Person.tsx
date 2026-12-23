import React, {useMemo} from 'react';
import * as THREE from 'three';
import {Held} from './Variety';
import {finish, rounded} from './Finish';

// A low-poly person: faceted, flat-shaded, no face. Who they are reads from colour,
// silhouette and props (glasses, tie, beard, hair); how they feel reads from the body.

export type Pose =
	| 'stand' | 'walk' | 'point' | 'pitch' | 'crossed' | 'laugh' | 'slump' | 'arms_up' | 'head_in_hands' | 'shrug'
	| 'hands_hips' | 'sit' | 'sit_slump' | 'phone' | 'type' | 'present' | 'wave' | 'think' | 'shocked' | 'handshake'
	| 'clasp' | 'behind_back' | 'pockets' | 'cheer' | 'count' | 'facepalm' | 'clap' | 'nod' | 'lean' | 'read';
export const POSES: Pose[] = ['stand', 'walk', 'point', 'pitch', 'crossed', 'laugh', 'slump', 'arms_up', 'head_in_hands', 'shrug',
	'hands_hips', 'sit', 'sit_slump', 'phone', 'type', 'present', 'wave', 'think', 'shocked', 'handshake',
	'clasp', 'behind_back', 'pockets', 'cheer', 'count', 'facepalm', 'clap', 'nod', 'lean', 'read'];
export type Look = {
	skin: string; shirt: string; pants: string; hair: string; hairStyle: 'short' | 'curly' | 'bald' | 'side' | 'long' | 'bun';
	glasses?: boolean; beard?: boolean; tie?: string; jacket?: string; skirt?: boolean; height?: number;
};

const flat = (color: string, rough = .8) => finish(color, '#000000', rough);

// Joint angles: arms [shoulderZ (out to the side), shoulderX (negative swings forward), elbowX (negative
// bends), twist (turns the upper arm inward, so a bent forearm folds across the body)], right then left;
// head [tilt, turn]; torso lean; legs [hipX, kneeX] (sitting bends them); drop lowers the hips (sitting).
// Solved so the hands land where they should: on the hips, under the chin, at the ear, across the chest.
type Rig = {r: number[]; l: number[]; head: number[]; lean: number; hip: number; knee: number; drop: number};
const base = {hip: 0, knee: 0, drop: 0};
const RIGS: Record<Pose, Rig> = {
	stand: {r: [0.11, 0.14, -0.41, -0.02], l: [-0.12, 0.14, -0.41, -0.01], head: [0, 0], lean: 0, ...base},
	crossed: {r: [-0.1, -0.41, -1.43, 1.28], l: [0.15, -0.44, -1.46, 1.3], head: [-0.06, 0], lean: -0.04, ...base},
	hands_hips: {r: [0.79, 0.3, -1.6, 1.05], l: [-0.79, 0.3, -1.6, 1.05], head: [-0.08, 0], lean: -0.04, ...base},
	clasp: {r: [0.02, -0.08, -0.89, 0.88], l: [-0.02, -0.08, -0.89, 0.88], head: [0.05, 0], lean: 0, ...base},
	behind_back: {r: [0.23, 0.7, -1.22, 1.12], l: [-0.23, 0.7, -1.22, 1.12], head: [-0.05, 0], lean: -0.03, ...base},
	pockets: {r: [0.34, 0.27, -1.08, 0.66], l: [-0.34, 0.27, -1.08, 0.66], head: [0.05, 0.1], lean: 0, ...base},
	pitch: {r: [0.02, -0.29, -1.32, -0.01], l: [-0.02, -0.29, -1.32, -0.01], head: [0.04, 0], lean: 0.06, ...base},
	point: {r: [0.15, -1.37, -0.46, -0.01], l: [-0.09, 0.19, -0.56, -0.04], head: [0.04, 0], lean: 0.04, ...base},
	present: {r: [0.75, -0.35, -0.61, -0.22], l: [-0.1, 0.18, -0.54, -0.01], head: [0, 0.35], lean: 0, ...base},
	shrug: {r: [0.19, -0.08, -1.37, -0.74], l: [-0.19, -0.08, -1.37, -0.74], head: [0.1, 0.25], lean: 0, ...base},
	wave: {r: [0.86, -0.74, -2.07, -0.58], l: [-0.1, 0.18, -0.54, -0.01], head: [-0.05, 0], lean: 0, ...base},
	arms_up: {r: [2.75, 0.18, -0.01, -0.01], l: [-2.75, 0.17, -0.02, -0.03], head: [-0.25, 0], lean: -0.05, ...base},
	cheer: {r: [0.79, -1.61, -1.84, 0.26], l: [-0.1, 0.16, -0.5, -0.01], head: [-0.2, 0], lean: -0.05, ...base},
	count: {r: [-0.11, -0.33, -1.56, 0.59], l: [0.01, -0.18, -1.69, 0.48], head: [0.2, 0], lean: 0.05, ...base},
	handshake: {r: [-0.15, -0.36, -0.93, 0.07], l: [-0.1, 0.19, -0.57, -0.03], head: [0, 0], lean: 0.05, ...base},
	type: {r: [-0.14, -0.5, -0.66, 0.03], l: [0.14, -0.5, -0.66, 0.03], head: [0.25, 0], lean: 0.12, ...base},
	think: {r: [-0.3, -0.49, -2.28, 0.79], l: [0.13, -0.34, -1.44, 1.3], head: [0.2, 0.15], lean: 0.05, ...base},
	head_in_hands: {r: [-0.45, -0.86, -2.29, 0.39], l: [0.45, -0.86, -2.29, 0.39], head: [0.5, 0], lean: 0.22, ...base},
	phone: {r: [-0.35, -1.4, -2.35, 0.2], l: [-0.1, 0.18, -0.54, -0.01], head: [0.1, -0.25], lean: 0, ...base},
	facepalm: {r: [-0.45, -1.36, -1.77, 0.31], l: [-0.07, 0.22, -0.7, -0.01], head: [0.35, 0], lean: 0.08, ...base},
	shocked: {r: [-0.09, -1.62, -2.3, 0.05], l: [0.1, -1.62, -2.3, 0.05], head: [-0.15, 0], lean: -0.12, ...base},
	laugh: {r: [-0.03, 0.21, -1.43, 0.33], l: [0.03, 0.21, -1.43, 0.33], head: [-0.45, 0], lean: -0.12, ...base},
	clap: {r: [0.27, -0.26, -1.62, 0.39], l: [-0.27, -0.26, -1.62, 0.39], head: [-0.05, 0], lean: 0, ...base},
	lean: {r: [0.08, -0.75, -0.24, 0.01], l: [-0.08, -0.75, -0.24, 0], head: [-0.15, 0], lean: 0.38, ...base},
	read: {r: [0.02, -0.1, -1.69, 0.37], l: [-0.02, -0.1, -1.69, 0.37], head: [0.38, 0], lean: 0.06, ...base},
	sit: {r: [-0, -0.17, -0.81, 0.3], l: [0, -0.17, -0.81, 0.3], head: [0, 0], lean: -0.05, hip: -1.5, knee: 1.5, drop: 0.31},
	sit_slump: {r: [0.03, 0.04, -1.27, 0.34], l: [-0.03, 0.04, -1.27, 0.34], head: [0.5, 0], lean: 0.25, hip: -1.5, knee: 1.5, drop: 0.31},
	walk: {r: [0.1, 0.16, -0.64, -0.02], l: [-0.1, 0.16, -0.64, -0.02], head: [0, 0], lean: 0.05, ...base},
	slump: {r: [0.06, 0.09, -0.58, -0.02], l: [-0.07, 0.09, -0.58, -0.02], head: [0.5, 0], lean: 0.18, ...base},
	nod: {r: [0.11, 0.14, -0.41, -0.02], l: [-0.12, 0.14, -0.41, -0.01], head: [0.05, 0], lean: 0, ...base},
};
// A pose's motion: it swings between its rig and this one (a clap closing, a wave, a fist pump,
// a hand chopping the air) at hz beats a second; 'head' moves only the head (a nod, a slow head shake).
const ALT: Partial<Record<Pose, Rig>> = {
	clap: {r: [0.14, -0.44, -1.5, 0.72], l: [-0.14, -0.44, -1.5, 0.72], head: [-0.05, 0], lean: 0, ...base},
	wave: {r: [0.88, -0.64, -1.72, -0.9], l: [-0.11, 0.15, -0.41, -0.05], head: [-0.05, 0], lean: 0, ...base},
	cheer: {r: [0.76, -0.73, -2.15, -0.17], l: [-0.11, 0.14, -0.38, -0.05], head: [-0.2, 0], lean: -0.05, ...base},
	pitch: {r: [0.06, -0.31, -0.9, 0.01], l: [0.04, -0.36, -1.01, -0.04], head: [0.04, 0], lean: 0.06, ...base},
	point: {r: [0.16, -1.08, -0.81, -0.09], l: [-0.11, 0.16, -0.44, -0.06], head: [0.04, 0], lean: 0.04, ...base},
	count: {r: [-0.19, -0.4, -1.51, 0.42], l: [0.01, -0.18, -1.69, 0.48], head: [0.2, 0], lean: 0.05, ...base},
	shrug: {r: [0.12, 0.03, -1.12, -0.54], l: [-0.12, 0.03, -1.12, -0.54], head: [0.1, 0.25], lean: 0, ...base},
	arms_up: {r: [2.48, 0.2, -0.01, -0.02], l: [-2.48, 0.19, -0.02, -0.02], head: [-0.25, 0], lean: -0.05, ...base},
	present: {r: [0.64, -0.45, -0.91, -0.21], l: [-0.11, 0.15, -0.41, -0.05], head: [0, 0.35], lean: 0, ...base},
};
const HZ: Partial<Record<Pose, number>> = {clap: 2.4, wave: 1.7, cheer: 1.5, pitch: .9, point: .7, count: 1.3, shrug: .5, arms_up: .8, present: .45};
const MOTION: Partial<Record<Pose, {rig?: Rig; hz: number; head?: [number, number]}>> = {
	...Object.fromEntries(Object.entries(ALT).map(([k, r]) => [k, {rig: r, hz: HZ[k as Pose] ?? 1}])),
	nod: {hz: .9, head: [.16, 0]}, facepalm: {hz: .45, head: [0, .22]}, think: {hz: .3, head: [.06, .1]},
	read: {hz: .25, head: [0, .12]}, phone: {hz: .35, head: [.06, .12]},
};
// Poses where a hand rests on something (a hip, the chin, a table, the other arm): the arms hold
// still so the contact doesn't drift; the head and body still breathe.
const HOLD: Pose[] = ['crossed', 'hands_hips', 'clasp', 'behind_back', 'pockets', 'think', 'head_in_hands', 'phone', 'facepalm', 'lean', 'read', 'laugh', 'clap', 'wave', 'cheer', 'count', 'nod'];

const lerp = (a: number, b: number, u: number) => a + (b - a) * u;
const mixRig = (a: Rig, b: Rig, u: number): Rig => ({
	r: [0, 1, 2, 3].map((i) => lerp(a.r[i] ?? 0, b.r[i] ?? 0, u)), l: [0, 1, 2, 3].map((i) => lerp(a.l[i] ?? 0, b.l[i] ?? 0, u)),
	head: [lerp(a.head[0], b.head[0], u), lerp(a.head[1], b.head[1], u)],
	lean: lerp(a.lean, b.lean, u), hip: lerp(a.hip, b.hip, u), knee: lerp(a.knee, b.knee, u), drop: lerp(a.drop, b.drop, u),
});

// a case hangs straight down from the hand, along the leg, whatever the arm does (fixed to the forearm it stuck out in
// the air in front of someone pointing); with someone sitting it lies on their lap
const hang = (j: number[], side: 1 | -1, seated: number): THREE.Quaternion => {
	const q = (x: number, y: number, z: number) => new THREE.Quaternion().setFromEuler(new THREE.Euler(x, y, z));
	return q(j[1], 0, j[0]).multiply(q(0, -side * (j[3] ?? 0), 0)).multiply(q(j[2], 0, 0)).invert().multiply(q(0, Math.PI / 2, 0)).slerp(new THREE.Quaternion(), seated);
};

const Arm: React.FC<{side: 1 | -1; j: number[]; sleeve: THREE.Material; skin: THREE.Material; wave: number; holds?: string; hand?: number; seated?: number}> = ({side, j, sleeve, skin, wave, holds, hand = 0, seated = 0}) => (
	<group position={[0.21 * side, 1.42, 0]} rotation={[j[1], 0, j[0]]}><group rotation={[0, -side * (j[3] ?? 0), 0]}>
		<mesh position={[0, -0.02, 0]} material={sleeve}><sphereGeometry args={[0.056, 16, 12]} /></mesh>
		<mesh position={[0, -0.15, 0]} material={sleeve}><capsuleGeometry args={[0.054, 0.22, 6, 14]} /></mesh>
		<group position={[0, -0.3, 0]} rotation={[j[2], 0, wave]}>
			<mesh material={sleeve}><sphereGeometry args={[0.05, 14, 10]} /></mesh>
			<mesh position={[0, -0.13, 0]} material={sleeve}><capsuleGeometry args={[0.046, 0.2, 6, 14]} /></mesh>
			<mesh position={[0, -0.275, 0]} material={sleeve}><cylinderGeometry args={[0.05, 0.05, 0.03, 14]} /></mesh>
			<group position={[0, -0.285, 0]} rotation={[hand, 0, 0]}>
				<mesh position={[0, -0.035, 0.005]} scale={[.8, 1.15, .55]} material={skin}><sphereGeometry args={[0.052, 14, 10]} /></mesh>
				<mesh position={[0.03, -0.015, 0.02]} rotation={[0, 0, .5]} material={skin}><capsuleGeometry args={[0.014, 0.04, 4, 8]} /></mesh>
			</group>
			{holds === 'briefcase' ? <group position={[0, -.33, 0]} quaternion={hang(j, side, seated)}><group position={[0, .44, 0]}><Held type={holds} /></group></group>
				: holds ? <Held type={holds} /> : null}
		</group>
	</group></group>
);

// Living motion. People don't move in smooth sines: they hold, then move quickly. Each person has
// their own rhythm (phase), so a group never moves in unison.
const hash = (n: number) => { const x = Math.sin(n * 127.1 + 311.7) * 43758.5453; return x - Math.floor(x); };
const smooth = (u: number) => { const c = Math.min(1, Math.max(0, u)); return c * c * (3 - 2 * c); };
// a value that holds, then moves quickly (in `move` s) to a new random one: a glance, a settle
const glance = (t: number, seed: number, every: number, move = .6) => {
	const s = t + seed * 5.3, k = Math.floor(s / every), u = s / every - k;
	const v = (i: number) => hash(i * 7.31 + seed * 13.7) * 2 - 1;
	return v(k - 1) + (v(k) - v(k - 1)) * smooth(u * every / move);
};
// talking hands: a beat every so often (some beats rest), a quick lift and a slower fall,
// sometimes one hand, sometimes both
const stroke = (t: number, seed: number) => {
	const every = .95, s = t + seed * 3.1, k = Math.floor(s / every), tau = (s / every - k) * every;
	const h = hash(k * 3.7 + seed * 9.1);
	if (h < .3) return {s: 0, side: 0};
	const amp = .55 + .45 * hash(k * 5.3 + seed), up = .3, shape = (tau < up ? Math.sin(tau / up * Math.PI / 2) ** 2 : Math.exp(-(((tau - up) * 2.6) ** 1.6))) * smooth((every - tau) / .22);   // an eased lift, a slow settle, all the way down before the next beat
	return {s: amp * shape, side: h < .55 ? 1 : h < .8 ? -1 : 0};   // 1 right, -1 left, 0 both
};
// which hands are free to talk with in a pose
const TALK: Partial<Record<Pose, 'both' | 'r' | 'l'>> = {stand: 'both', pitch: 'both', shrug: 'both', slump: 'both', point: 'l', present: 'l', handshake: 'l', shocked: 'both'};
const STILL: Pose[] = ['walk', 'sit', 'sit_slump', 'type', 'phone', 'head_in_hands', 'laugh', 'lean', 'read', 'facepalm'];
const talks = (p?: Pose) => !!p && !!TALK[p] && !STILL.includes(p) && !HOLD.includes(p);
// from/b: the pose being left and how far through the change (0..1), so nothing switches on or off at once
const withGesture = (rig: Rig, pose: Pose, t: number, g: number, phase: number, from: Pose = pose, b = 1): Rig => {
	const parts: [Pose, number][] = from === pose ? [[pose, 1]] : [[pose, b], [from, 1 - b]];
	for (const [p, w] of parts) {   // each pose's own motion, eased in and out of each beat (and of a change of pose)
		const mo = MOTION[p];
		if (!mo || w <= 0) continue;
		const u = (1 - Math.cos(2 * Math.PI * mo.hz * t + phase)) / 2;
		if (mo.rig) rig = mixRig(rig, mo.rig, (p === 'clap' ? u ** 2.5 : u) * w);
		if (mo.head) rig = {...rig, head: [rig.head[0] + Math.sin(2 * Math.PI * mo.hz * t + phase) * mo.head[0] * w, rig.head[1] + Math.sin(Math.PI * mo.hz * t + phase) * mo.head[1] * w]};
	}
	// glances: the head looks somewhere, holds, looks somewhere else (more often the more animated)
	const look = Math.max(.35, g);
	const head = [rig.head[0] + glance(t, phase + 1, 2.6) * .05 * look + Math.sin(t * .8 + phase) * .015, rig.head[1] + glance(t, phase, 2.1 - g * .6) * .24 * look + Math.sin(t * .43 + phase * 3) * .04];
	const tw = from === pose ? (talks(pose) ? 1 : 0) : (talks(pose) ? b : 0) + (talks(from) ? 1 - b : 0);
	if (!g || tw <= 0) return {...rig, head};
	const talk = TALK[talks(pose) ? pose : from]!;
	const st = stroke(t, phase), a = st.s * g * tw;
	const ready = g * (from === pose ? (pose === 'stand' ? 1 : 0) : (pose === 'stand' ? b : 0) + (from === 'stand' ? 1 - b : 0));   // a speaker's hands rest a little forward
	const arm = (j: number[], side: 1 | -1) => {
		const free = talk === 'both' || (talk === 'r') === (side === 1);
		const on = free && (talk !== 'both' || st.side === 0 || st.side === side);
		const k = on ? a : free ? a * .3 : 0;   // the other hand follows a little
		return [j[0] + side * (.3 * k + .05 * ready), j[1] - .45 * k - .14 * ready, j[2] - 1.0 * k - .42 * ready, (j[3] ?? 0) - .6 * k + .2 * ready];   // up, out and open, palms up
	};
	return {...rig, r: arm(rig.r, 1), l: arm(rig.l, -1), head: [head[0] + a * .09, head[1]], lean: rig.lean + a * .03};
};

// A pose change overshoots a little and settles, like a person (u: 0..1 through the change)
const settle = (u: number) => { const c = Math.min(1, Math.max(0, u)) - 1; return 1 + 2.1 * c ** 3 + 1.1 * c ** 2; };

// Hair: a cap that hugs the skull (no scalp showing through the top), tilted back so the forehead
// shows, with each style built on it. "bald" is a fringe round the back and sides.
const CAP = (r: number, cover: number) => <sphereGeometry args={[r, 30, 16, 0, Math.PI * 2, 0, cover]} />;
const CURLS = Array.from({length: 16}, (_, k) => { const a = k * 2.399, h = .12 + .78 * ((k * .618) % 1); return [Math.cos(a) * Math.sin(h * 1.45), Math.cos(h * 1.45), Math.sin(a) * Math.sin(h * 1.45)]; });
const Hair: React.FC<{style?: string; mat: THREE.Material}> = ({style = 'short', mat}) => {
	const head = {position: [0, 0.07, 0] as [number, number, number], scale: [1, 1.15, 1] as [number, number, number]};
	if (style === 'bald')
		return <group {...head}><group rotation={[0, -0.9 * Math.PI, 0]}>
			<mesh position={[0, -0.005, 0]} rotation={[Math.PI / 2, 0, 0]} scale={[1, 1, 1.6]} material={mat}><torusGeometry args={[0.127, 0.022, 8, 28, Math.PI * 1.2]} /></mesh>
		</group></group>;
	const cover = style === 'long' ? 1.62 : style === 'curly' ? 1.5 : 1.42;
	return (
		<group {...head}>
			<group rotation={[-0.24, 0, 0]}>
				{/* a little fuller on top than at the edges, so it reads as hair, not paint */}
				<mesh position={[0, style === 'curly' ? 0 : -0.004, 0]} scale={style === 'curly' ? [1.08, 1.1, 1.08] : [1.03, 1.1, 1.05]} material={mat}>{CAP(style === 'curly' ? 0.142 : 0.137, cover)}</mesh>
				{style === 'curly' ? CURLS.map((c, k) => <mesh key={k} position={[c[0] * .15, c[1] * .155, c[2] * .15]} material={mat}><icosahedronGeometry args={[0.042, 1]} /></mesh>) : null}
			</group>
			{/* a side part: a second layer swept over from one side, its edge running across the forehead */}
			{style === 'side' ? <group rotation={[-0.1, 0, -0.42]}><mesh scale={[1.05, 1.08, 1.07]} material={mat}>{CAP(0.138, 1.12)}</mesh></group> : null}
			{style === 'long' ? <>
				<mesh position={[0, -0.075, -0.075]} scale={[1.05, 1.55, .55]} material={mat}><sphereGeometry args={[0.13, 20, 14]} /></mesh>
				{[-1, 1].map((s) => <mesh key={s} position={[0.118 * s, -0.04, 0.0]} rotation={[0.1, 0, s * 0.06]} scale={[.42, 1, .75]} material={mat}><capsuleGeometry args={[0.05, 0.13, 6, 12]} /></mesh>)}
			</> : null}
			{style === 'bun' ? <mesh position={[0, 0.1, -0.14]} material={mat}><icosahedronGeometry args={[0.062, 2]} /></mesh> : null}
		</group>
	);
};

// the right hand of someone pulling a case, in their own frame (facing +z): the arm (shoulder at x .21, y 1.42;
// about .6 m to the hand) swung back by PULL_BACK
export const PULL_BACK = .5;
export const PULL_HAND: [number, number, number] = [.21, 1.42 - .6 * Math.cos(PULL_BACK), -.6 * Math.sin(PULL_BACK)];
export const LowPerson: React.FC<{look: Look; pose: Pose; from?: Pose; blend?: number; t: number; pos: [number, number, number]; rotY: number; laughing?: boolean; gesture?: number; phase?: number; holds?: string; left?: boolean; since?: number; pull?: boolean}> = ({look, pose, from, blend = 1, t, pos, rotY, laughing, gesture = .6, phase = 0, holds, left, since, pull}) => {
	const m = useMemo(() => ({
		skin: flat(look.skin, .6), shirt: flat(look.shirt), pants: flat(look.pants, .85), hair: flat(look.hair, .9),
		jacket: flat(look.jacket ?? look.shirt), tie: flat(look.tie ?? '#000', .5), shoe: flat('#1c1c22', .45), lens: flat('#111', .3),
		sole: flat('#0d0d10'), frame: flat('#15151a', .35),
	}), [look]);
	const walking = pose === 'walk', seated = pose === 'sit' || pose === 'sit_slump';
	// The whole body at time t - d. Each joint is read from a slightly different moment, so a move
	// ripples through the body instead of every joint starting and stopping together: the head
	// leads (people look first), the shoulders follow, the elbows a beat later, the hands trail.
	const DUR = .6;
	const bAt = (d: number) => since === undefined ? blend : Math.min(1, Math.max(0, (since - d) / DUR));
	// how much of a walk is in the body: it builds over the first steps and dies away on arrival
	const walkAt = (d: number) => since === undefined ? (walking ? 1 : 0) : walking ? smooth((since - d) / .3) : from === 'walk' ? 1 - smooth((since - d) / .35) : 0;
	const rigAt = (d: number): Rig => {
		const tt = t - d, b = bAt(d), w = walkAt(d);
		let r = withGesture(mixRig(RIGS[from ?? pose] ?? RIGS.stand, RIGS[pose] ?? RIGS.stand, from && from !== pose ? settle(b) : 1), pose, tt, gesture, phase, from ?? pose, b);
		if (w > 0) {   // arms swing against the legs, elbows a little bent
			const sw = Math.sin(tt * 7) * w, bend = .16 * w;
			r = {...r, r: [r.r[0], r.r[1] - .4 * sw, r.r[2] - bend - .14 * Math.max(0, sw), r.r[3]], l: [r.l[0], r.l[1] + .4 * sw, r.l[2] - bend - .14 * Math.max(0, -sw), r.l[3]]};
		}
		// pulling a wheeled case: the right arm held back and straight, the hand on the case's handle (PULL_HAND)
		if (pull) r = {...r, r: [0, PULL_BACK, 0, 0]};
		return r;
	};
	// in a pose where a hand touches something (a hip, the chin, the other hand) the joints move
	// together once it has settled, so the contact holds (a clap's hands meet)
	const lag = HOLD.includes(pose) ? 1 - smooth(((since ?? 99) - DUR) / .4) : 1;
	const SH = rigAt(0), TW = rigAt(.05 * lag), EL = rigAt(.1 * lag), EL2 = rigAt(.1 * lag + .1), HD = rigAt(-.07 * lag), LN = rigAt(.05 * lag);
	// a hand trails its forearm (it lags the elbow's movement), and rests a little curled
	const flop = (k: 'r' | 'l') => holds && (k === 'l') === !!left ? 0 : -.18 + Math.max(-.7, Math.min(.7, (EL[k][2] - EL2[k][2]) * -1.5));
	const rig: Rig = {...SH, r: [SH.r[0], SH.r[1], EL.r[2], TW.r[3] ?? 0], l: [SH.l[0], SH.l[1], EL.l[2], TW.l[3] ?? 0], head: HD.head, lean: LN.lean};
	const walkW = walkAt(0), walkPh = t * 7, step = Math.sin(walkPh) * walkW;
	// standing: the weight moves from one leg to the other now and then; the hips swing over the
	// standing leg, the other knee relaxes, the shoulders tilt the other way; the body drifts
	const shift = seated ? 0 : (1 - walkW) * glance(t, phase + 3, 3.4, 1.1) * (.6 + .4 * gesture) + Math.sin(t * .37 + phase) * .15;
	const twist = step * .1 + (1 - walkW) * glance(t - .1, phase + 7, 2.9, .9) * .07 * gesture + Math.sin(t * .29 + phase * 2) * .025;
	const bob = walkW * (.012 - Math.abs(Math.sin(walkPh)) * .024);   // lowest with the legs apart, highest passing
	const b0 = bAt(0), sway = (from && from !== pose ? (STILL.includes(pose) ? 0 : b0) + (STILL.includes(from) ? 0 : 1 - b0) : STILL.includes(pose) ? 0 : 1);
	const breathe = Math.sin(t * 2.2 + phase) * 0.008;
	const satFrom = (from ?? pose) === 'sit' || (from ?? pose) === 'sit_slump', sitting = (seated ? b0 : 0) + (satFrom ? 1 - b0 : 0);
	const shake = laughing ? Math.abs(Math.sin(t * 13)) * 0.05 : 0;
	const wave = 0;   // (the wave is in MOTION now)
	const sleeve = look.jacket ? m.jacket : m.shirt;
	return (
		<group position={pos} rotation={[0, rotY + sway * Math.sin(t * .5 + phase) * .08 * gesture, 0]} scale={look.height ?? 1}>
			<group position={[0, -rig.drop, 0]}>
				{/* legs (a skirt is a cone over the upper legs) */}
				{([1, -1] as const).map((s) => {
					const loose = Math.max(0, -shift * s);   // this leg carries less weight: its knee bends
					const lp = walkPh + (s === 1 ? 0 : Math.PI);
					const swingKnee = walkW * (.06 + .8 * Math.max(0, -Math.cos(lp - .25)) ** 1.4);   // the swinging leg bends at the knee
					return (
					<group key={s} position={[0.09 * s + shift * .03, 0.86 - loose * .012, 0]} rotation={[walkW * .42 * Math.sin(lp) + rig.hip - loose * .1, 0, shift * .045]}>
						<mesh position={[0, -0.22, 0]} material={m.pants}><capsuleGeometry args={[0.068, 0.34, 6, 14]} /></mesh>
						<group position={[0, -0.44, 0]} rotation={[swingKnee + rig.knee + loose * .2, 0, 0]}>
							<mesh material={look.skirt ? m.skin : m.pants}><sphereGeometry args={[0.058, 14, 10]} /></mesh>
							<mesh position={[0, -0.19, 0]} material={look.skirt ? m.skin : m.pants}><capsuleGeometry args={[0.056, 0.3, 6, 14]} /></mesh>
							<mesh position={[0, -0.395, 0.045]} material={m.shoe} geometry={rounded([0.105, 0.075, 0.24])} />
							<mesh position={[0, -0.43, 0.045]} material={m.sole} geometry={rounded([0.11, 0.02, 0.25])} />
						</group>
					</group>);
				})}
				{look.skirt ? <mesh position={[0, 0.72, 0]} material={m.pants}><cylinderGeometry args={[0.17, 0.27, 0.38, 20]} /></mesh> : null}
				{/* everything above the hips leans and breathes */}
				<group position={[shift * .03 + walkW * Math.cos(walkPh) * .012, 0.86 + breathe + shake + bob - Math.abs(shift) * .008, 0]} rotation={[rig.lean, twist, -shift * .035]}>
					<group position={[0, -0.86, 0]}>
						<mesh position={[0, 0.95, 0]} scale={[1, 1, .72]} material={m.pants}><capsuleGeometry args={[0.15, 0.06, 6, 20]} /></mesh>
						<mesh position={[0, 0.985, 0]} scale={[1, 1, .72]} material={m.shoe}><cylinderGeometry args={[0.158, 0.158, 0.035, 20]} /></mesh>
						<mesh position={[0, 1.22, 0]} scale={[1, 1, .7]} material={look.jacket ? m.jacket : m.shirt}><cylinderGeometry args={[0.2, 0.155, 0.46, 22]} /></mesh>
						<mesh position={[0, 1.415, 0]} scale={[1.62, .5, .78]} material={look.jacket ? m.jacket : m.shirt}><sphereGeometry args={[0.15, 20, 12]} /></mesh>
						{look.jacket ? <mesh position={[0, 1.36, 0.1]} rotation={[-.2, 0, 0]} material={m.shirt}><coneGeometry args={[0.07, 0.18, 3]} /></mesh> : null}
						{/* buttons down an open shirt; a jacket's lapels, buttons and breast pocket */}
						{!look.jacket && !look.tie ? [1.08, 1.17, 1.26, 1.35].map((y) => <mesh key={y} position={[0, y, 0.098 + (y - 1.0) * .1]} material={m.lens}><sphereGeometry args={[0.009, 6, 4]} /></mesh>) : null}
						{look.jacket ? <>
							{[-1, 1].map((s) => <mesh key={`lp${s}`} position={[s * 0.06, 1.3, 0.128]} rotation={[-.18, 0, s * .38]} material={m.jacket}><primitive object={rounded([0.05, 0.22, 0.015])} attach="geometry" /></mesh>)}
							{[1.07, 1.15].map((y) => <mesh key={y} position={[0.02, y, 0.118]} material={m.lens}><sphereGeometry args={[0.011, 6, 4]} /></mesh>)}
							<mesh position={[-0.11, 1.3, 0.125]} rotation={[-.16, 0, 0]} material={m.shirt}><primitive object={rounded([0.06, 0.012, 0.01])} attach="geometry" /></mesh>
						</> : null}
						{look.tie ? <mesh position={[0, 1.25, 0.17]} rotation={[-0.15, 0, 0]} material={m.tie}><primitive object={rounded([0.05, 0.32, 0.02])} attach="geometry" /></mesh> : null}
						<Arm side={1} j={rig.r} sleeve={sleeve} skin={m.skin} wave={wave} holds={left ? undefined : holds} hand={flop('r')} seated={sitting} />
						<Arm side={-1} j={rig.l} sleeve={sleeve} skin={m.skin} wave={0} holds={left ? holds : undefined} hand={flop('l')} seated={sitting} />
						<mesh position={[0, 1.5, 0]} material={m.skin}><cylinderGeometry args={[0.05, 0.058, 0.1, 14]} /></mesh>
						<group position={[0, 1.6, 0]} rotation={[rig.head[0] * (laughing ? 1 + Math.sin(t * 13) * 0.3 : 1), rig.head[1] - twist * .6, shift * .02]}>
							<mesh position={[0, 0.07, 0]} scale={[1, 1.15, 1]} material={m.skin}><sphereGeometry args={[0.13, 24, 18]} /></mesh>
							{[-1, 1].map((s) => <mesh key={`e${s}`} position={[0.128 * s, 0.06, 0]} scale={[.5, 1, .8]} material={m.skin}><sphereGeometry args={[0.03, 10, 8]} /></mesh>)}
							{/* a small nose: faceless, but you can tell which way someone faces */}
							<mesh position={[0, 0.06, 0.135]} rotation={[Math.PI / 2, 0, 0]} material={m.skin}><coneGeometry args={[0.026, 0.06, 10]} /></mesh>
							<Hair style={look.hairStyle} mat={m.hair} />
							{look.beard ? <mesh position={[0, 0.0, 0.04]} scale={[1, .7, .9]} material={m.hair}><icosahedronGeometry args={[0.11, 2]} /></mesh> : null}
							{look.glasses ? (
								<group position={[0, 0.08, 0.125]}>
									{[-1, 1].map((s) => <mesh key={s} position={[0.05 * s, 0, 0]} rotation={[Math.PI / 2, 0, 0]} material={m.frame}><torusGeometry args={[0.028, 0.006, 6, 18]} /></mesh>)}
									<mesh material={m.frame} geometry={rounded([0.03, 0.006, 0.006])} />
								</group>
							) : null}
							{pose === 'phone' && holds !== 'phone' ? <mesh position={[0.15, 0.05, 0.02]} material={m.lens}><primitive object={rounded([0.03, 0.16, 0.08])} attach="geometry" /></mesh> : null}
						</group>
					</group>
				</group>
			</group>
		</group>
	);
};
