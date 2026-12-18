import React from 'react';
import {AbsoluteFill, useCurrentFrame} from 'remotion';
import {ThreeCanvas} from '@remotion/three';
import {useThree} from '@react-three/fiber';
import {Pile} from './physics/Physics';

// A pile of coins dropping on a floor: the check that physics/Physics.tsx gives the same picture for the same frame.
const Aim: React.FC = () => {
	const {camera} = useThree();
	camera.lookAt(0, .5, 0);
	return null;
};

export const PhysicsDemo: React.FC = () => {
	const frame = useCurrentFrame();
	return (
		<AbsoluteFill style={{background: '#1d2230'}}>
			<ThreeCanvas width={1920} height={1080} shadows camera={{position: [0, 2.6, 5.5], fov: 40}}>
				<Aim />
				<ambientLight intensity={.7} />
				<directionalLight position={[3, 6, 4]} intensity={2} castShadow />
				<mesh rotation={[-Math.PI / 2, 0, 0]} receiveShadow><planeGeometry args={[12, 12]} /><meshStandardMaterial color="#39414f" /></mesh>
				<Pile frame={frame} kind="coins" count={80} seed={7} height={3.2} width={6} />
			</ThreeCanvas>
		</AbsoluteFill>
	);
};
