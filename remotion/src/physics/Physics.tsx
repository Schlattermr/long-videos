import React from 'react';
import {continueRender, delayRender} from 'remotion';
import {Physics, RigidBody, CuboidCollider, useRapier} from '@react-three/rapier';
import {useThree} from '@react-three/fiber';
import type {RapierRigidBody} from '@react-three/rapier';

// Real physics for the 3D scenes: coins, cash bundles and crates that fall, bounce and settle (a pile of money
// hitting the floor, a stack of crates toppling), by Rapier through @react-three/rapier.
//
// Remotion draws frames out of order and on several browser tabs at once, so a frame's picture must depend only on
// the frame number. The world is therefore stepped here by hand, at a fixed 1/60 s, up to the frame asked for
// (never by the clock), and everything that varies (where each piece starts and how it is turned) comes from a
// seed. A tab that starts at frame 300 simulates 300 frames first (a few hundred ms for ~100 pieces); the frames
// after it cost one step each. Scrubbing backwards in the Studio rebuilds the world.
export const FPS = 30;
let held: number | null = null;   // the delayRender() handle while Rapier loads
let wasmLoaded = false;
const SUB = 2;   // physics steps per video frame

const rng = (seed: number) => () => {   // mulberry32: the same numbers for the same seed, everywhere
	seed |= 0; seed = (seed + 0x6d2b79f5) | 0;
	let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
	t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
	return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
};

// Steps the world up to `frame`, letting each piece go (fixed -> dynamic) on its own frame.
const Stepper: React.FC<{frame: number; bodies: React.MutableRefObject<(RapierRigidBody | null)[]>; release: number[]}> = ({frame, bodies, release}) => {
	const {step, world} = useRapier();
	const advance = useThree((t) => t.advance);
	const done = React.useRef(0);
	const let_go = React.useRef(0);   // pieces released so far (they go in order)
	const [tries, again] = React.useState(0);
	// a passive effect: the pieces create their bodies in effects of their own, which run before this one (it comes
	// last); stepping before they exist would spend the frames on an empty world
	React.useEffect(() => {
		if (bodies.current.length < release.length || bodies.current.some((b) => !b || b.numColliders() === 0)) { again((n) => n + 1); return; }
		// <Physics> sets gravity in an effect of its own, which runs after this child's on the first mount
		world.gravity = {x: 0, y: -9.81, z: 0};
		while (done.current < frame) {
			while (let_go.current < release.length && release[let_go.current] <= done.current) {
				bodies.current[let_go.current]?.setBodyType(0, true);   // 0 = dynamic
				let_go.current++;
			}
			for (let k = 0; k < SUB; k++) step(1 / (FPS * SUB));
			done.current++;
		}
		advance(performance.now() / 1000, true);   // the canvas draws only when asked (frameloop 'never'): show the moved pieces
		wasmLoaded = true;
		if (held !== null) { continueRender(held); held = null; }
	}, [frame, step, tries, advance]);   // eslint-disable-line react-hooks/exhaustive-deps
	return null;
};

export type PileKind = 'coins' | 'cash' | 'crates';
const SHAPES: Record<PileKind, {size: [number, number, number]; colour: string; metal: number; rough: number}> = {
	coins: {size: [.13, .018, .13], colour: '#e0b43a', metal: .25, rough: .4},
	cash: {size: [.3, .06, .14], colour: '#6f9a6a', metal: 0, rough: .8},
	crates: {size: [.4, .4, .4], colour: '#a9794a', metal: 0, rough: .85},
};

// A pile of `count` pieces dropped one after another from `at` seconds (a piece every `gap` seconds), over
// a floor at y = 0 that spans `width` metres. Pieces are low-poly boxes (coins are flat ones), flat shaded.
export const Pile: React.FC<{
	frame: number; kind?: PileKind; count?: number; seed?: number; at?: number; gap?: number; width?: number;
	centre?: [number, number]; height?: number; colour?: string;
}> = ({frame, kind = 'coins', count = 60, seed = 1, at = 0.3, gap = 0.05, width = 4, centre = [0, 0], height = 4, colour}) => {
	// scrubbing back: start the world again (a new key), because physics can't run in reverse
	const last = React.useRef(frame);
	const generation = React.useRef(0);
	if (frame < last.current) generation.current++;
	last.current = frame;
	const spec = SHAPES[kind];
	// Rapier's WebAssembly loads asynchronously (<Physics> suspends): the frame is held back until the world has
	// stepped to it. The hold lives at module level because React throws away a suspended tree's refs and state.
	if (!wasmLoaded && held === null) held = delayRender('Rapier physics');
	const bodies = React.useRef<(RapierRigidBody | null)[]>([]);
	const rel = Math.round(frame - at * FPS);   // frames since the first drop
	const release = React.useMemo(() => Array.from({length: count}, (_, i) => Math.round(i * gap * FPS)), [count, gap]);
	const pieces = React.useMemo(() => {
		const r = rng(seed);
		return Array.from({length: count}, (_, i) => ({
			// all held at the drop height; piece i is let go (and shown) `i * gap` s after `at`
			pos: [centre[0] + (r() - .5) * .5, height + r() * .1, centre[1] + (r() - .5) * .5] as [number, number, number],
			rot: [r() * 3, r() * 3, r() * 3] as [number, number, number],
		}));
	}, [count, seed, gap, centre[0], centre[1], height]);
	return (
		<Physics key={generation.current} paused gravity={[0, -9.81, 0]} timeStep={1 / (FPS * SUB)}>
			<RigidBody type="fixed" colliders={false}>
				<CuboidCollider args={[width / 2, .5, width / 2]} position={[centre[0], -.5, centre[1]]} />
			</RigidBody>
			{pieces.map((p, i) => (
				<RigidBody key={i} ref={(b) => { bodies.current[i] = b; }} type="fixed" position={p.pos} rotation={p.rot} restitution={kind === 'coins' ? .45 : .15} friction={.8}
					colliders={false} linearDamping={.05} angularDamping={.2}>
					<CuboidCollider args={[spec.size[0] / 2, spec.size[1] / 2, spec.size[2] / 2]} />
					<mesh castShadow receiveShadow visible={rel >= release[i]}>
						<boxGeometry args={spec.size} />
						<meshStandardMaterial color={colour ?? spec.colour} metalness={spec.metal} roughness={spec.rough} flatShading />
					</mesh>
				</RigidBody>
			))}
			<Stepper frame={Math.max(0, rel)} bodies={bodies} release={release} />
		</Physics>
	);
};
