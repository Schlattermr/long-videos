import React from 'react';
import {AbsoluteFill, continueRender, delayRender} from 'remotion';
import {ThreeCanvas} from '@remotion/three';
import {useThree} from '@react-three/fiber';
import {SETS, groundAt} from './lowpoly/Sets';
import {Plan, Rect, V2, clearAt, collect, reachable, route} from './lowpoly/Floor';

// Not part of any video. Draws one set, takes its floor plan (where the furniture stands) and prints it
// to the browser log for floorplan.mjs to keep in floorplan.json; the picture is the plan from above
// with every mark and the walk between every two marks, and lists what is wrong: a mark inside
// furniture that is not a seat, a walk with no way round.
const Probe: React.FC<{set: string; done: (p: Plan) => void}> = ({set, done}) => {
	const {scene} = useThree();
	React.useLayoutEffect(() => {
		const S = SETS[set];
		// the room: the camera's limits and a little more (the walls are in the plan as furniture), and
		// every mark with room round it
		const b = S.bounds ?? [-6, 6, -4, 7], ms = Object.values(S.marks);
		const bounds: Rect = [Math.min(b[0] - .5, ...ms.map((m) => m[0] - .8)), Math.max(b[1] + .5, ...ms.map((m) => m[0] + .8)),
			Math.min(b[2] - .5, ...ms.map((m) => m[1] - .8)), Math.max(b[3] + .5, ...ms.map((m) => m[1] + .8))];
		const plan: Plan = {bounds, ...collect(scene, (x, z) => groundAt(S, x, z), ms.map((m) => [m[0], m[1]] as V2))};
		// which marks can be walked between: marks in one island reach each other, no walk between islands
		const names = Object.keys(S.marks), island: Record<string, number> = {};
		names.forEach((n, i) => { island[n] = i; });
		for (const a of names) for (const b of names) if (island[a] !== island[b]) {
			const p = S.marks[a], q = S.marks[b];
			if (reachable(plan, [p[0], p[1]], [q[0], q[1]])) { const from = island[b], to = island[a]; for (const n of names) if (island[n] === from) island[n] = to; }
		}
		console.log('FLOORPLAN ' + JSON.stringify({set, ...plan, island}));
		done(plan);
	}, [scene, set, done]);
	return null;
};

export const FloorPlan: React.FC<{set: string}> = ({set}) => {
	const [plan, setPlan] = React.useState<Plan | null>(null);
	const [h] = React.useState(() => delayRender('floor plan'));
	React.useEffect(() => { if (plan) continueRender(h); }, [plan, h]);
	const S = SETS[set];
	const marks = Object.entries(S.marks);
	const notes: string[] = [];
	const walks: {p: V2[]; ok: boolean}[] = [];
	if (plan) {
		for (const [name, m] of marks) if (!clearAt(plan, m[0], m[1], [], .2) && S.seats?.[name] === undefined) notes.push(`${name} [${m[0]}, ${m[1]}] is in furniture`);
		for (const [name, st] of Object.entries(S.seats ?? {})) if (st && !clearAt(plan, st[0], st[1], [], .2)) notes.push(`${name}'s standing spot [${st}] is in furniture`);
		for (let i = 0; i < marks.length; i++) for (let j = i + 1; j < marks.length; j++) {
			const a: V2 = [marks[i][1][0], marks[i][1][1]], b: V2 = [marks[j][1][0], marks[j][1][1]];
			const p = route(plan, a, b);
			// a route is fine when every step between its ends (out of a seat, into one) is clear
			let ok = p.length > 2 || clearAt(plan, a[0], a[1], [], .2) && clearAt(plan, b[0], b[1], [], .2);
			for (let k = 1; k < p.length - 2 && ok; k++) { const n = 20; for (let s = 0; s <= n && ok; s++) ok = clearAt(plan, p[k][0] + (p[k + 1][0] - p[k][0]) * s / n, p[k][1] + (p[k + 1][1] - p[k][1]) * s / n, [], .24); }
			if (!ok) notes.push(`no clear way ${marks[i][0]} -> ${marks[j][0]}`);
			walks.push({p, ok});
		}
	}
	const B = plan?.bounds ?? [-6, 6, -4, 7] as Rect;
	const k = Math.min(1200 / (B[1] - B[0]), 1000 / (B[3] - B[2]));
	const X = (x: number) => 700 + (x - B[0]) * k, Z = (z: number) => 40 + (z - B[2]) * k;
	return (
		<AbsoluteFill style={{background: '#000'}}>
			<ThreeCanvas width={1920} height={1080}>
				<S.C o={{}} t={0} />
				<Probe set={set} done={setPlan} />
			</ThreeCanvas>
			<AbsoluteFill style={{background: '#111'}}>
				<svg width={1920} height={1080}>
					<rect x={X(B[0])} y={Z(B[2])} width={(B[1] - B[0]) * k} height={(B[3] - B[2]) * k} fill="#1d2230" stroke="#556" />
					{plan?.boxes.map((r, i) => <rect key={i} x={X(r[0])} y={Z(r[2])} width={Math.max(1, (r[1] - r[0]) * k)} height={Math.max(1, (r[3] - r[2]) * k)} fill="#8a6a4a88" stroke="#c9a27a" strokeWidth={1} />)}
					{walks.map((w, i) => <polyline key={i} points={w.p.map((q) => `${X(q[0])},${Z(q[1])}`).join(' ')} fill="none" stroke={w.ok ? '#4fc3f7' : '#ff3030'} strokeWidth={w.ok ? 1.5 : 4} opacity={.8} />)}
					{marks.map(([name, m]) => <g key={name}>
						<circle cx={X(m[0])} cy={Z(m[1])} r={.25 * k} fill={S.seats?.[name] !== undefined ? '#3a6ad0' : '#2ea043'} opacity={.9} />
						<line x1={X(m[0])} y1={Z(m[1])} x2={X(m[0] + Math.sin(m[2]) * .4)} y2={Z(m[1] + Math.cos(m[2]) * .4)} stroke="#fff" strokeWidth={2} />
						<text x={X(m[0]) + 8} y={Z(m[1]) - 8} fill="#fff" fontSize={18} fontFamily="monospace">{name}</text>
					</g>)}
				</svg>
				<div style={{position: 'absolute', left: 30, top: 30, width: 640, color: '#fff', font: '24px monospace', whiteSpace: 'pre-wrap'}}>
					{`${set}\n${plan ? plan.boxes.length : '?'} pieces of furniture\n${notes.length} problems\n\n${notes.join('\n')}`}
				</div>
			</AbsoluteFill>
		</AbsoluteFill>
	);
};
