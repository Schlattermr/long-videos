import React from 'react';
import {staticFile} from 'remotion';

// The paper layer drawn over the low-poly 3D: torn paper, handwriting, stamps and sticky
// notes, the same materials as the investigation board, so 3D and board read as one film.
// Components are positioned by their parent (Segment.tsx places them).

const clamp = (x: number, a = 0, b = 1) => Math.min(b, Math.max(a, x));
const back = (x: number) => { x = clamp(x); const c = 1.6; return 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2); };
let seed = 3;
const rnd = () => ((seed = (seed * 16807) % 2147483647) / 2147483647);
export const torn = (amp = 1.2, n = 24, s = 3) => {
	seed = s; const pts: string[] = []; const j = () => (rnd() * amp).toFixed(2);
	for (let i = 0; i < n; i++) pts.push(`${(i / n * 100).toFixed(2)}% ${j()}%`);
	for (let i = 0; i < n; i++) pts.push(`${100 - +j()}% ${(i / n * 100).toFixed(2)}%`);
	for (let i = 0; i < n; i++) pts.push(`${(100 - i / n * 100).toFixed(2)}% ${100 - +j()}%`);
	for (let i = 0; i < n; i++) pts.push(`${j()}% ${(100 - i / n * 100).toFixed(2)}%`);
	return `polygon(${pts.join(',')})`;
};
export const INK = '#1d1b19', RED = '#c1272d';

// Slapped on: drops in big, lands with a small bounce. u = seconds since it appeared.
const slap = (u: number, rot: number): React.CSSProperties => ({
	opacity: clamp(u / .12), transform: `rotate(${rot - 8 * (1 - back(u / .45))}deg) scale(${1.25 - .25 * back(u / .45)}) translateY(${-40 * (1 - back(u / .45))}px)`,
});

export const PaperCard: React.FC<{u: number; w?: number; rot?: number; seed?: number; children: React.ReactNode; lines?: boolean}> = ({u, w, rot = 0, seed: s = 3, children, lines}) => (
	u < 0 ? null : (
		<div style={{position: 'relative', width: w, filter: 'drop-shadow(0 16px 20px rgba(0,0,0,.45))', ...slap(u, rot)}}>
			<div style={{position: 'absolute', inset: 0, background: `url(${staticFile('paper.jpg')})`, backgroundSize: 400, clipPath: torn(1.2, 24, s)}} />
			{lines ? <div style={{position: 'absolute', inset: 0, backgroundImage: 'linear-gradient(#e4b9b9 2px,transparent 2px)', backgroundSize: '100% 86px', backgroundPosition: '0 60px', opacity: .7, clipPath: torn(1.2, 24, s)}} /> : null}
			<div style={{position: 'relative', padding: '30px 44px'}}>{children}</div>
		</div>
	));

// Handwriting, written left to right over dur seconds.
export const Hand: React.FC<{u: number; size: number; color?: string; dur?: number; children: React.ReactNode; style?: React.CSSProperties}> = ({u, size, color = INK, dur = .8, children, style}) => (
	u < 0 ? null : <div style={{fontFamily: 'Caveat', fontSize: size, color, lineHeight: 1.08, whiteSpace: 'nowrap', paddingRight: '0.25em', clipPath: `inset(-20% ${100 - clamp(u / dur) * 100}% -20% 0)`, ...style}}>{children}</div>
);

export const Stamp: React.FC<{u: number; size: number; rot: number; text: string}> = ({u, size, rot, text}) => (
	u < 0 ? null : (
		<div style={{fontFamily: 'Anton', fontSize: size, color: RED, border: `${size / 12}px solid ${RED}`, padding: `0 ${size / 4}px`, whiteSpace: 'nowrap',
			letterSpacing: '.06em', opacity: clamp(u / .18) * .95, transform: `rotate(${rot}deg) scale(${2.2 - 1.2 * clamp(u / .18)})`, background: 'rgba(255,250,240,.82)'}}>{text}</div>
	));

export const Sticky: React.FC<{u: number; w: number; rot: number; children: React.ReactNode}> = ({u, w, rot, children}) => (
	u < 0 ? null : <div style={{width: w, background: '#ffe066', padding: '30px 36px', filter: 'drop-shadow(0 14px 14px rgba(0,0,0,.35))', ...slap(u, rot)}}>{children}</div>
);

export const Marker: React.FC<{u: number; d: string; w: number; h: number; color?: string; width?: number; dur?: number; style?: React.CSSProperties}> = ({u, d, w, h, color = RED, width = 8, dur = .5, style}) => (
	u < 0 ? null : (
		<svg style={{position: 'absolute', overflow: 'visible', ...style}} width={w} height={h}>
			<path d={d} fill="none" stroke={color} strokeWidth={width} strokeLinecap="round" strokeLinejoin="round" pathLength={100} strokeDasharray="100 120" strokeDashoffset={110 - 110 * clamp(u / dur)} />
		</svg>
	));

// A notebook page whose lines are written one by one: ticked, or written in red and scribbled out.
export const Checklist: React.FC<{u: number; t: number; items: {text: string; at: number; mark?: 'tick' | 'cross'}[]; rot: number; title?: string}> = ({u, t, items, rot, title}) => (
	<PaperCard u={u} w={700} rot={rot} seed={12} lines>
		{title ? <Hand u={u - .2} size={50} color="#5a4a2a">{title}</Hand> : null}
		{items.map((it, i) => (
			<div key={i} style={{position: 'relative', height: 86, display: 'flex', alignItems: 'center'}}>
				{it.mark !== 'cross' ? <Marker u={t - it.at - .6} d="M5,30 L25,52 L60,5" w={70} h={60} color="#2b8a3e" width={7} dur={.25} style={{left: -6, top: 14}} /> : null}
				<div style={{marginLeft: 70}}><Hand u={t - it.at} size={52} color={it.mark === 'cross' ? RED : INK}>{it.text}</Hand></div>
				{it.mark === 'cross' ? <Marker u={t - it.at - .9} d="M0,30 C120,10 260,50 380,20 C480,0 540,40 590,30" w={600} h={60} width={8} dur={.5} style={{left: 60, top: 14}} /> : null}
			</div>
		))}
	</PaperCard>
);
