import React from 'react';
import { MediaWanted } from '../components/shared/library/MediaWanted';

/** /books/wanted — the actionable book download queue. */
export const BooksWanted: React.FC = () => <MediaWanted media="book" />;

export default BooksWanted;
