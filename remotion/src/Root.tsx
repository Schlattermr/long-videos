import React from 'react';
import {Composition} from 'remotion';
import {Segment, SegmentProps} from './Segment';
import {FloorPlan} from './FloorPlan';
import {PhysicsDemo} from './PhysicsDemo';

const demo: SegmentProps = {
	duration: 4,
	cast: {a: {skin: '#e6b48e', shirt: '#e9edf5', pants: '#1a2140', hair: '#a7a7ad', hairStyle: 'side', tie: '#f2c230', jacket: '#1d3f8f'}},
	shots: [{start: 0, end: 4, set: 'office', camera: {preset: 'medium', subject: 'a'}, actors: [{id: 'a', mark: 'center', poses: [[0, 'stand'], [1.5, 'arms_up']]}]}],
};

export const Root: React.FC = () => (<>
	<Composition id="Segment" component={Segment} fps={30} width={1920} height={1080} durationInFrames={120} defaultProps={demo}
		calculateMetadata={({props}) => ({durationInFrames: Math.max(1, Math.round(props.duration * 30))})} />
	{/* a set's floor plan (for floorplan.json) and a check of its marks and walks, not a video: node floorplan.mjs */}
	<Composition id="FloorPlan" component={FloorPlan} fps={30} width={1920} height={1080} durationInFrames={1} defaultProps={{set: 'office'}} />
	{/* a check of the physics pieces (lowpoly/Physics.tsx), not part of any episode */}
	<Composition id="PhysicsDemo" component={PhysicsDemo} fps={30} width={1920} height={1080} durationInFrames={150} />
</>);
