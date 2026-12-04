import * as THREE from 'three';
import {RoundedBoxGeometry} from 'three/examples/jsm/geometries/RoundedBoxGeometry.js';

// The surface finish shared by every set, prop and person: smooth-shaded, slightly rough
// materials (they catch the light like painted wood, cloth and plastic rather than flat cards),
// and boxes with softly rounded edges, so nothing reads as a bare rectangle.

const mats = new Map<string, THREE.Material>();
export const finish = (color: string, emissive = '#000000', rough = .72): THREE.MeshStandardMaterial => {
	const k = `${color}|${emissive}|${rough}`;
	if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({color, emissive, roughness: rough, metalness: 0}));
	return mats.get(k)! as THREE.MeshStandardMaterial;
};

const geos = new Map<string, THREE.BufferGeometry>();
// A box with its edges rounded in proportion to its size (a thin panel barely, a cabinet more).
export const rounded = (s: number[]): THREE.BufferGeometry => {
	const [x, y, z] = [s[0] ?? 1, s[1] ?? 1, s[2] ?? 1];
	const k = `${x},${y},${z}`;
	if (!geos.has(k)) {
		const r = Math.min(.06, Math.min(x, y, z) * .22);
		geos.set(k, r < .004 ? new THREE.BoxGeometry(x, y, z) : new RoundedBoxGeometry(x, y, z, 3, r));
	}
	return geos.get(k)!;
};

// glass, water, film: see-through materials, cached like the rest (a new material on every
// frame would pile up on the GPU over a long shot)
export const glass = (color: string, opacity = 1, rough = .1, metal = 0): THREE.MeshStandardMaterial => {
	const k = `glass|${color}|${opacity}|${rough}|${metal}`;
	if (!mats.has(k)) mats.set(k, new THREE.MeshStandardMaterial({color, roughness: rough, metalness: metal, transparent: opacity < 1, opacity}));
	return mats.get(k)! as THREE.MeshStandardMaterial;
};
