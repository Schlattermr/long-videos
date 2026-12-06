import React from 'react';
import * as THREE from 'three';
import {AbsoluteFill, continueRender, delayRender} from 'remotion';
import {ThreeCanvas} from '@remotion/three';
import {useThree} from '@react-three/fiber';
import {SETS} from './lowpoly/Sets';

// A check, not part of any video: draws one set and lists every mark someone could stand on that
// lies inside a piece of furniture (with the nearest free spot), so the marks can be kept clear.
// Rendered as a still by hand (see Root.tsx); the report is the picture. Seat marks are listed too
// (they are on a chair or sofa on purpose).
type Hit = {mark: string; at: [number, number]; box: string; free: [number, number] | null};

const Probe: React.FC<{set: string; done: (h: Hit[]) => void}> = ({set, done}) => {
	const {scene} = useThree();
	React.useLayoutEffect(() => {
		scene.updateMatrixWorld(true);
		const boxes: THREE.Box3[] = [];
		const size = new THREE.Vector3();
		scene.traverse((o) => {
			const m = o as THREE.Mesh;
			if (!m.isMesh || !m.geometry) return;
			if (!m.geometry.boundingBox) m.geometry.computeBoundingBox();
			const b = m.geometry.boundingBox!.clone().applyMatrix4(m.matrixWorld);
			b.getSize(size);
			// furniture: something standing on the floor up to body height, not a floor, rug, wall or ceiling light
			if (b.max.y < .12 || b.min.y > 1.2 || size.x > 6 || size.z > 6 || (size.x < .03 && size.z < .03)) return;
			boxes.push(b);
		});
		const S = SETS[set];
		const bnd = S.bounds ?? [-6, 6, -4, 7, 4];
		const r = .2;
		const clash = (x: number, z: number, rr = r) => boxes.find((b) => {
			const dx = Math.max(b.min.x - x, 0, x - b.max.x), dz = Math.max(b.min.z - z, 0, z - b.max.z);
			return Math.hypot(dx, dz) < rr;
		});
		const hits: Hit[] = [];
		for (const [name, m] of Object.entries(S.marks)) {
			const b = clash(m[0], m[1]);
			if (!b) continue;
			let free: [number, number] | null = null;
			for (let d = .1; d <= 2.5 && !free; d += .1) for (let a = 0; a < 32 && !free; a++) {
				const x = m[0] + Math.cos(a / 32 * Math.PI * 2) * d, z = m[1] + Math.sin(a / 32 * Math.PI * 2) * d;
				if (x < bnd[0] + .4 || x > bnd[1] - .4 || z < bnd[2] + .4 || z > bnd[3] - .4) continue;
				if (!clash(x, z, .3)) free = [Math.round(x * 100) / 100, Math.round(z * 100) / 100];
			}
			const f = (v: number) => v.toFixed(2);
			hits.push({mark: name, at: [m[0], m[1]], box: `x ${f(b.min.x)}..${f(b.max.x)} y ${f(b.min.y)}..${f(b.max.y)} z ${f(b.min.z)}..${f(b.max.z)}`, free});
		}
		done(hits);
	}, [scene, set, done]);
	return null;
};

export const MarkAudit: React.FC<{set: string}> = ({set}) => {
	const [hits, setHits] = React.useState<Hit[] | null>(null);
	const [h] = React.useState(() => delayRender('mark audit'));
	const done = React.useCallback((x: Hit[]) => { setHits(x); }, []);
	React.useEffect(() => { if (hits) continueRender(h); }, [hits, h]);
	const S = SETS[set];
	return (
		<AbsoluteFill style={{background: '#000'}}>
			<ThreeCanvas width={1920} height={1080}>
				<S.C o={{}} t={0} />
				<Probe set={set} done={done} />
			</ThreeCanvas>
			<AbsoluteFill style={{background: '#000', color: '#fff', font: '34px monospace', padding: 40, whiteSpace: 'pre'}}>
				{`${set}: ${hits ? hits.length : '?'} marks in furniture\n` + (hits ?? []).map((x) => `${x.mark} [${x.at.join(', ')}]  in  ${x.box}\n    free: ${x.free ? x.free.join(', ') : 'none'}`).join('\n')}
			</AbsoluteFill>
		</AbsoluteFill>
	);
};
