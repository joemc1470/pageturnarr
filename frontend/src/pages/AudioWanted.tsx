import React from 'react';
import { MediaWanted } from '../components/shared/library/MediaWanted';

/** /audio/wanted — the actionable audiobook download queue. */
export const AudioWanted: React.FC = () => <MediaWanted media="audio" />;

export default AudioWanted;
