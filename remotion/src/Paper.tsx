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

// How wide a line of handwriting is, measured in the page itself with the real font (the fonts
// are loaded before anything renders); a rough width per letter outside a browser.
const widths = new Map<string, number>();
export const measure = (text: string, size: number, family = 'Caveat') => {
	if (typeof document === 'undefined') return text.length * size * .45;
	const k = `${family}|${size}|${text}`;
	if (!widths.has(k)) {
		const el = document.createElement('span');
		el.style.cssText = `position:absolute;visibility:hidden;white-space:nowrap;font-family:${family};font-size:${size}px`;
		el.textContent = text;
		document.body.appendChild(el);
		widths.set(k, el.getBoundingClientRect().width);
		el.remove();
	}
	return widths.get(k)!;
};
// Words in lines no wider than width (a word longer than a line gets a line of its own).
export const wrap = (text: string, size: number, width: number, family?: string): string[] => {
	const lines: string[] = [];
	for (const w of text.split(/\s+/).filter(Boolean)) {
		const last = lines[lines.length - 1];
		if (last !== undefined && measure(`${last} ${w}`, size, family) <= width) lines[lines.length - 1] = `${last} ${w}`;
		else lines.push(w);
	}
	return lines.length ? lines : [''];
};

// Handwriting, written left to right over dur seconds. With a width, long text wraps onto more
// lines, written one after the other (each its share of the time), so nothing runs off the paper.
// strike: seconds since a red line started crossing it out (each line just as long as its words).
export const Hand: React.FC<{u: number; size: number; color?: string; dur?: number; width?: number; strike?: number; children: React.ReactNode; style?: React.CSSProperties}> = ({u, size, color = INK, dur = .8, width, strike, children, style}) => {
	if (u < 0) return null;
	// The strike sits in the same box as the words, so it is exactly as long as they are.
	const line = (text: React.ReactNode, v: number, key?: number) => {
		const k = strike === undefined ? -1 : clamp((strike - (key ?? 0) * .25) / .4);
		return (
			// the reveal clips the words' own box (not the paper's), so a line is never cut at the paper's edge
			<div key={key} style={{fontFamily: 'Caveat', fontSize: size, color, lineHeight: 1.08, whiteSpace: 'nowrap', ...style}}>
				<span style={{position: 'relative', display: 'inline-block', paddingRight: '0.25em', clipPath: `inset(-20% ${100 - clamp(v) * 100}% -20% 0)`}}>{text}
					{k > 0 ? <svg viewBox="0 0 100 60" preserveAspectRatio="none" style={{position: 'absolute', left: -4, width: 'calc(100% + 8px)', top: size * .56 - 30, height: 60, overflow: 'visible',
						clipPath: `inset(-100% ${k < 1 ? 100 - k * 100 : -10}% -100% -10%)`}}>
						<path d="M0,32 C20,20 45,40 65,26 C82,16 92,34 100,28" fill="none" stroke={RED} strokeWidth={size / 6.5} strokeLinecap="round" vectorEffect="non-scaling-stroke" /></svg> : null}
				</span>
			</div>);
	};
	if (!width || typeof children !== 'string') return line(children, u / dur);
	const lines = wrap(children, size, width);
	if (lines.length === 1) return line(children, u / dur);
	// longer lines take longer to write; the whole text still takes a little more than dur per line
	const total = lines.reduce((n, l) => n + l.length, 0) || 1;
	const per = dur * Math.min(lines.length, 3) / total;
	let at = 0;
	return <div>{lines.map((l, i) => { const v = (u - at) / Math.max(.2, l.length * per); at += l.length * per; return line(l, v, i); })}</div>;
};

// A stamp's word: smaller when it's long, so a stamp never runs off the screen; a phrase on two or three lines
// (on one line a whole sentence came out too small to read).
export const stampLines = (text: string): string[] => {
	const n = text.length > 36 ? 3 : text.length > 14 && text.includes(' ') ? 2 : 1, out: string[] = [];
	for (const w of text.split(/\s+/).filter(Boolean)) {
		const last = out[out.length - 1];
		if (last !== undefined && (out.length === n || last.length + w.length / 2 < text.length / n)) out[out.length - 1] = `${last} ${w}`; else out.push(w);
	}
	return out.length ? out : [''];
};
export const stampSize = (big: number, lines: string[]) => big * Math.min(1, 10 / Math.max(1, ...lines.map((l) => l.length)));
export const Stamp: React.FC<{u: number; size: number; rot: number; text: string}> = ({u, size: big, rot, text}) => {
	const lines = stampLines(text), size = stampSize(big, lines);
	return u < 0 ? null : (
		<div style={{fontFamily: 'Anton', fontSize: size, color: RED, border: `${size / 12}px solid ${RED}`, padding: `0 ${size / 4}px`, whiteSpace: 'nowrap', textAlign: 'center',
			letterSpacing: '.06em', opacity: clamp(u / .18) * .95, transform: `rotate(${rot}deg) scale(${2.2 - 1.2 * clamp(u / .18)})`, background: 'rgba(255,250,240,.82)'}}>{lines.map((l, i) => <div key={i}>{l}</div>)}</div>
	);
};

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
export const Checklist: React.FC<{u: number; t: number; items: {text: string; at: number; mark?: 'tick' | 'cross' | 'none'}[]; rot: number; title?: string}> = ({u, t, items, rot, title}) => (
	<PaperCard u={u} w={700} rot={rot} seed={12} lines>
		{title ? <Hand u={u - .2} size={50} color="#5a4a2a" width={600}>{title}</Hand> : null}
		{items.map((it, i) => (
			<div key={i} style={{position: 'relative', minHeight: 86, display: 'flex', alignItems: 'center'}}>
				{it.mark !== 'cross' && it.mark !== 'none' ? <Marker u={t - it.at - .6} d="M5,30 L25,52 L60,5" w={70} h={60} color="#2b8a3e" width={7} dur={.25} style={{left: -6, top: 14}} /> : null}
				<div style={{marginLeft: 70}}><Hand u={t - it.at} size={52} color={it.mark === 'cross' ? RED : INK} width={530} strike={it.mark === 'cross' ? t - it.at - .9 : undefined}>{it.text}</Hand></div>
			</div>
		))}
	</PaperCard>
);
