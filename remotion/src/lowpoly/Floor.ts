import * as THREE from 'three';

// The floor plan of a set: where furniture stands (as rectangles on the floor) and the room's extent.
// Taken from the set's own meshes (see FloorPlan.tsx, floorplan.mjs) and kept in floorplan.json, so
// walks can go round furniture instead of through it.
export type Rect = [number, number, number, number];   // x0, x1, z0, z1
// tops: the surfaces things can be put on (a desk, a table, a counter): [x0, x1, z0, z1, height]
export type Plan = {bounds: Rect; boxes: Rect[]; tops?: [number, number, number, number, number][]};
export type V2 = [number, number];

// The furniture in a rendered set: every mesh standing on the floor up to body height. Not floors, rugs,
// stages or pavements (low and wide: walked on), ceilings and lights (high), whole rooms and skies (wide
// both ways), shells round the place people stand (a jet's cabin: around two or more of its marks), or
// things too thin to bump into.
export const collect = (root: THREE.Object3D, ground: (x: number, z: number) => number = () => 0, marks: V2[] = []): {boxes: Rect[]; tops: [number, number, number, number, number][]} => {
	root.updateMatrixWorld(true);
	const out: Rect[] = [];
	const tops: [number, number, number, number, number][] = [];
	const size = new THREE.Vector3();
	root.traverse((o) => {
		const m = o as THREE.Mesh;
		if (!m.isMesh || !m.geometry) return;
		if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
		const b = m.geometry.boundingBox!.clone().applyMatrix4(m.matrixWorld);
		b.getSize(size);
		const g = ground((b.min.x + b.max.x) / 2, (b.min.z + b.max.z) / 2);
		if (b.max.y < .12 + g || b.min.y > 1.2 + g) return;
		if (size.x > 3.5 && size.z > 3.5) return;
		if (b.max.y < .25 + g && size.x > 1.5 && size.z > 1.5) return;
		if (size.x < .03 && size.z < .03) return;
		if (size.x > 1.6 && size.z > 1.6 && marks.filter(([x, z]) => x > b.min.x + .3 && x < b.max.x - .3 && z > b.min.z + .3 && z < b.max.z - .3).length >= 2) return;
		const r = (v: number) => Math.round(v * 100) / 100;
		out.push([r(b.min.x), r(b.max.x), r(b.min.z), r(b.max.z)]);
		// a surface within reach, big enough to put something on
		if (b.max.y >= .25 + g && b.max.y <= 1.25 + g && size.x >= .2 && size.z >= .2) tops.push([r(b.min.x), r(b.max.x), r(b.min.z), r(b.max.z), r(b.max.y)]);
	});
	// the same box twice (parts of one thing) once; boxes inside another dropped
	const keep = out.filter((a, i) => !out.some((b, j) => j !== i && b[0] <= a[0] && b[1] >= a[1] && b[2] <= a[2] && b[3] >= a[3] && (j < i || b.some((v, k) => v !== a[k]))));
	return {boxes: keep, tops};
};
// the height of the surface at a spot (the highest one there: papers on a desk, not the desk under them), if any
export const surfaceAt = (plan: Plan | undefined, x: number, z: number): number | null => {
	let y: number | null = null;
	for (const t of plan?.tops ?? []) if (x > t[0] + .03 && x < t[1] - .03 && z > t[2] + .03 && z < t[3] - .03 && (y === null || t[4] > y)) y = t[4];
	return y;
};

// the nearest spot on a surface within reach of a spot (a prop the script set on "the table" just off
// its edge): [x, z, height], a little in from the edge. A table, a desk, a counter: not a chair's seat
export const nearestTop = (plan: Plan | undefined, x: number, z: number, reach = 1.2): [number, number, number] | null => {
	let best: [number, number, number] | null = null, bd = reach;
	for (const t of plan?.tops ?? []) {
		const m = Math.min(.12, (t[1] - t[0]) / 2 - .01, (t[3] - t[2]) / 2 - .01);
		const qx = Math.min(t[1] - m, Math.max(t[0] + m, x)), qz = Math.min(t[3] - m, Math.max(t[2] + m, z)), d = Math.hypot(qx - x, qz - z);
		if (t[1] - t[0] >= .3 && t[3] - t[2] >= .3 && Math.max(t[1] - t[0], t[3] - t[2]) >= .6 && (d < bd - .01 || (best && Math.abs(d - bd) <= .01 && t[4] > best[2]))) { best = [qx, qz, surfaceAt(plan, qx, qz) ?? t[4]]; bd = d; }
	}
	return best;
};

const BODY = .25;     // how close a walker's middle comes to furniture (half a body, and a little)
const PERSON = .62;   // ... and to someone standing still
const CELL = .1;

const gap = (r: Rect, x: number, z: number) => Math.hypot(Math.max(r[0] - x, 0, x - r[1]), Math.max(r[2] - z, 0, z - r[3]));
export const clearAt = (plan: Plan, x: number, z: number, others: V2[] = [], body = BODY) =>
	x > plan.bounds[0] + body && x < plan.bounds[1] - body && z > plan.bounds[2] + body && z < plan.bounds[3] - body &&
	plan.boxes.every((r) => gap(r, x, z) >= body) && others.every((o) => Math.hypot(o[0] - x, o[1] - z) >= PERSON);
export const clearLine = (plan: Plan, a: V2, b: V2, others: V2[] = [], body = BODY) => {
	const n = Math.max(1, Math.ceil(Math.hypot(b[0] - a[0], b[1] - a[1]) / .04));
	for (let i = 0; i <= n; i++) if (!clearAt(plan, a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n, others, body)) return false;
	return true;
};
// the nearest point someone can stand clear of everything (a seat's own spot is inside its chair)
// (from a spot clear of furniture, only by a step clear of furniture too: someone standing close by
// moves the start aside, never through the table next to it)
export const nearestClear = (plan: Plan, p: V2, others: V2[] = []): V2 | null => {
	if (clearAt(plan, p[0], p[1], others)) return p;
	const free = clearAt(plan, p[0], p[1], [], .2);
	for (let d = .05; d <= 3; d += .05) for (let a = 0; a < 48; a++) {
		const q: V2 = [p[0] + Math.cos(a / 48 * Math.PI * 2) * d, p[1] + Math.sin(a / 48 * Math.PI * 2) * d];
		if (clearAt(plan, q[0], q[1], others) && (!free || clearLine(plan, p, q, [], .2))) return q;
	}
	return null;
};

const cache = new Map<string, V2[] | null>();
// The way from a to b round the furniture and anyone standing still: the shortest path on a 10 cm grid,
// pulled straight wherever the straight line is clear. Out of a seat and into one by the nearest clear
// step. If there is no way (or no plan), straight there (the script check keeps such walks out: islands).
// (no way round the people: round the ones along the way, not those by either end (only the timing
// can keep clear of them); else round the furniture alone, close by them, never through a table)
export const route = (plan: Plan | undefined, a: V2, b: V2, others: V2[] = []): V2[] => {
	if (!plan) return [a, b];
	const mid = others.filter((o) => Math.hypot(o[0] - a[0], o[1] - a[1]) > .75 && Math.hypot(o[0] - b[0], o[1] - b[1]) > .75);
	return find(plan, a, b, others) ?? (mid.length < others.length ? find(plan, a, b, mid) : null) ?? (others.length ? find(plan, a, b, []) : null) ?? [a, b];
};
// whether there is a way at all
export const reachable = (plan: Plan, a: V2, b: V2, others: V2[] = []) => !!find(plan, a, b, others);
const find = (plan: Plan, a: V2, b: V2, others: V2[]): V2[] | null => {
	const key = JSON.stringify([plan.bounds, plan.boxes.length, a, b, others]);
	const hit = cache.get(key);
	if (hit !== undefined) return hit;
	const done = (p: V2[] | null) => { cache.set(key, p); return p; };
	// (out of a seat and into one by the nearest step clear of the furniture, even if close by someone:
	// a step clear of them, farther off, would go through the table)
	const step = (p: V2) => {
		const q = nearestClear(plan, p, others), r = clearAt(plan, p[0], p[1], [], .2) ? null : nearestClear(plan, p, []);
		return q && r && Math.hypot(q[0] - p[0], q[1] - p[1]) > Math.hypot(r[0] - p[0], r[1] - p[1]) + .3 ? r : q;
	};
	const a1 = step(a), b1 = step(b);
	if (!a1 || !b1) return done(null);
	const [x0, , z0] = plan.bounds;
	const W = Math.ceil((plan.bounds[1] - x0) / CELL) + 1, H = Math.ceil((plan.bounds[3] - z0) / CELL) + 1;
	const ix = (p: V2) => Math.min(W - 1, Math.max(0, Math.round((p[0] - x0) / CELL))) + W * Math.min(H - 1, Math.max(0, Math.round((p[1] - z0) / CELL)));
	const pt = (i: number): V2 => [x0 + (i % W) * CELL, z0 + Math.floor(i / W) * CELL];
	const free = new Int8Array(W * H).fill(-1);
	const ok = (i: number) => { if (free[i] < 0) free[i] = clearAt(plan, ...pt(i), others) ? 1 : 0; return free[i] === 1; };
	const s = ix(a1), g = ix(b1);
	let path: V2[] | null = null;
	if (clearLine(plan, a1, b1, others)) path = [a1, b1];
	else {
		// A*, 8 ways, no cutting corners
		const cost = new Float64Array(W * H).fill(Infinity), from = new Int32Array(W * H).fill(-1);
		const open: [number, number][] = [];   // [estimate, cell] as a binary heap
		const push = (e: number, c: number) => { open.push([e, c]); let i = open.length - 1; while (i) { const p = (i - 1) >> 1; if (open[p][0] <= open[i][0]) break; [open[p], open[i]] = [open[i], open[p]]; i = p; } };
		const pop = () => { const top = open[0], last = open.pop()!; if (open.length) { open[0] = last; let i = 0; for (;;) { const l = 2 * i + 1, r = l + 1; let m = i; if (l < open.length && open[l][0] < open[m][0]) m = l; if (r < open.length && open[r][0] < open[m][0]) m = r; if (m === i) break; [open[m], open[i]] = [open[i], open[m]]; i = m; } } return top; };
		const hEst = (c: number) => { const p = pt(c), q = pt(g); return Math.hypot(p[0] - q[0], p[1] - q[1]); };
		cost[s] = 0; push(hEst(s), s);
		free[s] = 1; free[g] = 1;
		while (open.length) {
			const [, c] = pop();
			if (c === g) break;
			const cx = c % W, cz = Math.floor(c / W);
			for (let dz = -1; dz <= 1; dz++) for (let dx = -1; dx <= 1; dx++) {
				if (!dx && !dz) continue;
				const nx = cx + dx, nz = cz + dz;
				if (nx < 0 || nz < 0 || nx >= W || nz >= H) continue;
				const n = nx + nz * W;
				if (!ok(n) || (dx && dz && (!ok(cx + dx + cz * W) || !ok(cx + (cz + dz) * W)))) continue;
				const k = cost[c] + (dx && dz ? Math.SQRT2 : 1) * CELL;
				if (k < cost[n]) { cost[n] = k; from[n] = c; push(k + hEst(n), n); }
			}
		}
		if (from[g] >= 0 || s === g) {
			const cells: V2[] = [];
			for (let c = g; c !== s && c >= 0; c = from[c]) cells.push(pt(c));
			cells.push(pt(s)); cells.reverse();
			cells[0] = a1; cells[cells.length - 1] = b1;
			// pull the string: from each point, straight to the farthest one in clear sight
			const pulled: V2[] = [cells[0]];
			let i = 0;
			while (i < cells.length - 1) {
				let j = cells.length - 1;
				while (j > i + 1 && !clearLine(plan, cells[i], cells[j], others)) j--;
				pulled.push(cells[j]); i = j;
			}
			path = pulled;
		}
	}
	if (!path) return done(null);
	const same = (p: V2, q: V2) => Math.hypot(p[0] - q[0], p[1] - q[1]) < .01;
	const full = [a, ...path, b].filter((p, i, all) => i === 0 || !same(p, all[i - 1]));
	return done(full.length > 1 ? full : [a, b]);
};

// a point at distance d along a path, and the way the path goes there (looking a little ahead, so
// corners are turned, not snapped)
export const along = (pts: V2[], d: number): V2 => {
	for (let i = 0; i < pts.length - 1; i++) {
		const l = Math.hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1]);
		if (d <= l || i === pts.length - 2) { const f = l ? Math.min(1, Math.max(0, d / l)) : 1; return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f, pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f]; }
		d -= l;
	}
	return pts[pts.length - 1];
};
export const length = (pts: V2[]) => pts.slice(1).reduce((s, p, i) => s + Math.hypot(p[0] - pts[i][0], p[1] - pts[i][1]), 0);
export const heading = (pts: V2[], d: number) => {
	const L = length(pts), p = along(pts, Math.max(0, Math.min(L, d) - .15)), q = along(pts, Math.min(L, d + .3));
	if (Math.hypot(q[0] - p[0], q[1] - p[1]) < 1e-3) { const n = pts.length; return Math.atan2(pts[n - 1][0] - pts[n - 2][0], pts[n - 1][1] - pts[n - 2][1]); }
	return Math.atan2(q[0] - p[0], q[1] - p[1]);
};
