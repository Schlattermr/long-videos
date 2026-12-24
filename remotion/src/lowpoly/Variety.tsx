import React, {useMemo} from 'react';
import * as THREE from 'three';
import {finish, rounded} from './Finish';
import * as D from './Detail';
import {Box, textTex, V3} from './Sets';

// Variety: props Claude can place in a scene, things people hold, and set dressing that
// changes from episode to episode (seeded by the episode), so the same set never looks the
// same twice.

const mat = (c: string, e = '#000000') => finish(c, e);
const M: Record<string, THREE.Material> = {};
const m = (c: string, e = '#000000') => (M[c + e] ??= mat(c, e));
const rng = (seed: number) => { let s = (seed * 9301 + 49297) % 233280 || 7; return () => ((s = (s * 16807) % 2147483647) / 2147483647); };

export type PropSpec = {type: string; pos: [number, number]; y?: number; rot?: number; scale?: number; color?: string; label?: string};
export const PROP_TYPES = ['laptop', 'phone', 'briefcase', 'cash', 'money_bag', 'cart', 'boxes', 'newspaper', 'car', 'plane',
	'coffee', 'burger', 'dvd_stack', 'tv', 'trophy', 'easel', 'servers', 'crate', 'sign', 'piggy_bank', 'gold_bars', 'phone_old'];

// Where a detail shot looks at each prop: [height of its middle, how big it is] in metres (before scale).
export const PROP_FRAME: Record<string, [number, number]> = {laptop: [.13, .45], phone: [.02, .2], phone_old: [.07, .25], briefcase: [.2, .5],
	cash: [.07, .5], money_bag: [.22, .5], gold_bars: [.08, .4], piggy_bank: [.16, .4], cart: [.55, .8], boxes: [.35, .9], crate: [.3, .8],
	newspaper: [.02, .45], coffee: [.07, .2], burger: [.06, .25], dvd_stack: [.07, .25], tv: [.55, 1.1], trophy: [.2, .35],
	easel: [1.1, 1.0], servers: [1.1, 1.6], car: [.55, 2.2], plane: [.5, 4], sign: [1.6, 1.4]};
// A prop on its own, standing on the floor (or at height y: a desk is about 0.8).
export const Prop: React.FC<{p: PropSpec; t: number}> = ({p, t}) => {
	const c = p.color ?? '#c1272d';
	let body: React.ReactNode = null;
	switch (p.type) {
		case 'laptop': body = (<group><Box s={[.42, .025, .3]} p={[0, .012, 0]} c="#2a2d36" /><group position={[0, .02, -.14]} rotation={[-.35, 0, 0]}><Box s={[.42, .28, .02]} p={[0, .14, 0]} c="#2a2d36" /><mesh position={[0, .14, .012]} material={m('#000', '#7fc8f8')}><planeGeometry args={[.38, .24]} /></mesh></group></group>); break;
		case 'phone': body = (<group rotation={[-Math.PI / 2, 0, 0]}><Box s={[.08, .16, .01]} p={[0, 0, .005]} c="#15161c" /><mesh position={[0, 0, .011]} material={m('#000', '#9fe3c0')}><planeGeometry args={[.07, .14]} /></mesh></group>); break;
		case 'phone_old': body = (<group><Box s={[.22, .08, .16]} p={[0, .04, 0]} c="#2a2a2a" /><Box s={[.2, .04, .05]} p={[0, .1, -.04]} c="#2a2a2a" /></group>); break;
		case 'briefcase': body = (<group><Box s={[.46, .34, .12]} p={[0, .17, 0]} c={p.color ?? '#5a3a22'} /><Box s={[.14, .04, .03]} p={[0, .36, 0]} c="#2a1a10" />{[-1, 1].map((x) => <Box key={x} s={[.04, .03, .125]} p={[x * .15, .3, 0]} c="#c9a24a" />)}</group>); break;
		case 'cash': body = (<group>{Array.from({length: 9}, (_, i) => <Box key={i} s={[.17, .045, .08]} p={[(i % 3 - 1) * .18, .025 + Math.floor(i / 3) * .05, 0]} c={i % 2 ? '#7fae6b' : '#8fbf78'} />)}</group>); break;
		case 'money_bag': body = (<group><mesh position={[0, .2, 0]} material={m('#b08a5a')} castShadow><icosahedronGeometry args={[.22, 1]} /></mesh><Box s={[.12, .1, .12]} p={[0, .42, 0]} c="#8a6a42" /><mesh position={[0, .2, .21]} material={m('#2b8a3e')}><planeGeometry args={[.12, .12]} /></mesh></group>); break;
		case 'gold_bars': body = (<group>{[[-.13, 0], [.13, 0], [0, 1]].map(([x, l], i) => <Box key={i} s={[.24, .08, .11]} p={[x, .04 + l * .08, 0]} c="#e0b23a" />)}</group>); break;
		case 'piggy_bank': body = (<group><mesh position={[0, .16, 0]} scale={[1.3, 1, 1]} material={m('#f4a3b5')}><icosahedronGeometry args={[.16, 1]} /></mesh>{[[-.1, -.07], [.1, -.07], [-.1, .07], [.1, .07]].map(([x, z], i) => <Box key={i} s={[.05, .08, .05]} p={[x, .03, z]} c="#e88fa3" />)}<mesh position={[.2, .16, 0]} rotation={[0, 0, Math.PI / 2]} material={m('#e88fa3')}><cylinderGeometry args={[.055, .06, .06, 14]} /></mesh>{[-1, 1].map((z) => <group key={z}><mesh position={[.09, .32, z * .07]} rotation={[z * .35, 0, -.3]} material={m('#e88fa3')}><coneGeometry args={[.04, .08, 8]} /></mesh><mesh position={[.17, .21, z * .075]} material={m('#2a1a20')}><sphereGeometry args={[.013, 8, 6]} /></mesh></group>)}<Box s={[.09, .006, .018]} p={[-.02, .318, 0]} c="#8a4a5a" /></group>); break;   // (a snout, ears and a slot: it was a pink ball)
		case 'cart': body = (<group><Box s={[.6, .35, .4]} p={[0, .55, 0]} c="#b9c0c9" /><Box s={[.04, .5, .04]} p={[-.32, .75, 0]} c="#8a9099" /><Box s={[.56, .03, .38]} p={[0, .14, 0]} c="#8a9099" />{[-.25, .25].map((x) => <Box key={x} s={[.03, .28, .34]} p={[x, .26, 0]} c="#8a9099" />)}{[[-.25, -.17], [.25, -.17], [-.25, .17], [.25, .17]].map(([x, z], i) => <mesh key={i} position={[x, .06, z]} material={m('#222')}><cylinderGeometry args={[.06, .06, .04, 8]} /></mesh>)}</group>); break;
		case 'boxes': body = (<group>{[[0, 0, 0], [.42, 0, .05], [.2, .4, 0]].map(([x, y, z], i) => <Box key={i} s={[.4, .4, .4]} p={[x, y + .2, z]} c={i % 2 ? '#b08a5a' : '#c49a64'} />)}</group>); break;
		case 'crate': body = (<group><Box s={[.7, .6, .7]} p={[0, .3, 0]} c="#9a7a4a" />{[-1, 1].map((sz) => [.12, .3, .48].map((y) => <Box key={`${sz}${y}`} s={[.72, .06, .02]} p={[0, y, sz * .355]} c="#7a5a32" />))}<Box s={[.04, .62, .72]} p={[.355, .3, 0]} c="#7a5a32" /></group>); break;
		case 'newspaper': body = (<group rotation={[-Math.PI / 2, 0, .3]}><mesh position={[0, 0, .003]}><planeGeometry args={[.34, .44]} /><meshBasicMaterial map={textTex(p.label ?? 'NEWS', '#f2efe6', '#1d1b19', 512, 660)} /></mesh></group>); break;
		case 'coffee': body = (<group><mesh position={[0, .06, 0]} material={m('#f4f4f4')}><cylinderGeometry args={[.045, .04, .12, 8]} /></mesh><mesh position={[0, .08, 0]} material={m(c)}><cylinderGeometry args={[.047, .047, .04, 8]} /></mesh></group>); break;
		case 'burger': body = (<group>{[['#d9a35a', .02], ['#5a3322', .05], ['#e8c547', .065], ['#d9a35a', .09]].map(([col, y], i) => <mesh key={i} position={[0, y as number, 0]} material={m(col as string)}><cylinderGeometry args={[.1, .1, i === 3 ? .05 : .025, 8]} /></mesh>)}</group>); break;
		case 'dvd_stack': body = (<group>{Array.from({length: 6}, (_, i) => <Box key={i} s={[.14, .02, .19]} p={[0, .01 + i * .021, 0]} c={['#1b3f99', '#c1272d', '#2a9d8f', '#e9c46a', '#6a4c93', '#264653'][i]} />)}</group>); break;
		case 'tv': body = (<group><Box s={[1.1, .65, .06]} p={[0, .55, 0]} c="#111" /><mesh position={[0, .55, .035]} material={m('#000', c)}><planeGeometry args={[1.0, .56]} /></mesh><Box s={[.3, .24, .2]} p={[0, .12, 0]} c="#222" /></group>); break;
		case 'trophy': body = (<group><Box s={[.2, .08, .2]} p={[0, .04, 0]} c="#3a2a1a" />{/* a cup on a stem, with handles (it was a cone, point up: a traffic cone) */}<mesh position={[0, .14, 0]} material={m('#e0b23a')}><cylinderGeometry args={[.025, .06, .12, 14]} /></mesh><mesh position={[0, .29, 0]} material={m('#e0b23a')} castShadow><cylinderGeometry args={[.12, .04, .2, 20]} /></mesh><mesh position={[0, .391, 0]} material={m('#8a6a1a')}><cylinderGeometry args={[.105, .105, .004, 20]} /></mesh>{[-1, 1].map((x) => <mesh key={x} position={[x * .115, .31, 0]} material={m('#e0b23a')}><torusGeometry args={[.05, .012, 8, 18]} /></mesh>)}</group>); break;
		case 'easel': {
			const up = (p.label ?? 'up') !== 'down';
			body = (<group><Box s={[.04, 1.6, .04]} p={[-.3, .8, 0]} c="#5a3a22" /><Box s={[.04, 1.6, .04]} p={[.3, .8, 0]} c="#5a3a22" />
				<Box s={[.9, .7, .03]} p={[0, 1.25, .03]} c="#f4f1ea" />
				<mesh position={[0, 1.25, .05]} rotation={[0, 0, up ? .5 : -.5]} material={m(up ? '#2b8a3e' : '#c1272d')}><primitive object={rounded([.7, .05, .01])} attach="geometry" /></mesh></group>);
			break;
		}
		case 'servers': body = (<group><Box s={[.6, 2, .8]} p={[0, 1, 0]} c="#1d2230" />{Array.from({length: 8}, (_, i) => (
			<mesh key={i} position={[-.2 + (i % 2) * .1, .4 + i * .2, .41]} material={m('#000', Math.sin(t * 7 + i * 1.7) > 0 ? '#3ddc84' : '#0b3d22')}><planeGeometry args={[.05, .05]} /></mesh>))}</group>); break;
		case 'car': body = <D.Car c={c} />; break;
		case 'plane': body = (<group position={[0, .36, 0]}><mesh rotation={[0, 0, Math.PI / 2]} material={m('#e9edf5')}><cylinderGeometry args={[.35, .3, 4, 8]} /></mesh><Box s={[.8, .06, 4.2]} p={[.2, 0, 0]} c="#d0d6e0" /><Box s={[.5, .9, .06]} p={[-1.8, .5, 0]} c={c} /></group>); break;
		case 'sign': body = (<group><Box s={[.06, 1.6, .06]} p={[0, .8, 0]} c="#555" />{[0, Math.PI].map((r) => <group key={r} rotation={[0, r, 0]}><mesh position={[0, 1.7, .035]}><planeGeometry args={[1.4, .5]} /><meshBasicMaterial map={textTex(p.label ?? 'SALE', c, '#ffffff', 700, 250)} /></mesh></group>)}</group>); break;   // (in front of its post, and read from either side: from behind it was a bare post)
		default: body = <Box s={[.3, .3, .3]} p={[0, .15, 0]} c={c} />;
	}
	return <group userData={{whole: true}} position={[p.pos[0], p.y ?? 0, p.pos[1]]} rotation={[0, p.rot ?? 0, 0]} scale={p.scale ?? 1}>{body}</group>;
};

// Something held in the right hand (drawn inside the forearm, at the hand).
export const HELD = ['phone', 'briefcase', 'newspaper', 'coffee', 'cash', 'folder'];
export const Held: React.FC<{type: string}> = ({type}) => {
	switch (type) {
		case 'phone': return <Box s={[.07, .14, .015]} p={[0, -.33, .04]} c="#15161c" />;
		case 'briefcase': return <group position={[0, -.5, 0]}><Box s={[.42, .3, .1]} p={[0, -.1, 0]} c="#5a3a22" /><Box s={[.12, .04, .03]} p={[0, .06, 0]} c="#2a1a10" /></group>;
		case 'newspaper': return <Box s={[.02, .32, .24]} p={[0, -.38, .06]} c="#ece8dc" />;
		case 'coffee': return <mesh position={[0, -.34, .05]} material={m('#f4f4f4')}><cylinderGeometry args={[.04, .035, .11, 8]} /></mesh>;
		case 'cash': return <Box s={[.08, .04, .16]} p={[0, -.34, .05]} c="#8fbf78" />;
		case 'folder': return <Box s={[.03, .3, .24]} p={[0, -.4, .05]} c="#e9c46a" />;
		default: return null;
	}
};

// Set dressing along the back wall: plants, framed art, a lamp, shelves, a clock, chosen and
// coloured from the episode's variant so the same room is furnished differently each time.
const ART = ['#c1272d', '#1d4e89', '#e9c46a', '#2a9d8f', '#6a4c93', '#f4a261', '#264653'];
export const Decor: React.FC<{variant: number; back: number; width: number; avoid?: number[]; stands?: number[]}> = ({variant, back, width, avoid = [], stands = []}) => {
	const items = useMemo(() => {
		const r = rng(variant * 31 + 5);
		const out: {kind: string; x: number; c: string; s: number}[] = [];
		const n = 3 + Math.floor(r() * 3);
		for (let i = 0; i < n; i++) {
			const x = -width / 2 + .8 + r() * (width - 1.6);
			if (avoid.some((a) => Math.abs(a - x) < 1.1) || out.some((o) => Math.abs(o.x - x) < 1)) continue;
			// (something of the set's own stands there: a picture on the wall above it, not a plant inside a plant)
			const kind = ['plant', 'art', 'art', 'lamp', 'shelf', 'clock'][Math.floor(r() * 6)];
			out.push({kind: kind !== 'clock' && stands.some((a) => Math.abs(a - x) < 1) ? 'art' : kind, x, c: ART[Math.floor(r() * ART.length)], s: .8 + r() * .5});
		}
		return out;
	}, [variant, back, width, avoid.join(','), stands.join(',')]);
	return (<group>{items.map((it, i) => {
		const z = back + .2;
		switch (it.kind) {
			case 'plant': return <D.Plant key={i} p={[it.x, 0, z + .25]} s={it.s * 1.4} />;
			case 'art': return <group key={i} position={[it.x, 2.0, z]}><Box s={[.9 * it.s, .65 * it.s, .04]} p={[0, 0, 0]} c="#2a2420" /><mesh position={[0, 0, .025]} material={m(it.c)}><planeGeometry args={[.8 * it.s, .55 * it.s]} /></mesh></group>;
			case 'lamp': return <group key={i} position={[it.x, 0, z + .3]}><Box s={[.04, 1.5, .04]} p={[0, .75, 0]} c="#333" /><mesh position={[0, 1.6, 0]} material={m('#000', '#ffd9a0')}><coneGeometry args={[.25, .3, 6]} /></mesh></group>;
			case 'shelf': return <group key={i} position={[it.x, 0, z + .15]}><Box s={[1.1, 1.8, .3]} p={[0, .9, 0]} c="#5a4030" />{[.5, 1.0, 1.5].map((y) => Array.from({length: 4}, (_, k) => <Box key={`${y}${k}`} s={[.09, .3, .22]} p={[-.38 + k * .22, y, .02]} c={ART[(k + Math.round(y * 2)) % ART.length]} />))}</group>;
			case 'clock': return <group key={i} position={[it.x, 2.6, z]}><mesh rotation={[Math.PI / 2, 0, 0]} material={m('#f4f4f4')}><cylinderGeometry args={[.22, .22, .04, 12]} /></mesh><Box s={[.02, .14, .01]} p={[0, .05, .03]} c="#111" /></group>;
			default: return null;
		}
	})}</group>);
};
