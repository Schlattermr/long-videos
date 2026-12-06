import React from 'react';
import * as THREE from 'three';
import {useFrame, useThree} from '@react-three/fiber';
import {EffectComposer} from 'three/examples/jsm/postprocessing/EffectComposer.js';
import {RenderPass} from 'three/examples/jsm/postprocessing/RenderPass.js';
import {BokehPass} from 'three/examples/jsm/postprocessing/BokehPass.js';
import {OutputPass} from 'three/examples/jsm/postprocessing/OutputPass.js';

// Shallow depth of field: what the camera is looking at is sharp, the room behind it (and anything
// in front of it) goes soft, the way a film camera with a long lens sees. Mounted only on the
// shots that want it (medium, close, detail...). While it is mounted it draws the frame: a
// priority-1 frame callback stops react-three-fiber drawing it plainly.
//   focus: metres from the camera to what is sharp; blur: how soft the background gets (0-1)
export const Dof: React.FC<{focus: number; blur?: number}> = ({focus, blur = 1}) => {
	const {gl, scene, camera, size} = useThree();
	const fx = React.useMemo(() => {
		// a multisampled target, or the edges lose their antialiasing
		const rt = new THREE.WebGLRenderTarget(size.width, size.height, {type: THREE.HalfFloatType, samples: 4});
		const composer = new EffectComposer(gl, rt);
		composer.addPass(new RenderPass(scene, camera));
		const bokeh = new BokehPass(scene, camera, {focus, aperture: .0022, maxblur: .006});
		composer.addPass(bokeh);
		composer.addPass(new OutputPass());
		return {composer, bokeh};
	}, [gl, scene, camera]);  // eslint-disable-line react-hooks/exhaustive-deps
	// everything it made goes with it (the bokeh pass holds a full-size depth target of its own)
	React.useEffect(() => () => { fx.composer.passes.forEach((p) => p.dispose()); fx.composer.dispose(); }, [fx]);
	React.useLayoutEffect(() => { fx.composer.setSize(size.width, size.height); }, [fx, size.width, size.height]);
	useFrame(() => {
		const u = fx.bokeh.uniforms as Record<string, THREE.IUniform>;
		u.focus.value = focus;
		// the closer the subject, the shallower the focus (a close-up blurs more than a medium shot)
		u.aperture.value = .0016 * blur * Math.min(2.2, 3.2 / Math.max(.6, focus));
		u.maxblur.value = .0075 * blur;
		fx.composer.render();
	}, 1);
	return null;
};
