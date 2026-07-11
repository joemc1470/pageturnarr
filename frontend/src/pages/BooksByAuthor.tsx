import React from 'react';
import { MediaLibrary } from '../components/shared/library/MediaLibrary';

/** /books — author-centric Library (the primary Books view). */
export const BooksByAuthor: React.FC = () => <MediaLibrary media="book" />;

export default BooksByAuthor;
