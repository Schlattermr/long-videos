import React, {useMemo} from 'react';
import * as THREE from 'three';
import {Held} from './Variety';
import {finish, rounded} from './Finish';

// A low-poly person: faceted, flat-shaded, no face. Who they are reads from colour,
// silhouette and props (glasses, tie, beard, hair); how they feel reads from the body.

export type Pose =
	| 'stand' | 'walk' | 'point' | 'pitch' | 'crossed' | 'laugh' | 'slump' | 'arms_up' | 'head_in_hands' | 'shrug'
	| 'hands_hips' | 'sit' | 'sit_slump' | 'phone' | 'type' | 'present' | 'wave' | 'think' | 'shocked' | 'handshake';
export const POSES: Pose[] = ['stand', 'walk', 'point', 'pitch', 'crossed', 'laugh', 'slump', 'arms_up', 'head_in_hands', 'shrug',
	'hands_hips', 'sit', 'sit_slump', 'phone', 'type', 'present', 'wave', 'think', 'shocked', 'handshake'];
export type Look = {
	skin: string; shirt: string; pants: string; hair: string; hairStyle: 'short' | 'curly' | 'bald' | 'side' | 'long' | 'bun';
	glasses?: boolean; beard?: boolean; tie?: string; jacket?: string; skirt?: boolean; height?: number;
};

const flat = (color: string, rough = .8) => finish(color, '#000000', rough);

// Joint angles: arms [shoulderZ, shoulderX, elbowX] right then left; head [tilt, turn]; torso lean;
// legs [hipX, kneeX] (sitting bends them); drop lowers the hips (sitting).
type Rig = {r: number[]; l: number[]; head: number[]; lean: number; hip: number; knee: number; drop: number};
const base = {hip: 0, knee: 0, drop: 0};
const RIGS: Record<Pose, Rig> = {
	stand: {r: [0.12, 0, -0.1], l: [-0.12, 0, -0.1], head: [0, 0], lean: 0, ...base},
	walk: {r: [0.1, 0, -0.3], l: [-0.1, 0, -0.3], head: [0, 0], lean: 0.05, ...base},
	point: {r: [0.2, -1.45, -0.1], l: [-0.12, 0, -0.1], head: [0.05, 0], lean: 0.04, ...base},
	pitch: {r: [0.35, -0.9, -0.9], l: [-0.35, -0.9, -0.9], head: [0.05, 0], lean: 0.08, ...base},
	crossed: {r: [0.32, -0.85, -1.55], l: [-0.32, -0.85, -1.55], head: [-0.08, 0], lean: -0.05, ...base},
	laugh: {r: [0.65, -0.55, -1.35], l: [-0.65, -0.55, -1.35], head: [-0.45, 0], lean: -0.12, ...base},
	slump: {r: [0.05, 0.1, 0], l: [-0.05, 0.1, 0], head: [0.5, 0], lean: 0.18, ...base},
	arms_up: {r: [2.6, 0, -0.2], l: [-2.6, 0, -0.2], head: [-0.25, 0], lean: -0.05, ...base},
	head_in_hands: {r: [0.45, -2.2, -1.9], l: [-0.45, -2.2, -1.9], head: [0.5, 0], lean: 0.22, ...base},
	shrug: {r: [0.9, -0.2, -1.4], l: [-0.9, -0.2, -1.4], head: [0.1, 0.25], lean: 0, ...base},
	hands_hips: {r: [0.85, 0.15, -1.3], l: [-0.85, 0.15, -1.3], head: [-0.1, 0], lean: -0.05, ...base},
	sit: {r: [0.15, -0.6, -0.9], l: [-0.15, -0.6, -0.9], head: [0, 0], lean: -0.05, hip: -1.5, knee: 1.5, drop: 0.31},
	sit_slump: {r: [0.08, -0.3, -0.4], l: [-0.08, -0.3, -0.4], head: [0.5, 0], lean: 0.25, hip: -1.5, knee: 1.5, drop: 0.31},
	phone: {r: [0.5, -0.4, -2.5], l: [-0.12, 0, -0.1], head: [0.1, -0.25], lean: 0, ...base},
	type: {r: [0.2, -1.0, -0.6], l: [-0.2, -1.0, -0.6], head: [0.25, 0], lean: 0.12, ...base},
	present: {r: [1.0, -0.5, -0.3], l: [-0.12, 0, -0.1], head: [0, 0.3], lean: 0, ...base},
	wave: {r: [2.2, -0.2, -0.6], l: [-0.12, 0, -0.1], head: [-0.05, 0], lean: 0, ...base},
	think: {r: [0.35, -1.25, -2.1], l: [-0.4, -0.85, -1.5], head: [0.2, 0.15], lean: 0.05, ...base},
	shocked: {r: [1.2, -0.6, -1.4], l: [-1.2, -0.6, -1.4], head: [-0.2, 0], lean: -0.15, ...base},
	handshake: {r: [0.15, -1.2, -0.3], l: [-0.12, 0, -0.1], head: [0, 0], lean: 0.05, ...base},
};

const lerp = (a: number, b: number, u: number) => a + (b - a) * u;
const mixRig = (a: Rig, b: Rig, u: number): Rig => ({
	r: a.r.map((x, i) => lerp(x, b.r[i], u)), l: a.l.map((x, i) => lerp(x, b.l[i], u)),
	head: [lerp(a.head[0], b.head[0], u), lerp(a.head[1], b.head[1], u)],
	lean: lerp(a.lean, b.lean, u), hip: lerp(a.hip, b.hip, u), knee: lerp(a.knee, b.knee, u), drop: lerp(a.drop, b.drop, u),
});

const Arm: React.FC<{side: 1 | -1; j: number[]; sleeve: THREE.Material; skin: THREE.Material; wave: number; holds?: string}> = ({side, j, sleeve, skin, wave, holds}) => (
	<group position={[0.21 * side, 1.42, 0]} rotation={[j[1], 0, j[0]]}>
		<mesh position={[0, -0.02, 0]} material={sleeve}><sphereGeometry args={[0.056, 16, 12]} /></mesh>
		<mesh position={[0, -0.15, 0]} material={sleeve}><capsuleGeometry args={[0.054, 0.22, 6, 14]} /></mesh>
		<group position={[0, -0.3, 0]} rotation={[j[2], 0, wave]}>
			<mesh position={[0, -0.13, 0]} material={sleeve}><capsuleGeometry args={[0.046, 0.2, 6, 14]} /></mesh>
			<mesh position={[0, -0.275, 0]} material={sleeve}><cylinderGeometry args={[0.05, 0.05, 0.03, 14]} /></mesh>
			<mesh position={[0, -0.32, 0.005]} scale={[.8, 1.15, .55]} material={skin}><sphereGeometry args={[0.052, 14, 10]} /></mesh>
			<mesh position={[0.03, -0.3, 0.02]} rotation={[0, 0, .5]} material={skin}><capsuleGeometry args={[0.014, 0.04, 4, 8]} /></mesh>
			{holds ? <Held type={holds} /> : null}
		</group>
	</group>
);

// While someone holds a pose they keep moving a little, like a person talking or listening:
// arms sway, the head nods, weight shifts. gesture = 0 (still) .. 1 (animated); each person
// has their own rhythm (phase) so a group never moves in unison.
const STILL: Pose[] = ['walk', 'sit', 'sit_slump', 'type', 'phone', 'head_in_hands', 'laugh'];
const withGesture = (rig: Rig, pose: Pose, t: number, g: number, phase: number): Rig => {
	if (!g || STILL.includes(pose)) return {...rig, head: [rig.head[0] + Math.sin(t * 1.3 + phase) * .04 * g, rig.head[1] + Math.sin(t * .7 + phase) * .12 * g]};
	const s1 = Math.sin(t * 2.1 + phase), s2 = Math.sin(t * 1.6 + phase * 1.7), s3 = Math.sin(t * 3.3 + phase * .5);
	const arm = (j: number[], k: number) => [j[0] + (k ? s1 : s2) * .1 * g, j[1] + (k ? s2 : s3) * .16 * g, j[2] + (k ? s3 : s1) * .22 * g];
	return {...rig, r: arm(rig.r, 1), l: arm(rig.l, 0), head: [rig.head[0] + s3 * .05 * g, rig.head[1] + s2 * .14 * g], lean: rig.lean + s1 * .025 * g};
};

export const LowPerson: React.FC<{look: Look; pose: Pose; from?: Pose; blend?: number; t: number; pos: [number, number, number]; rotY: number; laughing?: boolean; gesture?: number; phase?: number; holds?: string}> = ({look, pose, from, blend = 1, t, pos, rotY, laughing, gesture = .6, phase = 0, holds}) => {
	const m = useMemo(() => ({
		skin: flat(look.skin, .6), shirt: flat(look.shirt), pants: flat(look.pants, .85), hair: flat(look.hair, .9),
		jacket: flat(look.jacket ?? look.shirt), tie: flat(look.tie ?? '#000', .5), shoe: flat('#1c1c22', .45), lens: flat('#111', .3),
		sole: flat('#0d0d10'), frame: flat('#15151a', .35),
	}), [look]);
	const rig = withGesture(mixRig(RIGS[from ?? pose] ?? RIGS.stand, RIGS[pose] ?? RIGS.stand, blend), pose, t, gesture, phase);
	const walking = pose === 'walk';
	const step = walking ? Math.sin(t * 7) : 0;
	const breathe = Math.sin(t * 2.2) * 0.01;
	const shake = laughing ? Math.abs(Math.sin(t * 13)) * 0.05 : 0;
	const wave = pose === 'wave' ? Math.sin(t * 9) * 0.5 * blend : 0;
	const sleeve = look.jacket ? m.jacket : m.shirt;
	const hairScale: Record<string, [number, number, number]> = {curly: [1.2, .9, 1.2], side: [1.08, .55, 1.1], short: [1.04, .6, 1.06], long: [1.1, .8, 1.12], bun: [1.04, .6, 1.06]};
	return (
		<group position={pos} rotation={[0, rotY + (STILL.includes(pose) ? 0 : Math.sin(t * .5 + phase) * .08 * gesture), 0]} scale={look.height ?? 1}>
			<group position={[0, -rig.drop, 0]}>
				{/* legs (a skirt is a cone over the upper legs) */}
				{([1, -1] as const).map((s) => (
					<group key={s} position={[0.09 * s, 0.86, 0]} rotation={[step * 0.45 * s + rig.hip, 0, 0]}>
						<mesh position={[0, -0.22, 0]} material={m.pants}><capsuleGeometry args={[0.068, 0.34, 6, 14]} /></mesh>
						<group position={[0, -0.44, 0]} rotation={[Math.max(0, -step * s) * 0.6 + rig.knee, 0, 0]}>
							<mesh position={[0, -0.19, 0]} material={look.skirt ? m.skin : m.pants}><capsuleGeometry args={[0.056, 0.3, 6, 14]} /></mesh>
							<mesh position={[0, -0.395, 0.045]} material={m.shoe} geometry={rounded([0.105, 0.075, 0.24])} />
							<mesh position={[0, -0.43, 0.045]} material={m.sole} geometry={rounded([0.11, 0.02, 0.25])} />
						</group>
					</group>
				))}
				{look.skirt ? <mesh position={[0, 0.72, 0]} material={m.pants}><cylinderGeometry args={[0.17, 0.27, 0.38, 20]} /></mesh> : null}
				{/* everything above the hips leans and breathes */}
				<group position={[0, 0.86 + breathe + shake + Math.abs(step) * 0.02, 0]} rotation={[rig.lean, 0, 0]}>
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
						<Arm side={1} j={rig.r} sleeve={sleeve} skin={m.skin} wave={wave} holds={holds} />
						<Arm side={-1} j={rig.l} sleeve={sleeve} skin={m.skin} wave={0} />
						<mesh position={[0, 1.5, 0]} material={m.skin}><cylinderGeometry args={[0.05, 0.058, 0.1, 14]} /></mesh>
						<group position={[0, 1.6, 0]} rotation={[rig.head[0] * (laughing ? 1 + Math.sin(t * 13) * 0.3 : 1), rig.head[1], 0]}>
							<mesh position={[0, 0.07, 0]} scale={[1, 1.15, 1]} material={m.skin}><sphereGeometry args={[0.13, 24, 18]} /></mesh>
							{[-1, 1].map((s) => <mesh key={`e${s}`} position={[0.128 * s, 0.06, 0]} scale={[.5, 1, .8]} material={m.skin}><sphereGeometry args={[0.03, 10, 8]} /></mesh>)}
							{/* a small nose: faceless, but you can tell which way someone faces */}
							<mesh position={[0, 0.06, 0.135]} rotation={[Math.PI / 2, 0, 0]} material={m.skin}><coneGeometry args={[0.026, 0.06, 10]} /></mesh>
							{look.hairStyle === 'bald' ? null : (
								<mesh position={[0, look.hairStyle === 'curly' ? 0.15 : 0.13, -0.02]} scale={hairScale[look.hairStyle] ?? hairScale.short} material={m.hair}>
									<icosahedronGeometry args={[0.13, look.hairStyle === 'curly' ? 2 : 3]} />
								</mesh>
							)}
							{look.hairStyle === 'long' ? <mesh position={[0, -0.04, -0.07]} scale={[1.05, 1.3, .6]} material={m.hair}><icosahedronGeometry args={[0.13, 3]} /></mesh> : null}
							{look.hairStyle === 'bun' ? <mesh position={[0, 0.2, -0.1]} material={m.hair}><icosahedronGeometry args={[0.07, 2]} /></mesh> : null}
							{look.beard ? <mesh position={[0, 0.0, 0.04]} scale={[1, .7, .9]} material={m.hair}><icosahedronGeometry args={[0.11, 2]} /></mesh> : null}
							{look.glasses ? (
								<group position={[0, 0.08, 0.125]}>
									{[-1, 1].map((s) => <mesh key={s} position={[0.05 * s, 0, 0]} rotation={[Math.PI / 2, 0, 0]} material={m.frame}><torusGeometry args={[0.028, 0.006, 6, 18]} /></mesh>)}
									<mesh material={m.frame} geometry={rounded([0.03, 0.006, 0.006])} />
								</group>
							) : null}
							{pose === 'phone' ? <mesh position={[0.15, 0.05, 0.02]} material={m.lens}><primitive object={rounded([0.03, 0.16, 0.08])} attach="geometry" /></mesh> : null}
						</group>
					</group>
				</group>
			</group>
		</group>
	);
};
