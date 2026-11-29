import React from 'react';
import {Composition, Still} from 'remotion';
import {Reel} from './Reel';
import {Cover} from './Cover';
import {TL} from './timeline';

export const Root: React.FC = () => (
  <>
    <Composition id="Reel" component={Reel} durationInFrames={TL.totalFrames} fps={30} width={1080} height={1920} />
    <Still id="Cover" component={Cover} width={1080} height={1920} />
  </>
);
