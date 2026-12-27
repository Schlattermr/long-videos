import React from 'react';
import * as THREE from 'three';
import {AbsoluteFill, continueRender, delayRender, staticFile, useCurrentFrame, useVideoConfig} from 'remotion';
import {ThreeCanvas} from '@remotion/three';
import {useThree} from '@react-three/fiber';
import {LowPerson, Look, Pose} from './lowpoly/Person';
import {Cam, Chair, SETS, SetDef, SetOpts, V3, groundAt} from './lowpoly/Sets';
import {Extras} from './lowpoly/Extras';
import {Prop, PropSpec, PROP_FRAME} from './lowpoly/Variety';
import {Dof} from './lowpoly/Dof';
import {Plan, V2, along, clearAt, heading, length as pathLength, nearestTop, route, surfaceAt} from './lowpoly/Floor';
import FLOOR from './lowpoly/floorplan.json';
import {Checklist, Hand, PaperCard, Stamp, Sticky, measure, stampLines, stampSize, wrap} from './Paper';

// One scene segment of an episode: consecutive low-poly shots, written by longform/segments.py.
// All times are seconds from the start of the segment; Python has already turned "on this
// word" into times.

export type ActorSpec = {
	id: string; mark?: string; pos?: [number, number]; face?: string | number;
	poses?: [number, Pose][]; walk?: {to: string; start: number; end: number; path?: V2[]; halt?: boolean}; laugh?: [number, number]; holds?: string;
};
export type PaperSpec = {
	type: 'label' | 'tag' | 'stamp' | 'sticky' | 'checklist' | 'counter' | 'title'; at: number; until?: number; kicker?: string;
	place?: 'top' | 'top_left' | 'top_right' | 'bottom' | 'bottom_left' | 'bottom_right' | 'left' | 'right' | 'center';
	text?: string; sub?: string; by?: string; value?: number; from?: number; prefix?: string; suffix?: string; decimals?: number;
	items?: {text: string; at: number; mark?: 'tick' | 'cross'}[]; rot?: number;
};
export type ShotSpec = {
	start: number; end: number; set: string; opts?: SetOpts;
	// the whole beat this shot is cut from: what happens in it (walks, keyframed lights, who the extras keep clear
	// of) runs over all of it, the same in each of its angles
	beat?: [number, number];
	// detail: a close look at shot.props[prop]; establish: the opening look at a place
	camera?: {preset?: string; subject?: string; other?: string; move?: string; prop?: number};
	actors?: ActorSpec[]; paper?: PaperSpec[];
	props?: (Omit<PropSpec, 'pos'> & {pos?: [number, number]; at?: string; dx?: number; dz?: number})[];
	whip_in?: boolean;  // the script's editing note: a whip pan into this shot
	cut_in?: boolean;   // a plain cut into this shot even from another set (an establishing shot cutting inside)
};
// enter / exit: a whip-pan into the segment's first frame / out of its last (cuts between places).
// look: the episode's colour grade (a CSS filter on the picture) and a light tint in the 3D.
export type LookSpec = {grade?: string; tint?: string; tintK?: number; vignette?: string};
export type SegmentProps = {cast: Record<string, Look>; shots: ShotSpec[]; paper?: PaperSpec[]; duration: number; enter?: boolean; exit?: boolean; look?: LookSpec; shadows?: boolean; dof?: boolean};

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
// every set's floor plan: where its furniture stands (made by floorplan.mjs from the sets themselves)
const PLANS = (FLOOR as unknown as {sets: Record<string, Plan>}).sets;
const ease = (x: number) => { x = clamp(x); return x < .5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
const lerp = (a: number, b: number, u: number) => a + (b - a) * u;
const lerp3 = (a: V3, b: V3, u: number): V3 => [lerp(a[0], b[0], u), lerp(a[1], b[1], u), lerp(a[2], b[2], u)];
const add = (a: V3, b: V3): V3 => [a[0] + b[0], a[1] + b[1], a[2] + b[2]];

// Anything between the camera and the people it is filming (a plant, a wall, a monitor, someone
// in the foreground) is hidden, and anything the camera would be inside of: the shot always shows
// its subjects. People are hidden whole; the subjects themselves (and the shoulder of an
// over-the-shoulder shot) never are.
const ownerOf = (o: THREE.Object3D): string => {
	if (o.userData.owner !== undefined) return o.userData.owner;
	let p: THREE.Object3D | null = o, prev = o, owner = '';
	// (each of the extras is their own person: one passer-by at the lens used to hide every extra in the place)
	while (p) { if (p.userData.person) { owner = p.userData.person === '_extras' ? `_extras ${prev.uuid}` : p.userData.person; break; } prev = p; p = p.parent; }
	o.userData.owner = owner;
	return owner;
};
// The whole thing a mesh belongs to (a plant, a desk with its monitor, a server rack with its
// lights): its largest ancestor group still under 2.4 m across, so nothing is left floating, or the
// whole of something marked whole (a shelf lost one end panel and a forklift its mast, episode 7).
const _size = new THREE.Vector3();
const unitOf = (m: THREE.Object3D, scene: THREE.Object3D): THREE.Object3D => {
	if (m.userData.unit) return m.userData.unit;
	let u: THREE.Object3D = m, p = m.parent;
	// a thing made to go whole (a shelf unit, a forklift, a story prop): never half of it, however big (looked for
	// first: a car's body is over the size below, and a sign lost its board and kept its post)
	for (let w = p; w && w !== scene; w = w.parent) if (w.userData.whole) { m.userData.unit = w; return w; }
	while (p && p !== scene && !p.userData.person) {
		if (p.userData.span === undefined) p.userData.span = new THREE.Box3().setFromObject(p).getSize(_size).length();
		if (p.userData.span > 2.4) break;
		u = p; p = p.parent;
	}
	m.userData.unit = u;
	return u;
};
// part of something the shot is about as much as the speaker is (a podium with its microphones): it stands in
// front of them in life too, so it is only hidden if the camera would be in it
const staysPut = (o: THREE.Object3D): boolean => {
	if (o.userData.stay === undefined) { let p: THREE.Object3D | null = o; while (p && !p.userData.stays) p = p.parent; o.userData.stay = !!p; }
	return o.userData.stay;
};
// which of the story's props a mesh is part of (-1: none)
const propOf = (o: THREE.Object3D): number => {
	if (o.userData.propOf !== undefined) return o.userData.propOf;
	let p: THREE.Object3D | null = o, v = -1;
	while (p) { if (p.userData.propIdx !== undefined) { v = p.userData.propIdx; break; } p = p.parent; }
	o.userData.propOf = v;
	return v;
};
const isProp = (o: THREE.Object3D) => propOf(o) >= 0;
// how deep into the picture the far side of a box goes: the most any corner lies along the view
const _corner = new THREE.Vector3();
const depthOf = (b: THREE.Box3, c: THREE.Vector3, f: THREE.Vector3) => {
	let d = -Infinity;
	for (let i = 0; i < 8; i++) {
		_corner.set(i & 1 ? b.max.x : b.min.x, i & 2 ? b.max.y : b.min.y, i & 4 ? b.max.z : b.min.z).sub(c);
		d = Math.max(d, _corner.dot(f));
	}
	return d;
};
const _box = new THREE.Box3(), _ray = new THREE.Ray(), _hit = new THREE.Vector3(), _to = new THREE.Vector3();
const _view = new THREE.PerspectiveCamera(), _pv = new THREE.Matrix4(), _bsize = new THREE.Vector3();
type OccCfg = {cams: Cam[]; targets: V3[]; keep: string[]; margin?: number; lens?: number; keepProp?: number; front?: number; base?: number};
// What one shot needs clear, worked out once for the whole of it: the camera and the people at five moments. Judged
// where everyone is right now, a monitor popped in on the desk as someone got up from behind it. (Someone walking
// across a wide shot may pass behind things, as in life: only where they start and stop is kept clear.)
const OCC = new WeakMap<ShotSpec, OccCfg[]>();
const occFor = (shot: ShotSpec): OccCfg[] => {
	let o = OCC.get(shot);
	if (!o) {
		const wide = !CLOSE.includes(shot.camera?.preset ?? 'wide');
		const all = [0, .25, .5, .75, .999].map((f) => {
			const t = shot.start + f * (shot.end - shot.start), g = stage(shot, t);
			const spots = {...g.spots};
			if (wide && f > 0 && f < .9) for (const a of g.actors) if (a.walk && place(shot, a, t, null, {}).walking) delete spots[a.id];
			return {cams: [cameraFor(shot, t, g.spots, g.rots, g.things, g.castAll)], ...occlusion(shot, spots, g.things)};
		});
		const same = all.every((c) => JSON.stringify(c.targets) === JSON.stringify(all[0].targets));   // (nobody moves: one check with every camera)
		o = same ? [{...all[0], cams: all.map((c) => c.cams[0])}] : all;
		OCC.set(shot, o);
	}
	return o;
};
// others: the other shots in the same place: set dressing any of them hides goes in this one too
// The other shots in the same place, as Occlude needs them.
const OTHERS = new WeakMap<ShotSpec, OccCfg[]>();
const othersFor = (shots: ShotSpec[], found: ShotSpec): OccCfg[] => {
	let o = OTHERS.get(found);
	if (!o) {
		o = shots.filter((s) => s !== found && s.set === found.set && s.camera?.preset !== 'detail').map((s) => {
			return occFor(prepare(s));
		}).flat();
		OTHERS.set(found, o);
	}
	return o;
};

const Occlude: React.FC<{own: OccCfg[]; others?: OccCfg[]}> = ({own, others = []}) => {
	const {scene} = useThree();
	React.useLayoutEffect(() => {
		const meshes: THREE.Mesh[] = [];
		scene.traverse((o) => { if ((o as THREE.Mesh).isMesh) { meshes.push(o as THREE.Mesh); if (o.userData.occluded) { o.visible = true; o.userData.occluded = false; } } });
		scene.updateMatrixWorld(true);
		const units = new Set<THREE.Object3D>(), people = new Set<string>();
		// measured afresh each frame (a box on a conveyor, a car, a turning motif move), once per unit
		const boxes = new Map<THREE.Object3D, THREE.Box3>();
		const unitBox = (m: THREE.Object3D) => {
			const u = unitOf(m, scene);
			let ub = boxes.get(u);
			if (!ub) { ub = new THREE.Box3().setFromObject(u); boxes.set(u, ub); }
			return ub;
		};
		// the story's props, where they rest: what one stands on (a counter, a table) is never hidden, or the
		// prop is left floating in the air where the counter was (episode 7's cash)
		const propBoxes = new Map<number, THREE.Box3>();
		for (const m of meshes) {
			const k = propOf(m); if (k < 0) continue;
			const g = m.geometry; if (!g) continue;
			if (!g.boundingBox) g.computeBoundingBox();
			const b = g.boundingBox!.clone().applyMatrix4(m.matrixWorld);
			propBoxes.set(k, propBoxes.has(k) ? propBoxes.get(k)!.union(b) : b);
		}
		const holdsProp = (ub: THREE.Box3) => [...propBoxes.values()].some((pb) => pb.min.y > .1 && Math.abs(pb.min.y - ub.max.y) < .12
			&& pb.max.x > ub.min.x && pb.min.x < ub.max.x && pb.max.z > ub.min.z && pb.min.z < ub.max.z);
		// (judged by each piece's own top, the counter's surface: the whole counter's top is its till)
		const held = new Set<THREE.Object3D>();
		if (propBoxes.size) for (const m of meshes) {
			if (ownerOf(m) || isProp(m) || !m.geometry) continue;
			if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
			if (holdsProp(m.geometry.boundingBox!.clone().applyMatrix4(m.matrixWorld))) held.add(unitOf(m, scene));
		}
		const run = ({cams, targets, keep, margin = .45, lens, keepProp, front, base = -Infinity}: OccCfg, dressingOnly: boolean) => {
			// The test is made from several points along the shot's move and what fails at any of them
			// goes for the whole shot: nothing vanishes halfway through a pan.
			const views = cams.map((cam) => {
				const at = new THREE.Vector3(...cam.pos);
				// Anything right at the lens and in view is hidden too (a TV a pan swings past, a shelf
				// beside the camera, the corner of a desk): it would fill the frame as a blur. "Right at the
				// lens" is nearer than the subject by a clear margin, so what stands in front of them stays.
				const fwd = new THREE.Vector3(cam.look[0] - cam.pos[0], cam.look[1] - cam.pos[1], cam.look[2] - cam.pos[2]).normalize();
				// how deep the subject is in the picture (the nearest one)
				const dSub = targets.length ? Math.min(...targets.map((tg) => _to.set(...tg).sub(at).dot(fwd))) : 3;
				// two reaches: a whole thing (a TV, a coffee table, a counter) lying entirely in front of the
				// subject (all of it at least half a metre less deep in the picture) goes; anything touching
				// the lens goes (a long shelf's end). A table the subject sits at reaches back to them, so it
				// stays. The story's props only go when at the lens. (A wide shot passes lens: it keeps its foreground.)
				const touch = lens ?? .55, whole = front !== undefined && targets.length ? clamp(dSub - front, touch, 3.5) : lens ?? (targets.length ? clamp(dSub - .5, touch, 3.5) : touch);
				_view.fov = cam.fov; _view.aspect = 16 / 9; _view.near = .05; _view.far = whole + .01;
				_view.position.copy(at); _view.lookAt(...cam.look); _view.updateMatrixWorld(true); _view.updateProjectionMatrix();
				const frustum = new THREE.Frustum().setFromProjectionMatrix(_pv.multiplyMatrices(_view.projectionMatrix, _view.matrixWorldInverse));
				return {at, fwd, dSub, touch, whole, frustum};
			});
			for (const m of meshes) {
				const owner = ownerOf(m);
				if (dressingOnly && (owner || isProp(m))) continue;
				if (owner && keep.includes(owner)) continue;
				if (!owner && held.has(unitOf(m, scene))) continue;
				if (keepProp !== undefined && propOf(m) === keepProp) continue;   // what a detail shot is of
			if ((m.material as THREE.Material).side === THREE.BackSide) continue;   // a shell seen only from inside (the jet's cabin): the camera is always in it
				const g = m.geometry;
				if (!g) continue;
				if (!g.boundingBox) g.computeBoundingBox();
				_box.copy(g.boundingBox!).applyMatrix4(m.matrixWorld);
				// (walls, floors and ceilings are big: never "at the lens", the camera stays inside the room)
				const small = _box.getSize(_bsize).length() < 5;
				let blocks = false;
				for (const v of views) {
					if (blocks) break;
					blocks = _box.distanceToPoint(v.at) < .12;   // the camera is inside it, or nearly
					if (staysPut(m)) continue;
					if (!blocks && small && v.frustum.intersectsBox(_box)) {
						if (_box.distanceToPoint(v.at) < v.touch) blocks = true;
						// someone else in front of the subject goes (whole) only when close to the lens, where they would
						// fill the frame: further off they stay, as anyone passing in front of a real camera would
						// (hidden in one angle and back in the next, they seemed to vanish and reappear at each cut)
						else if (owner) blocks = depthOf(_box, v.at, v.fwd) < Math.min(lens ?? v.dSub - .25, 1.6);
						// (in an insert any part wholly in front of the prop goes: a rail post, a chair leg)
						else if (!isProp(m)) blocks = depthOf(front !== undefined ? _box : unitBox(m), v.at, v.fwd) < v.whole && _box.max.y > base;   // (the legs of the table it is on stay)
					}
					for (const tg of targets) {
						if (blocks || (owner && _box.distanceToPoint(v.at) > 1.6)) break;   // (people: as above)
						_to.set(...tg);
						const d = v.at.distanceTo(_to);
						_ray.set(v.at, _to.clone().sub(v.at).normalize());
						blocks = !!_ray.intersectBox(_box, _hit) && v.at.distanceTo(_hit) < d - margin;
					}
				}
				if (!blocks) continue;
				if (owner) people.add(owner); else units.add(unitOf(m, scene));
			}
		};
		for (const o of own) run(o, false);
		for (const o of others) run(o, true);
		const off = (o: THREE.Object3D) => o.traverse((x) => { if ((x as THREE.Mesh).isMesh) { x.visible = false; x.userData.occluded = true; } });
		units.forEach(off);
		if (people.size) for (const m of meshes) if (people.has(ownerOf(m))) { m.visible = false; m.userData.occluded = true; }
	});
	return null;
};

const Rig: React.FC<{cam: Cam}> = ({cam}) => {
	const {camera} = useThree();
	React.useLayoutEffect(() => {
		const c = camera as THREE.PerspectiveCamera;
		c.position.set(...cam.pos); c.fov = cam.fov; c.near = .05; c.far = 200; c.updateProjectionMatrix(); c.lookAt(...cam.look);
	}, [camera, cam]);
	return null;
};

// The fonts, loaded once per page. Nothing may be drawn before they are in: a sign painted (and kept) before its
// font arrived stayed in a fallback font on every frame that browser tab drew, and not on the next tab's.
const FONTS: [string, string, FontFaceDescriptors?][] = [['Anton', 'fonts/Anton-Regular.ttf'], ['Inter', 'fonts/Inter-Variable.ttf', {weight: '100 900'}], ['Caveat', 'fonts/Caveat-Bold.woff2']];
let fontsIn = false;
let fontsLoading: Promise<void> | null = null;
const loadFonts = () => fontsLoading ??= Promise.all(FONTS.map(([family, file, desc]) =>
	new FontFace(family, `url(${staticFile(file)})`, desc).load().then((f) => { document.fonts.add(f); }).catch(() => undefined))).then(() => { fontsIn = true; });
const useFonts = (): boolean => {
	const [ready, setReady] = React.useState(fontsIn);
	const [h] = React.useState(() => fontsIn ? null : delayRender('fonts'));
	React.useEffect(() => { if (!ready) loadFonts().then(() => setReady(true)); }, [ready]);
	// (let go once the scene is mounted: its canvas holds the frame itself by then)
	React.useEffect(() => { if (ready && h !== null) continueRender(h); }, [ready, h]);
	return ready;
};

// Where an actor stands at time t (marks, or walking between them) and which way they face.
const smooth01 = (u: number) => { const c = clamp(u); return c * c * (3 - 2 * c); };
const lerpAngle = (a: number, b: number, u: number) => a + ((((b - a + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI) - Math.PI) * u;
// which way someone stands when they aren't walking: as told (an angle, the camera, another person), else the mark's way
const faceRot = (a: ActorSpec, x: number, z: number, base: number, cam: V3 | null, all: Record<string, [number, number]>) => {
	if (typeof a.face === 'number') return a.face;
	if (a.face === 'camera' && cam) return Math.atan2(cam[0] - x, cam[2] - z);
	if (a.face && all[a.face]) return Math.atan2(all[a.face][0] - x, all[a.face][1] - z);
	return base;
};
// poses that take the right hand to the face, and those that use it at all (the left one hangs)
const AT_FACE: Pose[] = ['phone', 'think', 'facepalm'], RIGHT_BUSY: Pose[] = [...AT_FACE, 'point', 'present', 'wave', 'cheer', 'handshake'];
const SEATED = (p?: string) => p === 'sit' || p === 'sit_slump';
const poseAt = (a: ActorSpec, t: number): Pose => {
	const ps = a.poses ?? [];
	let k = 0; while (k + 1 < ps.length && t >= ps[k + 1][0]) k++;
	return ps[k]?.[1] ?? 'stand';
};
// Where a mark puts someone at time t. A seat mark (a chair, a sofa) seats them on it; if they aren't
// sitting then, they stand where the set says instead (beside it, not inside it), unless the seat is
// all there is (a jet seat, the interrogation chairs): then they sit anyway.
const spotOf = (set: SetDef, name: string | undefined, a: ActorSpec, t: number): {m: [number, number, number]; seat: boolean; only?: boolean} => {
	const m = set.marks[name ?? 'center'] ?? set.marks.center;
	const stand = name ? set.seats?.[name] : undefined;
	if (stand === undefined) return {m, seat: false};
	if (stand === null || SEATED(poseAt(a, t))) return {m, seat: true, only: stand === null};
	return {m: [stand[0], stand[1], m[2]], seat: false};
};
// where someone at their mark is at time t: a seat's sitter on it, beside it when they get up (a short
// step over the pose's blend, not a jump)
const markAt = (set: SetDef, a: ActorSpec, name: string | undefined, t: number) => {
	const now = spotOf(set, name, a, t);
	const ps = a.poses ?? [];
	let k = 0; while (k + 1 < ps.length && t >= ps[k + 1][0]) k++;
	// (the last few poses, not just the last one: a third pose right after getting up put them beside the seat in one frame)
	for (; k > 0 && t - ps[k][0] < .6; k--) {
		const was = spotOf(set, name, a, ps[k][0] - .01);
		if (was.m[0] === now.m[0] && was.m[1] === now.m[1]) continue;
		const u = smooth01((t - ps[k][0]) / .6);
		return {...now, m: [lerp(was.m[0], now.m[0], u), lerp(was.m[1], now.m[1], u), now.m[2]] as [number, number, number]};
	}
	return now;
};
// the people standing still in a shot, where they are when someone sets off and when they arrive
// (walkers go round them)
const stillOnes = (shot: ShotSpec, set: SetDef, self: ActorSpec, w: {start: number; end: number}): V2[] =>
	(shot.actors ?? []).filter((b) => b.id !== self.id && !b.walk).flatMap((b) => b.pos ? [[b.pos[0], b.pos[1]] as V2]
		: [w.start, w.end].map((tt) => { const q = spotOf(set, b.mark, b, tt).m; return [q[0], q[1]] as V2; }));
// How far along their way a walker is at time t: speeding up and slowing down over the first and last
// moments, a steady walking pace between (not a sprint in the middle).
const PACE = 1.25, RAMP = .45;
const walked = (w: {start: number; end: number}, t: number, L: number) => {
	const T = w.end - w.start, s = t - w.start;
	if (s <= 0) return 0;
	if (s >= T) return L;
	const r = Math.min(RAMP, T / 2), v = L / (T - r);
	if (s < r) return v * s * s / (2 * r);
	if (s > T - r) { const q = T - s; return L - v * q * q / (2 * r); }
	return v * (r / 2 + s - r);
};
// A shot's walks worked out once: each walker's way round the furniture, the people standing still and
// where the other walkers set off from and arrive; how long it takes at a walking pace (from when the
// script says, earlier if it would run past the end of the shot); and, if two would meet on the way,
// the later one goes round the other's way, or waits for them to pass, or hurries.
// the first stretch of a way, k long
const cutAt = (p: V2[], k: number): V2[] => {
	const out: V2[] = [p[0]]; let s = 0;
	for (let j = 1; j < p.length; j++) { const l = Math.hypot(p[j][0] - p[j - 1][0], p[j][1] - p[j - 1][1]); if (s + l >= k) break; out.push(p[j]); s += l; }
	out.push(along(p, k)); return out;
};
// the props that sit on a table, a desk or a counter, not on the floor
// A small table (a cafe or restaurant table, about a metre across, often round) is measured as its square: a prop
// put by its corner hung off the round edge, and one put anywhere else could stand in its glasses or candle (one
// episode's cash sat half off a table and in a wine glass). On one, a tabletop prop goes to the middle of
// its front half, the side the camera sees and where a table's own things leave room.
const onTable = (plan: Plan | undefined, pos: [number, number], type: string, used: Map<string, number>): [number, number] => {
	if (!TABLETOP.has(type)) return pos;
	const t = (plan?.tops ?? []).filter((r) => pos[0] > r[0] - .01 && pos[0] < r[1] + .01 && pos[1] > r[2] - .01 && pos[1] < r[3] + .01)
		.sort((x, y) => (x[1] - x[0]) * (x[3] - x[2]) - (y[1] - y[0]) * (y[3] - y[2])).pop();   // the table, not a plate on it
	if (!t) return pos;
	const w = t[1] - t[0], d = t[3] - t[2];
	if (Math.max(w, d) > 1.3 || Math.min(w, d) < .6 || Math.abs(w - d) > .25 * Math.max(w, d)) return pos;   // a desk or counter: as it was
	const k = used.get(t.join()) ?? 0;   // a second or third thing on the same table goes beside the first, not into it
	used.set(t.join(), k + 1);
	return [(t[0] + t[1]) / 2 + [0, -.22, .22, -.11, .11][k % 5] * w, (t[2] + t[3]) / 2 + d * .32];
};
// the props with a front: a screen, a face (the sign has one on both sides)
const FACED = new Set(['laptop', 'tv', 'easel', 'servers']);
const TABLETOP = new Set(['laptop', 'phone', 'phone_old', 'cash', 'gold_bars', 'piggy_bank', 'newspaper', 'coffee', 'burger', 'dvd_stack', 'trophy']);
const prepared = new WeakMap<ShotSpec, ShotSpec>();
const prepare = (shot: ShotSpec): ShotSpec => {
	const hit = prepared.get(shot);
	if (hit) return hit;
	const set = SETS[shot.set] ?? SETS.office, plan = PLANS[shot.set];
	const actors = shot.actors ?? [];
	const ends = (b: ActorSpec): V2[] => {
		if (!b.walk) return [];
		const f = b.pos ? [b.pos[0], b.pos[1]] : spotOf(set, b.mark, b, b.walk.start - .01).m, e = spotOf(set, b.walk.to, b, b.walk.end + .01).m;
		return [[f[0], f[1]], [e[0], e[1]]];
	};
	const [from, to] = shot.beat ?? [shot.start, shot.end], last = to - .15;
	// the walks settled one after another, in a given order
	const settle = (order: number[]) => {
	const out: ActorSpec[] = [...actors], done = new Set<number>();
	// how close someone comes to anyone else while they walk (and as they sit down after)
	const nearest = (trial: ShotSpec, i: number, from: number, to: number) => {
		let gap = Infinity;
		for (let tt = from; tt <= to; tt += .1) {
			const p = place(trial, trial.actors![i], tt, null, {});
			trial.actors!.forEach((o, j) => { if (j !== i) {   // (the walks not yet settled are checked against this one when they are; till then they wait where they start)
				 const q = !done.has(j) && o.walk ? place(trial, o, Math.min(tt, o.walk.start - .01), null, {}) : place(trial, o, tt, null, {}); gap = Math.min(gap, Math.hypot(p.x - q.x, p.z - q.z)); } });
		}
		return gap;
	};
	for (const i of order) {
		const a = actors[i];
		if (!a.walk) continue;
		const w = a.walk;
		const f = a.pos ? [a.pos[0], a.pos[1]] : spotOf(set, a.mark, a, w.start - .01).m, e = spotOf(set, w.to, a, w.end + .01).m;
		const others = [...stillOnes(shot, set, a, w), ...actors.flatMap((b, j) => j === i ? [] : done.has(j) && out[j].walk?.path ? [ends(b)[0], out[j].walk!.path![out[j].walk!.path!.length - 1]] : ends(b))]
			.filter((o) => Math.hypot(o[0] - f[0], o[1] - f[1]) > .3 && Math.hypot(o[0] - e[0], o[1] - e[1]) > .3);   // (someone taking this one's place, or leaving the one it takes: a matter of timing)
		const direct = route(plan, [f[0], f[1]], [e[0], e[1]], others);
		// the way round the walks already settled (if they would meet on the direct one)
		const settled = out.filter((b, j) => done.has(j) && b.walk?.path).flatMap((b) => { const p = b.walk!.path!, L = pathLength(p); return Array.from({length: Math.ceil(L / .3) + 1}, (_, k) => along(p, k * .3)); })
			.filter((o) => Math.hypot(o[0] - f[0], o[1] - f[1]) > .62 && Math.hypot(o[0] - e[0], o[1] - e[1]) > .62);   // (a swap: round the middle of their way)
		const round = settled.length ? route(plan, [f[0], f[1]], [e[0], e[1]], [...others, ...settled]) : null;
		// (round the others' start and end spots if that's not far; never the long way round the room)
		const bare = route(plan, [f[0], f[1]], [e[0], e[1]], stillOnes(shot, set, a, w)), short = pathLength(bare) * 1.6 + 1;
		const ways: {path: V2[]; halt?: boolean}[] = [...[direct, round].filter((p): p is V2[] => !!p && pathLength(p) < short), bare].map((path) => ({path}));
		// someone standing in the only way (a narrow aisle): as a last resort, the walk stops short of them
		const blocked = (() => {
			const L = pathLength(direct), who = [...stillOnes(shot, set, a, w), ...out.filter((b, j) => done.has(j) && b.walk?.path).map((b) => b.walk!.path![b.walk!.path!.length - 1]),
				...actors.filter((b, j) => j !== i && !done.has(j) && b.walk).flatMap((b) => ends(b).slice(0, 1))];
			for (let d = .3; d < L; d += .05) { const p = along(direct, d); if (who.some((o) => Math.hypot(o[0] - p[0], o[1] - p[1]) < .8)) {
				const k = d - .1;
				return k < .4 ? [direct[0], along(direct, .02)] : cutAt(direct, k);   // (in the way from the first step: they stay)
			} }
			return null;
		})();
		const t0 = Math.max(from, w.start);
		let best: ActorSpec | null = null, bestGap = -1;
		const tryWays = (ways: {path: V2[]; halt?: boolean}[]) => { search: for (let d = 0; d <= Math.max(0, last - t0 - .8) + .001; d += .25) for (const {path, halt} of ways) {
			const L = pathLength(path);
			let start = t0 + d, dur = Math.max(.8, L / PACE + RAMP);
			if (!d && start + dur > last) start = Math.max(from, last - dur);
			if (start + dur > last) dur = last - start;   // a long way in a short shot: a brisker walk, up to a hurry
			if (dur < .5 || L / Math.max(.1, dur - RAMP) > PACE * 1.4) continue;
			const c: ActorSpec = halt ? {...a, poses: (a.poses ?? []).map(([pt, ps]) => [pt, pt > start && SEATED(ps) ? 'stand' : ps] as [number, Pose]), walk: {...w, start, end: start + dur, path, halt}} : {...a, walk: {...w, start, end: start + dur, path}};
			const trial = {...shot, actors: out.map((o, j) => j === i ? c : o)};
			const gap = nearest(trial, i, from, to);   // (waiting to set off, and where they end up, as the others go by)
			if (gap > bestGap + .05) { best = c; bestGap = gap; }
			if (gap >= .7) break search;
		} };
		tryWays(ways);
		// (or someone coming the other way the whole time: they stop part way, out of their way)
		if (bestGap < .5) {
			const L = pathLength(direct), halts = [...(blocked ? [blocked] : []), ...[.75, .5, .25].filter((f) => f * L >= .5).map((f) => cutAt(direct, f * L)), [direct[0], along(direct, .02)] as V2[]];
			const was = bestGap; bestGap += .1; tryWays(halts.map((path) => ({path, halt: true}))); if (bestGap === was + .1) bestGap = was;
		}
		if (!best) {   // no time for the whole walk: as far as they get at a brisk walk by the end of the shot
			const start = Math.max(from, Math.min(w.start, last - .8)), k = Math.max(.02, (last - start - RAMP) * PACE * 1.3);
			const path = k < pathLength(direct) ? cutAt(direct, k) : direct;
			best = {...a, poses: (a.poses ?? []).map(([pt, ps]) => [pt, pt > start && SEATED(ps) ? 'stand' : ps] as [number, Pose]), walk: {...w, start, end: last, path, halt: true}};
		}
		out[i] = best; done.add(i);
	}
	// how close any two come, all shot long
	const trial = {...shot, actors: out};
	let gap = Infinity;
	for (let tt = from; tt <= to; tt += .1) {
		const ps = out.map((o) => place(trial, o, tt, null, {}));
		for (let x = 0; x < ps.length; x++) for (let y = x + 1; y < ps.length; y++) if (out[x].walk || out[y].walk) gap = Math.min(gap, Math.hypot(ps[x].x - ps[y].x, ps[x].z - ps[y].z));
	}
	return {out, gap};
	};
	// whoever goes first: in the script's order, or the other way round if that keeps them further apart
	const walkers = actors.map((_, i) => i).filter((i) => actors[i].walk);
	const orders = (xs: number[]): number[][] => xs.length < 2 ? [xs] : xs.flatMap((x) => orders(xs.filter((y) => y !== x)).map((r) => [x, ...r]));
	let pick = settle(walkers);
	for (const o of (walkers.length <= 3 ? orders(walkers) : [[...walkers].reverse()]).slice(1)) {
		if (pick.gap >= .7) break;
		const other = settle(o);
		if (other.gap > pick.gap + .05) pick = other;
	}
	const res = {...shot, actors: pick.out};
	prepared.set(shot, res);
	return res;
};
const place = (shot: ShotSpec, a: ActorSpec, t: number, cam: V3 | null, all: Record<string, [number, number]>) => {
	const set = SETS[shot.set] ?? SETS.office;
	const here = a.pos ? {m: [a.pos[0], a.pos[1], 0] as [number, number, number], seat: false} : markAt(set, a, a.mark, a.walk ? Math.min(t, a.walk.start - .01) : t);
	const m = here.m;
	let x = m[0], z = m[1];
	if (a.walk) {
		// (a walk cut short by someone in the way ends where it stops, standing)
		const stop = a.walk.halt && a.walk.path ? a.walk.path[a.walk.path.length - 1] : null;
		const dest = stop ? {m: [stop[0], stop[1], spotOf(set, a.walk.to, a, a.walk.end + .01).m[2]] as [number, number, number], seat: false, only: false} : spotOf(set, a.walk.to, a, Math.max(t, a.walk.end + .01)), to = dest.m;
		// round the furniture and anyone standing still (the set's floor plan), not through them
		const from = a.pos ? m : spotOf(set, a.mark, a, a.walk.start - .01).m;
		const full = a.walk.path ?? route(PLANS[shot.set], [from[0], from[1]], [to[0], to[1]], stillOnes(shot, set, a, a.walk));
		// into a seat: the walk ends in front of it, and they sit back onto it as they sit down (no walking
		// legs inside a sofa). (Out of one, they get up as they set off.)
		const plan = PLANS[shot.set];
		const intoSeat = dest.seat && full.length > 2 && !!plan && !clearAt(plan, to[0], to[1]);
		const pts = intoSeat ? full.slice(0, -1) : full;
		const total = pathLength(pts);
		const u = clamp((t - a.walk.start) / Math.max(.1, a.walk.end - a.walk.start));
		const walking = u > 0 && u < 1;
		if (u > 0) [x, z] = along(pts, walked(a.walk, t, total));
		if (u >= 1 && intoSeat) { const k = smooth01((t - a.walk.end) / .6), e = pts[pts.length - 1]; x = lerp(e[0], to[0], k); z = lerp(e[1], to[1], k); }
		// turning into the walk, round its corners, and on arrival round to face where they should: turns, not snaps
		const rot = walking ? lerpAngle(faceRot(a, m[0], m[1], m[2], cam, all), heading(pts, walked(a.walk, t, total)), smooth01((t - a.walk.start) / .4))
			: u >= 1 ? lerpAngle(heading(pts, total), dest.seat ? to[2] : faceRot(a, x, z, to[2], cam, all), smooth01((t - a.walk.end) / .5))
			: here.seat ? m[2] : faceRot(a, x, z, m[2], cam, all);
		const at = walking ? null : u >= 1 ? dest : here;
		return {x, z, rot, walking, seat: !!at?.seat, only: !!at?.only};
	}
	// someone in a seat faces the way it does (a chair doesn't turn to the camera)
	return {x, z, rot: here.seat ? m[2] : faceRot(a, x, z, m[2], cam, all), walking: false, seat: here.seat, only: !!here.only};
};

// how far to the side of where it looks a camera sees a spot on the floor (radians, + to its left)
const aside = (cam: {pos: V3; look: V3}, p: V2): number => {
	let a = Math.atan2(p[0] - cam.pos[0], p[1] - cam.pos[2]) - Math.atan2(cam.look[0] - cam.pos[0], cam.look[2] - cam.pos[2]);
	while (a > Math.PI) a -= 2 * Math.PI; while (a < -Math.PI) a += 2 * Math.PI;
	return a;
};
const halfWide = (fov: number) => Math.atan(Math.tan(fov * Math.PI / 360) * 16 / 9);
const fitAll = (base: Cam, pts: V2[], mv?: string): Cam => {
	if (!pts.length) return base;
	const dx = base.look[0] - base.pos[0], dz = base.look[2] - base.pos[2], yaw = Math.atan2(dx, dz);
	const half = halfWide(base.fov), edge = half - .14;   // ~8 degrees spare for a move
	// (as seen from both ends of the move: a push in put whoever stood near the edge out of the frame)
	const ang = pts.flatMap((p) => [0, 1].map((u) => aside(move(mv, base.pos, base.look, u, base), p)));
	// (someone behind the camera can't be helped by turning it)
	const seen = ang.filter((a) => Math.abs(a) < Math.PI / 2);
	if (!seen.length) return base;
	const lo = Math.min(...seen), hi = Math.max(...seen);
	if (lo >= -edge && hi <= edge) return base;
	const turn = lo < -edge && hi > edge ? (lo + hi) / 2 : lo < -edge ? lo + edge : hi - edge;
	const need = Math.max(Math.abs(lo - turn), Math.abs(hi - turn)) + .14;
	const fov = need > half ? Math.min(base.fov + 25, Math.atan(Math.tan(need) * 9 / 16) * 360 / Math.PI) : base.fov;
	const n = Math.hypot(dx, dz), ny = yaw + turn;
	return {...base, look: [base.pos[0] + Math.sin(ny) * n, base.look[1], base.pos[2] + Math.cos(ny) * n], fov};
};

// Two people framed together while one of them walks: the camera is set for where the two of them spend most of the
// shot and holds, wide enough for the way there. Placed by the line between them moment by moment, it swung round
// as they walked, and crossed the room in a single frame as one passed the other.
type Pair = {spots: Record<string, [number, number]>; way: V2[]} | null;
const PAIRS = new WeakMap<ShotSpec, Pair>();
const pairOf = (shot: ShotSpec): Pair => {
	const hit = PAIRS.get(shot);
	if (hit !== undefined) return hit;
	const c = shot.camera ?? {}, two = (shot.actors ?? []).filter((a) => a.id === c.subject || a.id === c.other);
	const at = Array.from({length: 13}, (_, i) => two.map((a) => { const q = place(shot, a, shot.start + (shot.end - shot.start) * (i / 12) * .999, null, {}); return [q.x, q.z] as V2; }));
	const by = (k: number) => at.filter((ps) => ps.every((p, j) => Math.hypot(p[0] - at[k][j][0], p[1] - at[k][j][1]) < .4)).length;
	const k = by(0) > by(12) ? 0 : 12;
	const res: Pair = at.some((ps) => ps.some((p, j) => Math.hypot(p[0] - at[0][j][0], p[1] - at[0][j][1]) > .05))
		? {spots: Object.fromEntries(two.map((a, j) => [a.id, at[k][j]])), way: at.flat()} : null;
	PAIRS.set(shot, res);
	return res;
};

// Cameras are placed in front of the subject (the way they face), so a close-up never
// shows the back of someone's head; a two-shot looks across the line between two people
// from the side the set's wide camera is on.
const cameraRaw = (shot: ShotSpec, t: number, spots: Record<string, [number, number]>, rots: Record<string, number>, things: {at: V3; size: number; base?: number; front?: number}[] = [], everyone: V2[] = []): Cam => {
	const set = SETS[shot.set] ?? SETS.office;
	const c = shot.camera ?? {};
	const pair = c.preset === 'two_shot' || c.preset === 'over_shoulder' ? pairOf(shot) : null;
	if (pair) spots = {...spots, ...pair.spots};
	const subj = c.subject && spots[c.subject] ? spots[c.subject] : null;
	const other = c.other && spots[c.other] ? spots[c.other] : null;
	let base: Cam = set.wide;
	const S: V3 | null = subj ? [subj[0], groundAt(set, subj[0], subj[1]), subj[1]] : null;
	const r = c.subject && rots[c.subject] !== undefined ? rots[c.subject] : 0;
	const front = (d: number, side: number, y: number): V3 => [Math.sin(r) * d + Math.cos(r) * side, y, Math.cos(r) * d - Math.sin(r) * side];
	switch (c.preset) {
		case 'medium': if (S) base = {pos: add(S, front(3.0, .7, 1.55)), look: add(S, [0, 1.15, 0]), fov: 36}; break;
		case 'close': if (S) base = {pos: add(S, front(2.1, .45, 1.55)), look: add(S, [0, 1.45, 0]), fov: 34, near: true}; break;
		case 'low': if (S) base = {pos: add(S, front(2.7, .8, .95)), look: add(S, [0, 1.4, 0]), fov: 38}; break;
		case 'two_shot': if (S && other) {
			const mid: V3 = [(S[0] + other[0]) / 2, S[1], (S[2] + other[1]) / 2]; const d = Math.hypot(S[0] - other[0], S[2] - other[1]) || 1;
			let nx = -(other[1] - S[2]) / d, nz = (other[0] - S[0]) / d;   // perpendicular to the line between them
			if (nx * (set.wide.pos[0] - mid[0]) + nz * (set.wide.pos[2] - mid[2]) < 0) { nx = -nx; nz = -nz; }
			const dist = 2.8 + d * 1.25;   // both in frame, with room to spare after the push-in
			base = {pos: [mid[0] + nx * dist, 1.55 + S[1], mid[2] + nz * dist], look: add(mid, [0, 1.15, 0]), fov: 36};
		} break;
		case 'over_shoulder': if (S && other) {
			// behind the other's shoulder, on the side the set's wide camera is on: looking into the room,
			// not out through its open front
			const dx = S[0] - other[0], dz = S[2] - other[1], n = Math.hypot(dx, dz) || 1;
			let px = dz / n, pz = -dx / n;
			if (px * (set.wide.pos[0] - other[0]) + pz * (set.wide.pos[2] - other[1]) < 0) { px = -px; pz = -pz; }
			base = {pos: [other[0] - dx / n * 1.7 + px * 1.2, 1.7 + S[1], other[1] - dz / n * 1.7 + pz * 1.2], look: add(S, [0, 1.3, 0]), fov: 36};
		} break;
		case 'high': base = set.high ?? {pos: add(set.wide.pos, [0, 4, 1]), look: set.wide.look, fov: set.wide.fov}; break;
		case 'detail': {
			// close on a prop, from the side the wide camera is on and a little above: an insert
			const th = things[c.prop ?? 0] ?? things[0];
			if (!th) break;
			let dx = set.wide.pos[0] - th.at[0], dz = set.wide.pos[2] - th.at[2]; const n = Math.hypot(dx, dz) || 1; dx /= n; dz /= n;
			// (something with a face, turned from there, is filmed from the side it faces: an insert of the laptop
			// someone types on was a black lid)
			if (th.front !== undefined && Math.sin(th.front) * dx + Math.cos(th.front) * dz < .2) { dx = Math.sin(th.front); dz = Math.cos(th.front); }
			const d = Math.max(.8, th.size * 2.2);   // with room left round it after a push-in
			// (something on the floor from lower down and farther off: the room round it in the picture,
			// not a patch of bare floor)
			const low = (th.base ?? 0) < groundAt(set, th.at[0], th.at[2]) + .2;
			base = low ? {pos: add(th.at, [dx * d * 1.5 + dz * d * .3, Math.max(.45, d * .35), dz * d * 1.5 - dx * d * .3]), look: add(th.at, [0, .12, 0]), fov: 38}
				: {pos: add(th.at, [dx * d * .85 + dz * d * .25, d * .5, dz * d * .85 - dx * d * .25]), look: th.at, fov: 34};
		} break;
		case 'establish': base = set.establish ?? {pos: add(set.wide.pos, [0, 1.6, 1.4]), look: set.wide.look, fov: set.wide.fov + 6}; break;
		default: break;
	}
	// a wide shot shows everyone in it, all shot long: if the set's camera has someone at or past the edge
	// of the frame (a mark by the side wall, a walk across the room), it turns toward them, then widens
	if (!c.preset || c.preset === 'wide' || c.preset === 'high' || c.preset === 'establish') base = fitAll(base, everyone, c.move);
	// The room: the camera keeps this far inside it.
	const bnd = set.bounds, room: [V3, V3] = bnd ? [[bnd[0] + .35, .4, bnd[2] + .35], [bnd[1] - .35, bnd[4] - .3, bnd[3] - .05]] : [[-Infinity, .4, -Infinity], [Infinity, Infinity, Infinity]];
	const held = (q: V3): V3 => q.map((x, i) => Math.min(room[1][i], Math.max(room[0][i], x))) as V3;
	// A path kept inside the room by shrinking it, the same for the whole shot, not by stopping at the wall: a
	// move that met a wall part way stopped dead there, or ran along it with a jolt.
	const U = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, 1];
	const inside = (f: (v: number) => V3): (v: number) => V3 => {
		const mid = f(.5), at = held(mid), pts = U.map(f);
		const k = [0, 1, 2].map((i) => Math.min(1, ...pts.map((q) => { const d = q[i] - mid[i]; return d > 1e-6 ? (room[1][i] - at[i]) / d : d < -1e-6 ? (at[i] - room[0][i]) / -d : 1; })));
		return (v) => { const q = f(v); return [0, 1, 2].map((i) => at[i] + (q[i] - mid[i]) * k[i]) as V3; };
	};
	const round = (q: V3, o: V3, a: number): V3 => { const dx = q[0] - o[0], dz = q[2] - o[2]; return [o[0] + dx * Math.cos(a) - dz * Math.sin(a), q[1], o[2] + dx * Math.sin(a) + dz * Math.cos(a)]; };
	// the angles to try round someone, nearest first (toward the set's own camera before away from it)
	const swings = (q: V3, o: V3): number[] => {
		const w = set.wide.pos, sg = Math.sign((q[2] - o[2]) * -(w[0] - o[0]) + (q[0] - o[0]) * (w[2] - o[2])) || 1;
		return [0, ...Array.from({length: 31}, (_, k) => [sg * (k + 1) * .1, -sg * (k + 1) * .1]).flat()];
	};
	if (S && (c.preset === 'medium' || c.preset === 'close' || c.preset === 'low')) {
		// someone facing a wall close by (a workbench, a mirror): held inside the room the camera was in their face,
		// or past them. It comes round to where it has its distance: their profile.
		// (for someone walking, judged where they spend most of the shot: judged at every step the camera went round
		// them in jerks)
		const at = pairOf(shot)?.spots[c.subject!] ?? [S[0], S[2]], R: V3 = [at[0], S[1], at[1]], from = add(base.pos, [R[0] - S[0], 0, R[2] - S[2]]);
		const d = (q: V3) => Math.hypot(q[0] - R[0], q[2] - R[2]), want = d(from) * .8;
		const a = swings(from, R).find((k) => d(held(round(from, R, k))) >= want);
		if (a) base = {...base, pos: round(base.pos, S, a)};
	} else if (c.preset === 'two_shot' && S && other) {
		// a place too narrow to stand back from the two of them (an aisle, between server racks, a cabin): held
		// inside it the camera was right beside them with both out of the frame. Round to where both are in it.
		const mid: V3 = [base.look[0], 0, base.look[2]], both2: V2[] = [[S[0], S[2]], other], half = halfWide(base.fov) - .1;
		const both = (q: V3) => both2.every((p) => Math.abs(aside({pos: q, look: base.look}, p)) < half && Math.hypot(p[0] - q[0], p[1] - q[2]) > 2.1)
			&& Math.abs(aside({pos: q, look: base.look}, both2[0]) - aside({pos: q, look: base.look}, both2[1])) > .12;   // (nor one behind the other)
		const a = swings(base.pos, mid).find((k) => { const f = inside((v) => move(c.move, round(base.pos, mid, k), base.look, v, base).pos); return [0, .5, 1].every((v) => both(f(v))); });
		if (a !== undefined) base = {...base, pos: round(base.pos, mid, a)};
		else base = fitAll({...set.wide, look: base.look}, both2, c.move);
	}
	if (pair) base = fitAll({...base, pos: held(base.pos)}, pair.way, c.move);
	const u = ease((t - shot.start) / Math.max(.1, shot.end - shot.start));
	const P = base.pos, L = base.look;
	const moved = move(c.move, P, L, u, base);
	const way = (v: number): V3 => move(c.move, P, L, v, base).pos;
	let path = inside(way);
	// Over the shoulder the subject must stay in view past the other's shoulder: a move (an orbit or a
	// pan toward the line between them) or the room's walls can put the camera right behind the other,
	// whose back then fills the frame. Swing round the subject, away from the line, until the other
	// stands well to the side of the camera's view of the subject.
	if (c.preset === 'over_shoulder' && S && other) {
		const clear = (q: V3) => {
			const vx = S[0] - q[0], vz = S[2] - q[2], len = Math.hypot(vx, vz) || 1;
			const ox = other[0] - q[0], oz = other[1] - q[2], along = (ox * vx + oz * vz) / len;
			if (along <= 0 || along >= len) return true;   // the other is not between them
			return Math.abs(ox * vz - oz * vx) / len >= .5;   // a shoulder's width and the subject's head
		};
		// The swing is worked out for the whole shot at once (the least that every moment of it is clear with) and
		// held: found frame by frame, it went in steps as the camera moved, and the picture juddered (episode 7's
		// store). (A narrow room: the walls must not push the camera onto the subject either.)
		const far = Math.min(...U.map((v) => { const q = way(v); return Math.hypot(q[0] - S[0], q[2] - S[2]); })) * .85;
		const p0 = way(.5), side = Math.sign((p0[0] - other[0]) * (S[2] - other[1]) - (p0[2] - other[1]) * (S[0] - other[0])) || 1;
		search: for (let k = 0; k <= 40; k++) for (const sg of k ? [side, -side] : [1]) {
			const f = inside((v) => round(way(v), S, sg * k * .04));
			if ([0, .2, .4, .6, .8, 1].every((v) => { const q = f(v); return clear(q) && Math.hypot(q[0] - S[0], q[2] - S[2]) >= far; })) { path = f; break search; }
		}
	}
	// a slight handheld drift
	const hx = Math.sin(t * .8) * .035 + Math.sin(t * 2.3) * .01, hy = Math.cos(t * .7) * .025, q = path(u);
	const pos: V3 = [q[0] + hx, q[1] + hy, q[2]];
	return {...moved, pos, look: [moved.look[0] + hx * .6, moved.look[1] + hy * .6, moved.look[2]]};
};

// The words on the set's main sign or screen, kept whole: a medium shot of someone in front of it cut the heading
// through its letters, all shot long. The camera is tilted up by the least that brings the sign in, if the people
// leave room for it; where part of it is still out of the picture, the words go in the part that is in it.
// (Worked out once, for the whole shot and every way the camera goes, so nothing about it moves.)
type Framing = {tilt: number; area?: number[] | null};
const FRAMING = new WeakMap<ShotSpec, Framing>();
const framing = (shot: ShotSpec): Framing => {
	const hit = FRAMING.get(shot);
	if (hit) return hit;
	const set = SETS[shot.set] ?? SETS.office, sign = set.sign, c = shot.camera ?? {}, preset = c.preset ?? 'wide', none: Framing = {tilt: 0};
	FRAMING.set(shot, none);   // (stage asks for the camera too)
	if (!sign || preset === 'detail' || (sign.opt && !String(shot.opts?.[sign.opt] ?? '').trim())) return none;
	const shots = [0, .1, .2, .3, .4, .5, .6, .7, .8, .9, .999].map((f) => { const at = shot.start + f * (shot.end - shot.start), g = stage(shot, at); return {cam: cameraRaw(shot, at, g.spots, g.rots, g.things, g.castAll), spots: g.spots}; });
	const view = new THREE.PerspectiveCamera(50, 16 / 9, .05, 200), v = new THREE.Vector3();
	const aim = (cam: Cam, tilt: number) => { view.position.set(...cam.pos); view.fov = cam.fov; view.updateProjectionMatrix(); view.lookAt(cam.look[0], cam.look[1] + tilt, cam.look[2]); view.updateMatrixWorld(); };
	const seen = (x: number, y: number, z: number): [number, number] | null => { v.set(x, y, z).applyMatrix4(view.matrixWorldInverse); if (v.z > -.1) return null; v.applyMatrix4(view.projectionMatrix); return [v.x, v.y]; };
	const {p, w, h} = sign, EDGE = .95, N = 40;
	// which part of the sign is in the picture at every moment: [left, right, top, bottom], as shares of it
	const part = (tilt: number): number[] => {
		const ok = {x: Array(N + 1).fill(true) as boolean[], y: Array(N + 1).fill(true) as boolean[]};
		for (const s of shots) {
			aim(s.cam, tilt);
			for (let i = 0; i <= N; i++) {
				const a = seen(p[0] - w / 2 + w * i / N, p[1], p[2]), b = seen(p[0], p[1] + h / 2 - h * i / N, p[2]);
				if (!a || Math.abs(a[0]) > EDGE) ok.x[i] = false;
				if (!b || Math.abs(b[1]) > EDGE) ok.y[i] = false;
			}
		}
		const ends = (o: boolean[]) => { const i = o.indexOf(true); return i < 0 ? [0, 0] : [i / N, o.lastIndexOf(true) / N]; };
		return [...ends(ok.x), ...ends(ok.y)];
	};
	const whole = (q: number[]) => q[2] === 0 && q[3] === 1;
	// how far it may tilt: whoever the shot is about keeps their head in the upper half (in a wide shot, near it)
	const who = [c.subject, preset === 'two_shot' ? c.other : undefined].filter((x): x is string => !!x), wide = !CLOSE.includes(preset);
	const room = (tilt: number) => shots.every((s) => { aim(s.cam, tilt); return Object.entries(s.spots).every(([id, q]) => { if (!wide && who.length && !who.includes(id)) return true; const head = seen(q[0], 1.6 + groundAt(set, q[0], q[1]), q[1]); return !head || head[1] >= (wide ? -.25 : .12); }); });
	let res = none, q = part(0);
	if (q[1] - q[0] >= .3 && !whole(q)) for (let tilt = .04; tilt <= (wide ? .4 : .7) && room(tilt); tilt += .04) {
		const r = part(tilt);
		if (whole(r)) { res = {tilt}; q = r; break; }
	}
	if (whole(q) && q[0] === 0 && q[1] === 1) { FRAMING.set(shot, res); return res; }
	res = {...res, area: q[1] - q[0] >= .35 && q[3] - q[2] >= .45 ? q : null};
	FRAMING.set(shot, res);
	return res;
};
const cameraFor = (...a: Parameters<typeof cameraRaw>): Cam => {
	const cam = cameraRaw(...a), {tilt} = framing(a[0]);
	return tilt ? {...cam, look: [cam.look[0], cam.look[1] + tilt, cam.look[2]]} : cam;
};

// What a shot must show (head and chest of its subjects) and who may stand in front of them.
const occlusion = (shot: ShotSpec, spots: Record<string, [number, number]>, things: {at: V3; size: number; base?: number}[] = []): {targets: V3[]; keep: string[]; margin?: number; lens?: number; keepProp?: number; front?: number; base?: number} => {
	const c = shot.camera ?? {}, preset = c.preset ?? 'wide';
	const set = SETS[shot.set] ?? SETS.office, g = (id: string) => groundAt(set, spots[id][0], spots[id][1]);
	// the head and chest, and their sides (whichever way the person faces): a post crossing one shoulder or the
	// side of the face missed the two centre points and stood across the subject for the whole shot (one
	// episode's window bar in front of the speaker)
	const body = (id: string): V3[] => {
		const [x, z] = spots[id], y = g(id);
		return [[x, 1.45 + y, z], [x, 1.1 + y, z],
			[x + .2, 1.1 + y, z], [x - .2, 1.1 + y, z], [x, 1.1 + y, z + .2], [x, 1.1 + y, z - .2],
			[x + .12, 1.45 + y, z], [x - .12, 1.45 + y, z], [x, 1.45 + y, z + .12], [x, 1.45 + y, z - .12]];
	};
	// a wide shot keeps its foreground (only what is at the lens goes) and all its people, but no
	// piece of furniture may stand right across someone in it (a TV an orbit swings behind)
	if (preset === 'wide' || preset === 'high' || preset === 'establish') {
		const all = (shot.actors ?? []).map((a) => a.id).filter((id) => spots[id]);
		return {targets: all.flatMap(body), keep: all, lens: .55};
	}
	if (preset === 'detail') {
		// the prop's middle and its four sides, so nothing at the edge of the insert stands in front of it either
		const th = things[c.prop ?? 0] ?? things[0];
		if (!th) return {targets: [], keep: []};
		const h = th.size * .6;
		const up = th.size * .4;
		return {targets: [th.at, add(th.at, [h, 0, 0]), add(th.at, [-h, 0, 0]), add(th.at, [0, 0, h]), add(th.at, [0, 0, -h]), add(th.at, [0, up, 0]), add(th.at, [h * .7, up, 0]), add(th.at, [-h * .7, up, 0])], keep: [], keepProp: things[c.prop ?? 0] ? c.prop ?? 0 : 0, margin: Math.max(.06, th.size * .15), lens: .15, front: .05, base: (th.base ?? 0) + .02};   // (the table it is on stays: the camera looks down at it)
	}
	const who = [c.subject, preset === 'two_shot' ? c.other : undefined].filter((x): x is string => !!x && !!spots[x]);
	const keep = [...who, ...(preset === 'over_shoulder' && c.other ? [c.other] : [])];
	return {targets: who.flatMap(body), keep};
};

const move = (m: string | undefined, P: V3, L: V3, u: number, base: Cam): Cam => {
	switch (m ?? 'push') {
		case 'still': return base;
		case 'pull': return {...base, pos: lerp3(lerp3(P, L, .16), P, u)};
		// a pan comes round onto the subject and ends on them, centred (episode 7's pans drifted off
		// whoever was talking and finished with them at the edge of the frame)
		case 'pan_left': return {...base, pos: add(P, [lerp(.9, -.5, u), 0, 0]), look: add(L, [lerp(.6, 0, u), 0, 0])};
		case 'pan_right': return {...base, pos: add(P, [lerp(-.9, .5, u), 0, 0]), look: add(L, [lerp(-.6, 0, u), 0, 0])};
		case 'crane_up': return {...base, pos: add(P, [0, lerp(-.7, .9, u), 0])};
		case 'crane_down': return {...base, pos: add(P, [0, lerp(.9, -.5, u), 0])};
		case 'orbit': {
			const a = lerp(-.3, .3, u), dx = P[0] - L[0], dz = P[2] - L[2];
			return {...base, pos: [L[0] + dx * Math.cos(a) - dz * Math.sin(a), P[1], L[2] + dx * Math.sin(a) + dz * Math.cos(a)]};
		}
		// a steady push in (a gentler one on a close-up, base.near: pushed in as far, it ended with the top of the head cut off)
		default: return {...base, pos: lerp3(P, L, (base.near ? .12 : .22) * u)};
	}
};

// the presets where someone at the lens is hidden from further off (see Occlude: 1.6 m, .55 in a wide shot)
const CLOSE = ['medium', 'close', 'low', 'two_shot', 'over_shoulder', 'detail'];
const PLACES: Record<string, React.CSSProperties> = {
	top: {left: 0, right: 0, top: 60, display: 'flex', justifyContent: 'center'},
	top_left: {left: 80, top: 60}, top_right: {right: 80, top: 60},
	bottom: {left: 0, right: 0, bottom: 70, display: 'flex', justifyContent: 'center'},
	bottom_left: {left: 80, bottom: 70}, bottom_right: {right: 80, bottom: 70},
	left: {left: 80, top: 360}, right: {right: 80, top: 320}, center: {left: 0, right: 0, top: 380, display: 'flex', justifyContent: 'center'},
};
const fmt = (v: number, d = 0) => v.toLocaleString('en-US', {minimumFractionDigits: d, maximumFractionDigits: d});
// While a big number counts up, show it in round steps ($740,000,000, not $739,999,719).
const roundTo = (v: number, target: number) => { const step = Math.pow(10, Math.max(0, Math.floor(Math.log10(Math.abs(target) || 1)) - 2)); return v === target ? v : Math.round(v / step) * step; };

// The number on a tag or a counter
const figure = (p: PaperSpec, v: number) => {
	// 1.04 (billion) keeps its decimals: '$1' would be wrong
	const to = p.value ?? 0, dec = p.decimals ?? Math.min(2, (String(to).split('.')[1] ?? '').length), n = fmt(dec ? v : roundTo(v, to), dec);
	return (n.startsWith('-') ? '-' + (p.prefix ?? '') + n.slice(1) : (p.prefix ?? '') + n) + (p.suffix ?? '');
};
// How much of the frame a paper takes (px of 1920x1080), from what is written on it: to keep it off the people
// and off the other papers, and inside the frame
const paperSize = (p: PaperSpec): [number, number] => {
	const hand = (text: string | undefined, size: number, width: number): [number, number] => {
		if (!text) return [0, 0];
		const ls = wrap(text, size, width);
		return [Math.max(...ls.map((l) => measure(l, size))) + size * .25, ls.length * size * 1.08];
	};
	switch (p.type) {
		case 'label': { const a = hand(p.text, 64, 820), b = hand(p.sub, 40, 820); return [Math.max(a[0], b[0]) + 88, a[1] + b[1] + 60]; }
		case 'tag': case 'counter': { const b = hand(p.text, 46, 700); return [Math.max(measure(figure(p, p.value ?? 0), 110, 'Anton'), measure(figure(p, p.from ?? 0), 110, 'Anton'), b[0]) + 88, b[1] + 176]; }
		case 'stamp': { const ls = stampLines(p.text ?? 'NO'), z = stampSize(96, ls); return [Math.max(...ls.map((l) => measure(l, z, 'Anton') + l.length * z * .06)) + z * .7, ls.length * z * 1.51 + z * .2 + 40]; }
		case 'sticky': return [632, hand(p.text, 54, 480)[1] + (p.by ? 50 : 0) + 60];
		case 'checklist': return [700, hand(p.text, 50, 600)[1] + (p.items ?? []).reduce((n, it) => n + Math.max(86, hand(it.text, 52, 530)[1]), 0) + 60];
		case 'title': return [1320, 60 + 30 * Math.ceil(measure(p.kicker ?? '', 22, 'Inter') * 2.2 / 1232) + wrap((p.text ?? '').toUpperCase(), 110, 1232, 'Anton').length * 116];
	}
};
// smaller, when there is more on it than the frame holds
const paperFit = (p: PaperSpec): number => { const [w, h] = paperSize(p); return Math.min(1, 1740 / w, 940 / h); };
const paperRect = (where: string, p: PaperSpec): [number, number, number, number] => {
	const W = 1920, H = 1080, k = paperFit(p), [w, h] = paperSize(p).map((x) => x * k);
	const x = ({top_left: 80, left: 80, bottom_left: 80, top_right: W - 80 - w, right: W - 80 - w, bottom_right: W - 80 - w} as Record<string, number>)[where] ?? (W - w) / 2;
	const y = ({top: 60, top_left: 60, top_right: 60, bottom: H - 70 - h, bottom_left: H - 70 - h, bottom_right: H - 70 - h, left: 360, right: 320, center: 380} as Record<string, number>)[where] ?? 60;
	const y0 = Math.max(60, Math.min(y, H - 70 - h));   // (a long one beside the people starts higher up, not off the bottom)
	return [x, y0, x + w, y0 + h];
};
// Where each set shows the story's own words (its sign, wall screen, ticker: centre, width, height), which a
// paper mustn't cover either (one episode's note sat over the trading floor's screen)
type Words = [V3, number, number][];
const WORDS: Record<string, (o: SetOpts) => Words> = {
	office: (o) => o.screen ? [[[4.45, 2.25, -3.3], 1.5, .95]] : [],
	boardroom: () => [[[0, 2.3, -3.3], 3, 1.55]],
	store: () => [[[0, 3.3, -4.38], 6, 1]],
	storefront: () => [[[0, 2.35, -1.93], 5, 1]],
	trading_floor: (o) => [[[0, 3.6, -4.88], 14, .7], ...(o.screen ? [[[0, 2.4, -4.88], 4, 1.4]] as Words : [])],
	keynote: () => [[[0, 2.6, -2.54], 6.6, 3.3]],
	restaurant: () => [[[0, 3.15, -3.37], 3, .8]],
	airport: () => [[[3.2, 2.3, .2], 2.4, .6]],
	bank: () => [[[0, 3.3, -3.38], 3.4, .7]],
	car_lot: () => [[[0, 3.4, -8.45], 5, .8]],
	garage: () => [[[-2.6, 2.75, -3.37], 1.4, .45]],
	newsroom: () => [[[0, 2.55, -3.48], 4.6, 2.2], [[0, 1.22, -3.47], 8.8, .32]],
};
const _pcam = new THREE.PerspectiveCamera(40, 16 / 9, .05, 200), _pv3 = new THREE.Vector3();
// What a paper must not cover over its whole time on screen: the people and the story's props, as the camera
// sees them (a sticky note put in a fixed corner sat on the speaker's head, and over a sign the story needed, in one
// episode; on a figure's torso in earlier ones). Screen boxes, sampled across the paper's time.
// taken: where the papers already up at that time are; two never share a spot.
type Taken = [number, number, number, number];
const placePaper = (p: PaperSpec, shots: ShotSpec[], asked: string, taken: Taken[]): string => {
	const end = p.until ?? p.at + 4, boxes: [number, number, number, number][] = [];
	for (let k = 0; k <= 6; k++) {
		const ts = p.at + .4 + (end - p.at - .4) * k / 6;
		const found = shots.find((sh) => ts >= sh.start && ts < sh.end);
		if (!found) continue;
		const shot = prepare(found), set = SETS[shot.set] ?? SETS.office;
		const {actors, spots, rots, castAll, things} = stage(shot, ts);
		const cam = cameraFor(shot, ts, spots, rots, things, castAll);
		_pcam.fov = cam.fov; _pcam.position.set(...cam.pos); _pcam.lookAt(...cam.look); _pcam.updateMatrixWorld(true); _pcam.updateProjectionMatrix();
		const solid: [V3, V3][] = actors.map((a) => {
			const q = place(shot, a, ts, cam.pos, spots), g = groundAt(set, q.x, q.z);
			return [[q.x - .35, g, q.z - .35], [q.x + .35, g + 1.85, q.z + .35]];
		});
		// (a head counts for more than legs: a note went over the edge of a face rather than over someone's knees)
		for (const a of actors) {
			const q = place(shot, a, ts, cam.pos, spots), y = groundAt(set, q.x, q.z) + 1.42 - (SEATED(poseAt(a, ts)) ? .31 : 0);
			for (let n = 0; n < 4; n++) solid.push([[q.x - .16, y, q.z - .16], [q.x + .16, y + .42, q.z + .16]]);
		}
		for (const [c, w, h] of WORDS[shot.set]?.(shot.opts ?? {}) ?? []) solid.push([[c[0] - w / 2, c[1] - h / 2, c[2] - .05], [c[0] + w / 2, c[1] + h / 2, c[2] + .05]]);
		for (const th of things) { const r = th.size / 2; solid.push([[th.at[0] - r, th.at[1] - r, th.at[2] - r], [th.at[0] + r, th.at[1] + r, th.at[2] + r]]); }
		for (const [lo, hi] of solid) {
			let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity, front = false;
			for (let c = 0; c < 8; c++) {
				_pv3.set(c & 1 ? hi[0] : lo[0], c & 2 ? hi[1] : lo[1], c & 4 ? hi[2] : lo[2]).project(_pcam);
				if (_pv3.z > 1 || _pv3.z < -1) continue;   // behind the camera
				front = true;
				const X = (_pv3.x + 1) / 2 * 1920, Y = (1 - _pv3.y) / 2 * 1080;
				x0 = Math.min(x0, X); x1 = Math.max(x1, X); y0 = Math.min(y0, Y); y1 = Math.max(y1, Y);
			}
			if (front) boxes.push([Math.max(0, x0), Math.max(0, y0), Math.min(1920, x1), Math.min(1080, y1)]);
		}
	}
	const covered = (where: string) => {
		const [a0, b0, a1, b1] = paperRect(where, p);
		const over = (n: number, [x0, y0, x1, y1]: Taken) => n + Math.max(0, Math.min(a1, x1) - Math.max(a0, x0)) * Math.max(0, Math.min(b1, y1) - Math.max(b0, y0));
		return boxes.reduce(over, 0) + taken.reduce(over, 0) * 100;
	};
	let best = asked, least = covered(asked);
	if (least > 0) for (const where of ['top_right', 'top_left', 'bottom_right', 'bottom_left', 'top', 'bottom', 'right', 'left']) {
		const c = covered(where);
		if (c < least) { best = where; least = c; }
	}
	return best;
};

// Where every paper of the segment goes and when it comes up, worked out once for the whole segment: in one place
// from start to end (found from the angle on screen, a label at the top jumped to the corner and back at the cuts).
type Laid = {where: string; at: number}[];
const _laid = new Map<string, Laid>();
const CLOSE_UP = ['close', 'medium', 'low', 'detail'];
const layPapers = (all: PaperSpec[], shots: ShotSpec[]): Laid => {
	const key = JSON.stringify([all, shots.map((s) => [s.start, s.end, s.set, s.camera, s.actors])]), got = _laid.get(key);
	if (got) return got;
	const out: Laid = [], end = (q: PaperSpec) => q.until ?? Infinity;
	for (const i of all.map((_, k) => k).sort((a, b) => all[a].at - all[b].at || a - b)) {
		const p = all[i];
		// In close and medium shots the top centre is someone's head: move top-centre paper to the corner.
		// The centre of a scene is where the people are: a stamp or card put there covers a face, so it goes to a corner.
		const closeShot = shots.some((s) => s.start < end(p) && s.end > p.at && CLOSE_UP.includes(s.camera?.preset ?? ''));
		const asked = p.place ?? 'top', first = asked === 'center' ? (p.type === 'stamp' ? 'top_right' : 'bottom_right') : asked === 'top' && closeShot ? 'top_right' : asked;
		// (one that is about to go is not in the way: this one waits for it)
		const up = all.map((q, k) => ({q, l: out[k]})).filter(({q, l}) => l && end(q) + .3 > p.at);
		const taken = up.filter(({q}) => end(q) > p.at + .5).map(({q, l}) => paperRect(l.where, q));
		const where = p.type === 'title' ? first : placePaper(p, shots, first, taken);
		// a paper in the same place as one still going out waits for it (one episode's '$0' tag came up
		// under the fading place label), unless it would never be seen: both up till the same
		// moment, the second one never came up at all
		const at = Math.max(p.at, ...up.filter(({q, l}) => l.where === where && end(q) + .3 < end(p) - 1).map(({q}) => end(q) + .3));
		out[i] = {where, at};
	}
	_laid.set(key, out);
	return out;
};

const Paper: React.FC<{p: PaperSpec; t: number; i: number; where: string; at: number}> = ({p, t, i, where, at}) => {
	const u = t - at;
	if (u < 0 || (p.until !== undefined && t > p.until + .3)) return null;
	const out = p.until !== undefined ? clamp(1 - (t - p.until) / .3) : 1;
	const rot = p.rot ?? [-2, 2, -1, 3, -3][i % 5];
	const py = paperRect(where, p)[1], k = paperFit(p), place = PLACES[where] ?? PLACES.top;
	const box: React.CSSProperties = {position: 'absolute', opacity: out, ...place, ...(where === 'left' || where === 'right' ? {top: py} : {}),
		...(k < 1 ? {transform: `scale(${k})`, transformOrigin: `${place.display ? 'center' : where.includes('right') ? 'right' : 'left'} ${where.includes('bottom') ? 'bottom' : 'top'}`} : {})};
	let inner: React.ReactNode = null;
	if (p.type === 'label') inner = (
		<PaperCard u={u} rot={rot} seed={i + 3}><Hand u={u - .25} size={64} width={820}>{p.text}</Hand>{p.sub ? <Hand u={u - .7} size={40} color="#5a4a2a" width={820}>{p.sub}</Hand> : null}</PaperCard>);
	else if (p.type === 'tag' || p.type === 'counter') {
		const from = p.from ?? 0, to = p.value ?? 0;
		const v = from + (to - from) * ease(u / (p.type === 'counter' && p.until ? Math.max(.5, p.until - at - 1.3) : 1.8));   // (a counter runs while it's up, and stops a second before it goes)
		inner = (
			<PaperCard u={u} rot={rot} seed={i + 5}>
				<div style={{fontFamily: 'Anton', fontSize: 110, color: '#1d1b19', textAlign: 'center', lineHeight: 1.05}}>{figure(p, v)}</div>
				{p.text ? <Hand u={u - .4} size={46} width={700} style={{textAlign: 'center'}}>{p.text}</Hand> : null}
			</PaperCard>);
	} else if (p.type === 'stamp') inner = <Stamp u={u} size={96} rot={p.rot ?? -12} text={p.text ?? 'NO'} />;
	else if (p.type === 'sticky') inner = (
		<Sticky u={u} w={560} rot={rot}><Hand u={u - .2} size={54} dur={1} width={480}>{p.text}</Hand>
			{p.by ? <div style={{fontFamily: 'Caveat', fontSize: 32, color: '#5a4a2a', marginTop: 10, opacity: clamp((u - 1) / .4)}}>&mdash; {p.by}</div> : null}</Sticky>);
	else if (p.type === 'checklist') inner = <Checklist u={u} t={t} items={p.items ?? []} rot={rot} title={p.text} />;
	else if (p.type === 'title') inner = (
		<PaperCard u={u} w={1320} rot={p.rot ?? -1} seed={21}>
			<div style={{fontFamily: 'Inter', fontWeight: 700, letterSpacing: '.4em', fontSize: 22, color: '#c1272d', textTransform: 'uppercase', textAlign: 'center'}}>{p.kicker ?? ''}</div>
			<div style={{fontFamily: 'Anton', fontSize: 110, color: '#1d1b19', textTransform: 'uppercase', textAlign: 'center', lineHeight: 1.05}}>{p.text}</div>
		</PaperCard>);
	return <div style={box}>{inner}</div>;
};

// where the cast stand and walk over a shot's whole beat, every quarter second
const BEATS = new WeakMap<ShotSpec, V2[]>();
const beatSpots = (shot: ShotSpec, actors: ActorSpec[]): V2[] => {
	const hit = BEATS.get(shot);
	if (hit) return hit;
	const [from, to] = shot.beat ?? [shot.start, shot.end], n = Math.max(24, Math.ceil((to - from) / .25));
	const out = actors.flatMap((a) => Array.from({length: n + 1}, (_, i) => { const q = place(shot, a, from + (to - from) * i / n, null, {}); return [q.x, q.z] as V2; }));
	BEATS.set(shot, out);
	return out;
};
// a beat's keyframed options (lights going out, cash stacking up) count from the start of the beat
const fromBeat = (o: SetOpts, t0: number): SetOpts => {
	const at = (v: number | [number, number][] | undefined) => Array.isArray(v) ? v.map(([s, x]) => [s + t0, x] as [number, number]) : v;
	return o.lit === undefined && o.stacks === undefined ? o : {...o, lit: at(o.lit), stacks: at(o.stacks)};
};

// Everything about one shot that does not change from frame to frame: who stands where, the props,
// and where the camera goes over the whole of it.
const stage = (shot: ShotSpec, t: number) => {
	const set = SETS[shot.set] ?? SETS.office;
	// In a two-shot or over the shoulder the pair talk to each other: unless the script turns them
	// elsewhere, they face each other (or the camera, over the shoulder, sees the back of the head).
	const pc = shot.camera ?? {}, pair = (pc.preset === 'two_shot' || pc.preset === 'over_shoulder') && pc.subject && pc.other ? [pc.subject, pc.other] : null;
	const actors = (shot.actors ?? []).map((a) => pair && a.face === undefined && !a.walk && pair.includes(a.id) ? {...a, face: pair[0] === a.id ? pair[1] : pair[0]} : a);
	// positions without facing first (facing depends on others and on the camera)
	const spots: Record<string, [number, number]> = {};
	for (const a of actors) { const p = place(shot, a, t, null, {}); spots[a.id] = [p.x, p.z]; }
	const rots: Record<string, number> = {};
	// the facing the camera is set from is where someone ends up facing once settled, not where they
	// face mid-turn: a camera set in front of someone turning would swing round with them
	for (const a of actors) rots[a.id] = place(shot, a.face === 'camera' ? {...a, face: undefined} : a, a.walk ? Math.max(t, a.walk.end + .6) : t, null, spots).rot;
	// everywhere the cast are over the whole shot (for the camera), and over the whole beat (the extras and the
	// big props keep clear of all of it, the same in each of its angles)
	const castBeat = beatSpots(shot, actors);
	const castAll: V2[] = actors.flatMap((a) => Array.from({length: 25}, (_, i) => { const q = place(shot, a, shot.start + (shot.end - shot.start) * i / 24, null, {}); return [q.x, q.z] as V2; }));
	// the props, where they stand (by a mark or at a spot), and where a detail shot looks at each
	const onTables = new Map<string, number>();
	const props = (shot.props ?? []).map((p) => {
		const mk = p.at ? (set.marks[p.at] ?? set.marks.center) : null;
		// (something tall, a sign or an easel, goes beside the mark when the script didn't say where: half
		// a metre in front of it, its post stood across whoever was on it, episode 7's storefront)
		const tall = (PROP_FRAME[p.type]?.[1] ?? .6) * (p.scale ?? 1) >= 1 && p.dx === undefined && p.dz === undefined && p.y === undefined;
		let pos: [number, number] = p.pos ?? (mk ? (tall ? [mk[0] + (mk[0] > 0 ? -1 : 1) * 1.1, mk[1] - .2] : [mk[0] + (p.dx ?? 0), mk[1] + (p.dz ?? .5)]) : [0, 0]);
		// a laptop at the desk of someone typing is under their hands (they sit off the desk's middle: it stood beside them, and they typed on air)
		// (dx 0 is the prompt's own example, not a place of its own; and where they type, not where they are now: the
		// laptop slid along the desk with someone getting up from it)
		const typist = p.type === 'laptop' && p.at && !p.dx && !p.pos ? actors.find((a) => a.mark === p.at && !a.walk && a.poses?.some(([, q]) => q === 'type')) : undefined;
		if (typist) {
			const from = typist.poses!.find(([, q]) => q === 'type')![0], at = place(shot, typist, from + .7, null, {});
			pos = [at.x, pos[1]]; p = {...p, rot: p.rot ?? at.rot + Math.PI};   // (its screen to them, not to the camera)
		}
		// on whatever is under it (a desk, a table, the floor), not where the script guessed: never in the
		// air, never sunk into the furniture. Up high (a shelf) as told. Something that belongs on a table
		// (or that the script put at table height) and has none under it goes on the nearest one in reach,
		// not on the floor beside it.
		const g = groundAt(set, pos[0], pos[1]);
		if (p.y !== undefined && p.y > 1.25 + g) return {...p, pos, y: p.y};
		const under = surfaceAt(PLANS[shot.set], pos[0], pos[1]);
		if (under !== null) return {...p, pos: onTable(PLANS[shot.set], pos, p.type, onTables), y: under};
		const top = (p.y !== undefined && p.y > .25 + g) || TABLETOP.has(p.type) ? nearestTop(PLANS[shot.set], pos[0], pos[1]) : null;
		if (top) { pos = onTable(PLANS[shot.set], [top[0], top[1]], p.type, onTables); return {...p, pos, y: top[2]}; }
		// something big on the floor (boxes, a cart, a server rack) is never where someone stands or walks:
		// it moves aside to the nearest clear spot (not into the furniture), not into them
		const size = (PROP_FRAME[p.type]?.[1] ?? .6) * (p.scale ?? 1), r = size / 2 + .3, room = PLANS[shot.set];
		// (out of doors it may go beyond where people walk: a plane by the terminal's window goes out on the apron)
		const plan = room && !set.bounds ? {...room, bounds: [-99, 99, -99, 99] as Plan['bounds']} : room;
		const free = (q: V2) => castBeat.every((c) => Math.hypot(c[0] - q[0], c[1] - q[1]) >= r);
		// (a car or a plane is as long as it is measured: kept only .6 m clear, its wing stood through the plane parked there)
		const long = p.type === 'car' || p.type === 'plane';
		const inFurniture = (q: V2, body = Math.min(size / 2, .6)) => !!plan && !clearAt(plan, q[0], q[1], [], body);
		if (!TABLETOP.has(p.type) && (!free(pos) || inFurniture(pos, long ? size * .55 : undefined))) {   // (nor half inside a shelf: episode 7's box)
			search: for (const body of [...(long ? [size * .55] : []), Math.min(size / 2, .6)]) for (let d = .1; d <= 3 + size / 2; d += .1) for (let k = 0; k < 24; k++) {
				const q: V2 = [pos[0] + Math.cos(k / 24 * Math.PI * 2) * d, pos[1] + Math.sin(k / 24 * Math.PI * 2) * d];
				if (free(q) && !inFurniture(q, body)) { pos = q; break search; }
			}
		}
		return {...p, pos, y: groundAt(set, pos[0], pos[1])};
	});
	// the big things standing on the floor, which the extras walk round as they do the cast (episode 7
	// had a technician walk through a server rack): the middle and the corners of each
	const floorProps: V2[] = props.filter((p) => !TABLETOP.has(p.type) && (p.y ?? 0) - groundAt(set, p.pos[0], p.pos[1]) < .2).flatMap((p) => {
		const h = (PROP_FRAME[p.type]?.[1] ?? .6) * (p.scale ?? 1) / 2;
		return [[0, 0], [-h, -h], [h, -h], [-h, h], [h, h]].map(([dx, dz]) => [p.pos[0] + dx, p.pos[1] + dz] as V2);
	});
	const things = props.map((p) => { const [cy, size] = PROP_FRAME[p.type] ?? [.3, .6], k = p.scale ?? 1; return {at: [p.pos[0], (p.y ?? 0) + cy * k, p.pos[1]] as V3, size: size * k, base: p.y ?? 0, front: FACED.has(p.type) ? p.rot ?? 0 : undefined}; });
	// where the camera goes over the whole shot (what to hide is decided once for all of it)
	const camSamples = [...[0, .25, .5, .75, .999].map((f) => cameraFor(shot, shot.start + f * (shot.end - shot.start), spots, rots, things, castAll))];
	return {actors, spots, rots, castAll, castBeat, props, floorProps, things, camSamples};
};

export const Segment: React.FC<SegmentProps> = ({cast, shots, paper = [], enter = false, exit = false, look = {}, shadows = true, dof = true}) => {
	const frame = useCurrentFrame();
	const {fps} = useVideoConfig();
	const fonts = useFonts();
	const t = frame / fps;
	const found = shots.find((s) => t >= s.start && t < s.end) ?? shots[shots.length - 1];
	if (!found || !fonts) return null;
	const shot = prepare(found);
	const set = SETS[shot.set] ?? SETS.office;
	const Scene = set.C;
	const {actors, spots, rots, castAll, castBeat, props, floorProps, things, camSamples: path} = stage(shot, t);
	const cam = cameraFor(shot, t, spots, rots, things, castAll);
	// (and whatever this very frame's camera would be right up against)
	const own: OccCfg[] = [...occFor(shot), {cams: [cam], targets: [], keep: occFor(shot)[0].keep, lens: shot.camera?.preset === 'detail' ? .15 : .55, keepProp: occFor(shot)[0].keepProp}];
	// what is hidden because it blocks the camera is decided for every shot in this place together: hidden
	// in one angle and back in the next, a cup on a desk seemed to pop in from nowhere at each cut (one
	// episode's office). (People and the story's props are still judged shot by shot, and an
	// insert's close look, which clears everything in front of its prop, stays its own.)
	const others = othersFor(shots, found);
	// shallow focus on the shots that look at someone (or something): sharp on them, the room behind soft
	const BLUR: Record<string, number> = {medium: .8, close: 1, low: .8, over_shoulder: 1, two_shot: .55, detail: .6};
	const blur = dof ? BLUR[shot.camera?.preset ?? 'wide'] ?? 0 : 0;
	const focus = Math.hypot(cam.pos[0] - cam.look[0], cam.pos[1] - cam.look[1], cam.pos[2] - cam.look[2]);
	// Whip pans where the place changes (between shots in different sets, and into or out of
	// the segment): the picture streaks sideways and blurs for ~0.2 s either side of the cut.
	const W = .22, idx = shots.indexOf(found);   // (found, not its prepared copy: that is never in the list, and every shot whipped in)
	const prevSet = idx > 0 ? shots[idx - 1].set : null, nextSet = idx + 1 < shots.length ? shots[idx + 1].set : null;
	const into = (idx === 0 ? enter : (prevSet !== shot.set && !shot.cut_in) || shot.whip_in) ? clamp(1 - (t - shot.start) / W) : 0;
	const outof = (idx === shots.length - 1 ? exit : (nextSet !== shot.set && !shots[idx + 1]?.cut_in) || shots[idx + 1]?.whip_in) ? clamp(1 - (shot.end - t) / W) : 0;
	const whip = Math.pow(into, 2) * -1 + Math.pow(outof, 2);
	const papers = [...paper, ...(shot.paper ?? [])], laid = layPapers(papers, shots);
	return (
		<AbsoluteFill style={{background: '#101420', transform: `translateX(${whip * -260}px) scale(${1 + Math.abs(whip) * .06})`, filter: [look.grade, whip ? `blur(${Math.abs(whip) * 22}px)` : ''].filter(Boolean).join(' ') || undefined}}>
			<ThreeCanvas width={1920} height={1080} dpr={1} shadows={shadows ? "soft" : false} gl={{antialias: true, toneMapping: THREE.ACESFilmicToneMapping, outputColorSpace: THREE.SRGBColorSpace}}>
				<Rig cam={cam} />
				{/* (the segment's own clock: counted from each shot, everything that moves in the place, a crane, a
				    conveyor, a taxiing plane, jumped back to its start at every cut) */}
				<Scene o={{...fromBeat(shot.opts ?? {}, (shot.beat ?? [shot.start])[0]), area: framing(shot).area}} t={t} />
				{look.tint ? <hemisphereLight args={[look.tint, look.tint, look.tintK ?? .25]} /> : null}
				{props.map((p, i) => <group key={`p${i}`} userData={{propIdx: i}}><Prop p={p} t={t} /></group>)}
				{actors.filter((a) => cast[a.id]).map((a, i) => {
					const p = place(shot, a, t, cam.pos, spots);
					// ("walk" without going anywhere would be walking on the spot)
					const poses = (a.poses?.length ? a.poses : [[shot.start, 'stand']] as [number, Pose][]).map(([at, ps]) => [at, ps === 'walk' ? 'stand' : ps] as [number, Pose]);
					let k = 0; while (k + 1 < poses.length && t >= poses[k + 1][0]) k++;
					// a walk blends in from the pose before it and out into the pose after it
					const wk = a.walk, arrived = !!wk && !p.walking && t >= wk.end && poses[k][0] <= wk.end;
					// on a seat that is all there is, they sit whatever the script says
					const told = poses[k][1], pose: Pose = p.walking ? 'walk' : p.only && !SEATED(told) ? 'sit' : told;
					const from: Pose = p.walking ? poses[k][1] : arrived ? 'walk' : p.only ? pose : k ? poses[k - 1][1] : pose;
					// sitting where the set has no seat: a chair is brought for them (nobody sits on air)
					const chair = !p.walking && SEATED(pose) && !p.seat;
					const since = p.walking ? t - wk!.start : arrived ? t - wk!.end : t - poses[k][0];
					const laughing = !!a.laugh && t >= a.laugh[0] && t < a.laugh[1];
					const subject = shot.camera?.subject === a.id || actors.length === 1;
					// what they hold is in the hand their poses leave free, all beat long (a case went up to the ear with the phone)
					const left = !!a.holds && poses.some(([, q]) => (a.holds === 'briefcase' ? RIGHT_BUSY : AT_FACE).includes(q) && !(a.holds === 'phone' && q === 'phone'));
					return <group key={a.id} userData={{person: a.id}}><LowPerson look={cast[a.id]} pose={pose} from={from} blend={Math.min(1, Math.max(0, since / .6))} since={since}
						t={t + i * 1.3} pos={[p.x, groundAt(set, p.x, p.z), p.z]} rotY={p.rot} laughing={laughing} gesture={subject ? .9 : .5} phase={i * 2.3 + 0.7} holds={a.holds} left={left} />{chair ? <Chair p={[p.x, groundAt(set, p.x, p.z), p.z]} r={p.rot} /> : null}</group>;
				})}
				<group userData={{person: '_extras'}}><Extras set={shot.set} t={t} cast={[...castBeat, ...floorProps]} plan={PLANS[shot.set]} lens={{at: path.map((c) => c.pos), from: shot.start, to: shot.end, near: CLOSE.includes(shot.camera?.preset ?? 'wide') ? 1.9 : .85}} /></group>
				<Occlude own={own} others={others} />
				{blur ? <Dof focus={focus} blur={blur} /> : null}
			</ThreeCanvas>
			<div style={{position: 'absolute', inset: 0, background: `radial-gradient(ellipse at center, transparent 55%, ${look.vignette ?? 'rgba(0,0,0,.42)'} 100%)`}} />
			{papers.map((p, i) => <Paper key={i} p={p} t={t} i={i} where={laid[i].where} at={laid[i].at} />)}
		</AbsoluteFill>
	);
};
